from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_required, current_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from blueprintapp import db
from blueprintapp.auth.utils import admin_required
from blueprintapp.affiliates.models import Affiliate
from blueprintapp.contributions.models import Contribution

bp_contributions = Blueprint('bp_contributions', __name__, template_folder='templates')

VALID_STATUSES = ('PENDIENTE', 'PAGADO', 'ANULADO')


def _parse_amount(raw_val):
    if raw_val is None:
        return None
    cleaned = str(raw_val).strip().replace(',', '.')
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
        if val <= 0:
            return None
        return float(val)
    except InvalidOperation:
        return None


def _parse_date(raw_date):
    if not raw_date:
        return None
    try:
        return datetime.strptime(raw_date.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def _get_obs_attr():
    for attr in ('observation', 'notes', 'detail', 'remarks'):
        if hasattr(Contribution, attr):
            return attr
    return None


@bp_contributions.route('/')
@login_required
@admin_required
def listar():
    q = request.args.get('q', '').strip()
    estado = request.args.get('estado', '').strip().upper()
    periodo = request.args.get('periodo', '').strip()

    query = Contribution.query.join(Affiliate, Contribution.affiliate_id == Affiliate.id)

    if q:
        like_q = f"%{q}%"
        filters = [
            Affiliate.name.ilike(like_q),
            Affiliate.internal_number.ilike(like_q),
            Affiliate.document_id.ilike(like_q),
            Contribution.concept.ilike(like_q),
        ]
        if hasattr(Contribution, 'receipt_number'):
            filters.append(Contribution.receipt_number.ilike(like_q))
        query = query.filter(or_(*filters))

    if estado in VALID_STATUSES:
        query = query.filter(Contribution.status == estado)

    if periodo:
        query = query.filter(Contribution.period.ilike(f"%{periodo}%"))

    contributions = query.order_by(Contribution.id.desc()).all()

    all_contrib = Contribution.query.all()
    total_recaudado = sum(float(c.amount or 0) for c in all_contrib if c.status == 'PAGADO')
    total_pendiente = sum(float(c.amount or 0) for c in all_contrib if c.status == 'PENDIENTE')

    counts = {
        'total': len(all_contrib),
        'pagados': sum(1 for c in all_contrib if c.status == 'PAGADO'),
        'pendientes': sum(1 for c in all_contrib if c.status == 'PENDIENTE'),
        'total_recaudado': total_recaudado,
        'total_pendiente': total_pendiente,
    }

    return render_template(
        'contributions/listar.html',
        contributions=contributions,
        counts=counts,
        q=q,
        estado=estado,
        periodo=periodo,
    )

@bp_contributions.route('/crear', methods=['GET', 'POST'])
@login_required
@admin_required
def crear():
    affiliates = Affiliate.query.filter_by(is_active=True).order_by(Affiliate.internal_number.asc()).all()
    default_period = date.today().strftime('%Y-%m')
    default_pay_date = date.today().strftime('%Y-%m-%d')
    default_receipt_number = _next_receipt_number()

    if request.method == 'POST':
        affiliate_id_raw = request.form.get('affiliate_id', '').strip()
        concept = request.form.get('concept', '').strip()
        period = request.form.get('period', '').strip() or default_period
        amount = _parse_amount(request.form.get('amount', ''))
        status = request.form.get('status', 'PENDIENTE').strip().upper()
        payment_date_raw = request.form.get('payment_date', '').strip()
        observation_text = request.form.get('observation', '').strip() or None

        if status not in VALID_STATUSES:
            status = 'PENDIENTE'

        payment_date = _parse_date(payment_date_raw)
        if status == 'PAGADO' and not payment_date:
            payment_date = date.today()

        if not affiliate_id_raw.isdigit() or not concept or amount is None:
            flash('Selecciona un afiliado, indica el concepto y un monto válido mayor a 0.', 'warning')
            return render_template(
                'contributions/crear.html',
                affiliates=affiliates,
                form_data=request.form,
                default_period=default_period,
                default_pay_date=default_pay_date,
                default_receipt_number=default_receipt_number,
            )

        affiliate = Affiliate.query.get(int(affiliate_id_raw))
        if not affiliate:
            flash('El afiliado seleccionado no existe.', 'danger')
            return render_template(
                'contributions/crear.html',
                affiliates=affiliates,
                form_data=request.form,
                default_period=default_period,
                default_pay_date=default_pay_date,
                default_receipt_number=default_receipt_number,
            )

        receipt_number = _next_receipt_number()

        kwargs = {
            'affiliate_id': affiliate.id,
            'concept': concept,
            'period': period,
            'amount': amount,
            'status': status,
        }
        if hasattr(Contribution, 'payment_date'):
            kwargs['payment_date'] = payment_date
        if hasattr(Contribution, 'receipt_number'):
            kwargs['receipt_number'] = receipt_number
        if hasattr(Contribution, 'creation_user_id'):
            kwargs['creation_user_id'] = current_user.id

        obs_attr = _get_obs_attr()
        if obs_attr:
            kwargs[obs_attr] = observation_text

        contribution = Contribution(**kwargs)

        try:
            db.session.add(contribution)
            db.session.commit()
            flash(f'Aporte de Bs {amount:.2f} registrado con Recibo N° {receipt_number} para "{affiliate.name}".', 'success')
            return redirect(url_for('bp_contributions.listar'))
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar el aporte por conflicto en la base de datos.', 'danger')
            return render_template(
                'contributions/crear.html',
                affiliates=affiliates,
                form_data=request.form,
                default_period=default_period,
                default_pay_date=default_pay_date,
                default_receipt_number=_next_receipt_number(),
            )

    return render_template(
        'contributions/crear.html',
        affiliates=affiliates,
        form_data={},
        default_period=default_period,
        default_pay_date=default_pay_date,
        default_receipt_number=default_receipt_number,
    )


@bp_contributions.route('/<int:contribution_id>/editar', methods=['GET', 'POST'])
@login_required
@admin_required
def editar(contribution_id):
    contribution = Contribution.query.get_or_404(contribution_id)
    affiliates = Affiliate.query.order_by(Affiliate.internal_number.asc()).all()

    if request.method == 'POST':
        affiliate_id_raw = request.form.get('affiliate_id', '').strip()
        concept = request.form.get('concept', '').strip()
        period = request.form.get('period', '').strip()
        amount = _parse_amount(request.form.get('amount', ''))
        status = request.form.get('status', contribution.status).strip().upper()
        receipt_number = request.form.get('receipt_number', '').strip() or None
        payment_date = _parse_date(request.form.get('payment_date', ''))
        observation_text = request.form.get('observation', '').strip() or None

        if status not in VALID_STATUSES:
            status = contribution.status

        if status == 'PAGADO' and not payment_date:
            payment_date = date.today()

        if not affiliate_id_raw.isdigit() or not concept or not period or amount is None:
            flash('Revisa afiliado, concepto, periodo y monto válido.', 'warning')
            return render_template('contributions/editar.html', contribution=contribution, affiliates=affiliates)

        contribution.affiliate_id = int(affiliate_id_raw)
        contribution.concept = concept
        contribution.period = period
        contribution.amount = amount
        contribution.status = status
        if hasattr(Contribution, 'payment_date'):
            contribution.payment_date = payment_date
        if hasattr(Contribution, 'receipt_number'):
            contribution.receipt_number = receipt_number

        obs_attr = _get_obs_attr()
        if obs_attr:
            setattr(contribution, obs_attr, observation_text)

        try:
            db.session.commit()
            flash('Aporte actualizado correctamente.', 'success')
            return redirect(url_for('bp_contributions.listar'))
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo actualizar el aporte por conflicto de datos.', 'danger')

    return render_template('contributions/editar.html', contribution=contribution, affiliates=affiliates)


@bp_contributions.route('/<int:contribution_id>/marcar-pagado', methods=['POST'])
@login_required
@admin_required
def marcar_pagado(contribution_id):
    contribution = Contribution.query.get_or_404(contribution_id)
    contribution.status = 'PAGADO'
    if hasattr(Contribution, 'payment_date') and not contribution.payment_date:
        contribution.payment_date = date.today()
    db.session.commit()
    flash(f'Pago confirmado por Bs {float(contribution.amount):.2f}.', 'success')
    return redirect(url_for('bp_contributions.listar'))


@bp_contributions.route('/<int:contribution_id>/anular', methods=['POST'])
@login_required
@admin_required
def anular(contribution_id):
    contribution = Contribution.query.get_or_404(contribution_id)
    contribution.status = 'ANULADO'
    db.session.commit()
    flash('Aporte marcado como ANULADO.', 'info')
    return redirect(url_for('bp_contributions.listar'))

@bp_contributions.route('/<int:contribution_id>/recibo')
@login_required
@admin_required
def recibo(contribution_id):
    contribution = Contribution.query.get_or_404(contribution_id)
    affiliate = contribution.affiliate or Affiliate.query.get(contribution.affiliate_id)
    obs_attr = _get_obs_attr()
    observation_text = getattr(contribution, obs_attr, None) if obs_attr else None

    return render_template(
        'contributions/recibo.html',
        contribution=contribution,
        affiliate=affiliate,
        observation_text=observation_text,
        printed_at=datetime.now(),
    )
def _next_receipt_number():
    max_num = 0
    if hasattr(Contribution, 'receipt_number'):
        rows = db.session.query(Contribution.receipt_number).filter(
            Contribution.receipt_number.isnot(None)
        ).all()
        for (raw_val,) in rows:
            digits = ''.join(ch for ch in str(raw_val) if ch.isdigit())
            if digits:
                num = int(digits)
                if num > max_num:
                    max_num = num
    return f"{max_num + 1:03d}"