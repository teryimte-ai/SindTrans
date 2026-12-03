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

VALID_STATUSES = ('ACTIVA', 'PENDIENTE', 'PAGADA', 'RESUELTA', 'ANULADA')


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


def _is_pending_status(status):
    return (status or '').upper() in ('ACTIVA', 'PENDIENTE')


def _is_paid_status(status):
    return (status or '').upper() in ('PAGADA', 'RESUELTA')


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
    pendientes_list = [s for s in all_items if _is_pending_status(s.status)]
    pagados_list = [s for s in all_items if _is_paid_status(s.status)]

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

    if request.method == 'POST':
        affiliate_id_raw = request.form.get('affiliate_id', '').strip()
        vehicle_id_raw = request.form.get('vehicle_id', '').strip()
        reason = request.form.get('reason', '').strip()
        sanction_date = _parse_date(request.form.get('sanction_date', '')) or date.today()
        fine_amount = _parse_amount(request.form.get('fine_amount', '0.00'))
        suspension_days = _parse_int(request.form.get('suspension_days', '0'), default=0)
        status = request.form.get('status', 'ACTIVA').strip().upper()

        if status not in VALID_STATUSES:
            status = 'ACTIVA'

        if not affiliate_id_raw.isdigit() or not reason:
            flash('Selecciona un afiliado e indica el motivo de la sanción.', 'warning')
            return render_template(
                'sanctions/crear.html',
                affiliates=affiliates,
                vehicles=vehicles,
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
                form_data=request.form,
                default_date=default_date,
            )

        vehicle_id = int(vehicle_id_raw) if vehicle_id_raw.isdigit() else None

        sanction = Sanction(
            affiliate_id=affiliate.id,
            vehicle_id=vehicle_id,
            reason=reason,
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
                f'Sanción registrada para "{affiliate.name}" por Bs {fine_amount:.2f}.',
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
            form_data=request.form,
            default_date=default_date,
        )

    return render_template(
        'sanctions/crear.html',
        affiliates=affiliates,
        vehicles=vehicles,
        form_data={},
        default_date=default_date,
    )


@bp_sanctions.route('/<int:sanction_id>/editar', methods=['GET', 'POST'])
@login_required
@admin_required
def editar(sanction_id):
    sanction = Sanction.query.get_or_404(sanction_id)
    affiliates = Affiliate.query.order_by(Affiliate.internal_number.asc()).all()
    vehicles = Vehicle.query.order_by(Vehicle.plate.asc()).all()

    if request.method == 'POST':
        affiliate_id_raw = request.form.get('affiliate_id', '').strip()
        vehicle_id_raw = request.form.get('vehicle_id', '').strip()
        reason = request.form.get('reason', '').strip()
        sanction_date = _parse_date(request.form.get('sanction_date', '')) or sanction.sanction_date
        fine_amount = _parse_amount(request.form.get('fine_amount', '0.00'))
        suspension_days = _parse_int(request.form.get('suspension_days', '0'), default=0)
        status = request.form.get('status', sanction.status).strip().upper()

        if not affiliate_id_raw.isdigit() or not reason:
            flash('Afiliado y motivo son obligatorios.', 'warning')
            return render_template(
                'sanctions/editar.html',
                sanction=sanction,
                affiliates=affiliates,
                vehicles=vehicles,
            )

        sanction.affiliate_id = int(affiliate_id_raw)
        sanction.vehicle_id = int(vehicle_id_raw) if vehicle_id_raw.isdigit() else None
        sanction.reason = reason
        sanction.sanction_date = sanction_date
        sanction.fine_amount = fine_amount
        sanction.suspension_days = suspension_days
        if status in VALID_STATUSES:
            sanction.status = status

        try:
            db.session.commit()
            flash(f'Sanción #{sanction.id} actualizada (Bs {fine_amount:.2f}).', 'success')
            return redirect(url_for('bp_sanctions.listar'))
        except SQLAlchemyError as exc:
            db.session.rollback()
            flash(f'Error al actualizar: {exc}', 'danger')

    return render_template(
        'sanctions/editar.html',
        sanction=sanction,
        affiliates=affiliates,
        vehicles=vehicles,
    )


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