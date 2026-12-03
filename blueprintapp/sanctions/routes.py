from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_required, current_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from blueprintapp import db
from blueprintapp.auth.utils import admin_required
from blueprintapp.affiliates.models import Affiliate
from blueprintapp.vehicles.models import Vehicle
from blueprintapp.sanctions.models import Sanction

bp_sanctions = Blueprint('bp_sanctions', __name__, template_folder='templates')

VALID_STATUSES = ('PENDIENTE', 'PAGADA', 'ANULADA')


def _parse_date(raw_date):
    if not raw_date:
        return None
    try:
        return datetime.strptime(raw_date.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def _parse_amount(raw_val):
    if raw_val is None or str(raw_val).strip() == '':
        return Decimal('0.00')
    cleaned = str(raw_val).strip().replace(',', '.')
    try:
        val = Decimal(cleaned)
        return val if val >= 0 else Decimal('0.00')
    except InvalidOperation:
        return Decimal('0.00')


def _parse_int(raw_val, default=0):
    if raw_val is None or str(raw_val).strip() == '':
        return default
    try:
        num = int(str(raw_val).strip())
        return num if num >= 0 else default
    except ValueError:
        return default


def _append_compliance_note(reason_text, tag_text):
    base = (reason_text or '').strip()
    if tag_text in base:
        return base
    return f"{base} [{tag_text}]".strip()


@bp_sanctions.route('/')
@login_required
@admin_required
def listar():
    q = request.args.get('q', '').strip()
    estado = request.args.get('estado', '').strip().upper()

    query = Sanction.query.join(Affiliate, Sanction.affiliate_id == Affiliate.id)

    if q:
        like_q = f"%{q}%"
        query = query.filter(
            or_(
                Affiliate.name.ilike(like_q),
                Affiliate.internal_number.ilike(like_q),
                Affiliate.document_id.ilike(like_q),
                Sanction.reason.ilike(like_q),
            )
        )

    if estado in VALID_STATUSES:
        query = query.filter(Sanction.status == estado)

    sanctions = query.order_by(Sanction.sanction_date.desc(), Sanction.id.desc()).all()

    all_items = Sanction.query.all()
    pendientes_list = [s for s in all_items if (s.status or '').upper() == 'PENDIENTE']
    pagados_list = [s for s in all_items if (s.status or '').upper() == 'PAGADA']

    counts = {
        'total': len(all_items),
        'pendientes': len(pendientes_list),
        'pagados': len(pagados_list),
        'monto_pendiente': sum(Decimal(str(s.fine_amount or 0)) for s in pendientes_list),
        'monto_cobrado': sum(Decimal(str(s.fine_amount or 0)) for s in pagados_list),
    }

    return render_template(
        'sanctions/listar.html',
        sanctions=sanctions,
        counts=counts,
        q=q,
        estado=estado,
    )



@bp_sanctions.route('/crear', methods=['GET', 'POST'])
@login_required
@admin_required
def crear():
    affiliates = Affiliate.query.filter_by(is_active=True).order_by(Affiliate.internal_number.asc()).all()
    vehicles = Vehicle.query.filter_by(is_active=True).order_by(Vehicle.plate.asc()).all()
    default_date = date.today().strftime('%Y-%m-%d')

    # Mapa: affiliate_id -> lista de vehículos donde es propietario o chofer
    affiliate_vehicles_map = {}
    for aff in affiliates:
        aff_vehs = []
        for v in vehicles:
            roles = []
            if getattr(v, 'owner_id', None) == aff.id:
                roles.append('Propietario')
            if getattr(v, 'driver_id', None) == aff.id:
                roles.append('Chofer')
            if roles:
                aff_vehs.append({
                    'id': v.id,
                    'plate': v.plate,
                    'brand': v.brand or '',
                    'role': ' / '.join(roles),
                })
        affiliate_vehicles_map[str(aff.id)] = aff_vehs

    if request.method == 'POST':
        affiliate_id_raw = request.form.get('affiliate_id', '').strip()
        vehicle_id_raw = request.form.get('vehicle_id', '').strip()
        reason = request.form.get('reason', '').strip()
        sanction_date = _parse_date(request.form.get('sanction_date', '')) or date.today()
        compliance_choice = request.form.get('compliance_status', '').strip().upper()
        fine_amount = _parse_amount(request.form.get('fine_amount', '0.00'))
        suspension_days = _parse_int(request.form.get('suspension_days', '0'), default=0)
        status = request.form.get('status', 'PENDIENTE').strip().upper()

        if status not in VALID_STATUSES:
            status = 'PENDIENTE'

        if not affiliate_id_raw.isdigit() or not reason:
            flash('Selecciona un afiliado e indica el motivo de la sanción.', 'warning')
            return render_template(
                'sanctions/crear.html',
                affiliates=affiliates,
                vehicles=vehicles,
                affiliate_vehicles_map=affiliate_vehicles_map,
                form_data=request.form,
                default_date=default_date,
            )

        affiliate = Affiliate.query.get(int(affiliate_id_raw))
        if not affiliate:
            flash('El afiliado seleccionado no existe.', 'danger')
            return render_template(
                'sanctions/crear.html',
                affiliates=affiliates,
                vehicles=vehicles,
                affiliate_vehicles_map=affiliate_vehicles_map,
                form_data=request.form,
                default_date=default_date,
            )

        fecha_fmt = sanction_date.strftime('%d/%m/%Y')
        final_reason = reason
        if compliance_choice == 'CUMPLIO':
            final_reason = _append_compliance_note(reason, f'CUMPLIÓ DÍA {fecha_fmt}')
        elif compliance_choice == 'NO_CUMPLIO':
            final_reason = _append_compliance_note(reason, f'NO CUMPLIÓ DÍA {fecha_fmt}')

        vehicle_id = int(vehicle_id_raw) if vehicle_id_raw.isdigit() else None

        sanction = Sanction(
            affiliate_id=affiliate.id,
            vehicle_id=vehicle_id,
            reason=final_reason,
            fine_amount=fine_amount,
            suspension_days=suspension_days,
            sanction_date=sanction_date,
            status=status,
            creation_user_id=current_user.id,
        )

        try:
            db.session.add(sanction)
            db.session.commit()
            flash(
                f'Sanción registrada para "{affiliate.name}" ({fecha_fmt}) por Bs {fine_amount:.2f}.',
                'success'
            )
            return redirect(url_for('bp_sanctions.listar'))
        except IntegrityError as exc:
            db.session.rollback()
            flash(f'Error de integridad en base de datos: {exc.orig}', 'danger')
        except SQLAlchemyError as exc:
            db.session.rollback()
            flash(f'No se pudo guardar la sanción: {exc}', 'danger')

        return render_template(
            'sanctions/crear.html',
            affiliates=affiliates,
            vehicles=vehicles,
            affiliate_vehicles_map=affiliate_vehicles_map,
            form_data=request.form,
            default_date=default_date,
        )

    return render_template(
        'sanctions/crear.html',
        affiliates=affiliates,
        vehicles=vehicles,
        affiliate_vehicles_map=affiliate_vehicles_map,
        form_data={},
        default_date=default_date,
    )



@bp_sanctions.route('/<int:sanction_id>/editar', methods=['GET', 'POST'])
@login_required
@admin_required
def editar(sanction_id):
    sanction = Sanction.query.get_or_404(sanction_id)
    if (sanction.status or '').upper() == 'ANULADA':
        flash('Esta sanción está ANULADA y no se puede editar.', 'warning')
        return redirect(url_for('bp_sanctions.listar'))

    if request.method == 'POST':
        reason = request.form.get('reason', '').strip()
        sanction_date = _parse_date(request.form.get('sanction_date', '')) or sanction.sanction_date

        if not reason:
            flash('El concepto / motivo de la sanción es obligatorio.', 'warning')
            return render_template('sanctions/editar.html', sanction=sanction)

        # Solo se actualizan concepto (reason) y día de sanción (sanction_date); el estado no cambia aquí
        sanction.reason = reason
        sanction.sanction_date = sanction_date

        try:
            db.session.commit()
            flash(f'Concepto y día de sanción #{sanction.id} actualizados.', 'success')
            return redirect(url_for('bp_sanctions.listar'))
        except SQLAlchemyError as exc:
            db.session.rollback()
            flash(f'Error al actualizar: {exc}', 'danger')

    return render_template('sanctions/editar.html', sanction=sanction)


@bp_sanctions.route('/<int:sanction_id>/cumplio', methods=['POST'])
@login_required
@admin_required
def cumplio_dia(sanction_id):
    sanction = Sanction.query.get_or_404(sanction_id)
    fecha_txt = sanction.sanction_date.strftime('%d/%m/%Y') if sanction.sanction_date else date.today().strftime('%d/%m/%Y')
    sanction.reason = _append_compliance_note(sanction.reason, f'CUMPLIÓ DÍA {fecha_txt}')
    sanction.status = 'PAGADA'
    db.session.commit()
    flash(f'Se registró que CUMPLIÓ el día de sanción ({fecha_txt}) en la sanción #{sanction.id}.', 'success')
    return redirect(url_for('bp_sanctions.listar'))


@bp_sanctions.route('/<int:sanction_id>/no-cumplio', methods=['POST'])
@login_required
@admin_required
def no_cumplio_dia(sanction_id):
    sanction = Sanction.query.get_or_404(sanction_id)
    fecha_txt = sanction.sanction_date.strftime('%d/%m/%Y') if sanction.sanction_date else date.today().strftime('%d/%m/%Y')
    sanction.reason = _append_compliance_note(sanction.reason, f'NO CUMPLIÓ DÍA {fecha_txt}')
    sanction.status = 'PENDIENTE'
    db.session.commit()
    flash(f'Se registró que NO CUMPLIÓ el día de sanción ({fecha_txt}) en la sanción #{sanction.id}.', 'warning')
    return redirect(url_for('bp_sanctions.listar'))


@bp_sanctions.route('/<int:sanction_id>/marcar-pagado', methods=['POST'])
@login_required
@admin_required
def marcar_pagado(sanction_id):
    sanction = Sanction.query.get_or_404(sanction_id)
    sanction.status = 'PAGADA'
    db.session.commit()
    flash(f'Multa de Bs {Decimal(str(sanction.fine_amount or 0)):.2f} marcada como PAGADA.', 'success')
    return redirect(url_for('bp_sanctions.listar'))


@bp_sanctions.route('/<int:sanction_id>/anular', methods=['POST'])
@login_required
@admin_required
def anular(sanction_id):
    sanction = Sanction.query.get_or_404(sanction_id)
    sanction.status = 'ANULADA'
    db.session.commit()
    flash(f'Sanción #{sanction.id} ANULADA.', 'info')
    return redirect(url_for('bp_sanctions.listar'))


@bp_sanctions.route('/<int:sanction_id>/recibo')
@login_required
@admin_required
def recibo(sanction_id):
    sanction = Sanction.query.get_or_404(sanction_id)
    affiliate = sanction.affiliate or Affiliate.query.get(sanction.affiliate_id)
    vehicle = sanction.vehicle or (Vehicle.query.get(sanction.vehicle_id) if sanction.vehicle_id else None)

    return render_template(
        'sanctions/recibo.html',
        sanction=sanction,
        affiliate=affiliate,
        vehicle=vehicle,
        printed_at=datetime.now(),
    )
