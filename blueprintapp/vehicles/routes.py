from datetime import datetime
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from blueprintapp import db
from blueprintapp.affiliates.models import Affiliate
from blueprintapp.auth.utils import is_affiliate_only
from blueprintapp.vehicles.models import Vehicle

bp_vehicles = Blueprint('bp_vehicles', __name__, template_folder='templates')


def _parse_date(value: str):
    if not value:
        return None
    return datetime.strptime(value.strip(), '%Y-%m-%d').date()


def _parse_int(value: str):
    if not value:
        return None
    return int(value.strip())


@bp_vehicles.route('/')
@login_required
def listar():
    q = (request.args.get('q') or '').strip()
    estado = (request.args.get('estado') or '').strip()

    base_query = Vehicle.query
    if is_affiliate_only(current_user):
        affiliate = getattr(current_user, 'affiliate_profile', None)
        if affiliate:
            base_query = base_query.filter(
                or_(Vehicle.owner_id == affiliate.id, Vehicle.driver_id == affiliate.id)
            )
        else:
            base_query = base_query.filter(Vehicle.id == -1)

    all_vehicles = base_query.all()
    counts = {
        'activos': sum(1 for v in all_vehicles if v.is_active),
        'con_chofer': sum(1 for v in all_vehicles if v.driver_id is not None),
        'inactivos': sum(1 for v in all_vehicles if not v.is_active),
        'total': len(all_vehicles),
    }

    query = base_query
    if estado == 'activos':
        query = query.filter(Vehicle.is_active.is_(True))
    elif estado == 'inactivos':
        query = query.filter(Vehicle.is_active.is_(False))

    if q:
        like_pattern = f'%{q}%'
        query = query.outerjoin(Affiliate, Vehicle.owner_id == Affiliate.id).filter(
            or_(
                Vehicle.plate.ilike(like_pattern),
                Vehicle.brand.ilike(like_pattern),
                Affiliate.name.ilike(like_pattern),
                Affiliate.internal_number.ilike(like_pattern),
                Affiliate.document_id.ilike(like_pattern),
            )
        )

    vehicles = query.order_by(Vehicle.creation_date.desc()).all()

    return render_template(
        'vehicles/listar.html',
        vehicles=vehicles,
        counts=counts,
        q=q,
        estado=estado,
        is_affiliate_user=is_affiliate_only(current_user),
    )


@bp_vehicles.route('/crear', methods=['GET', 'POST'])
@login_required
def crear():
    if is_affiliate_only(current_user):
        flash('No tienes permisos para registrar vehículos.', 'warning')
        return redirect(url_for('bp_vehicles.listar'))

    affiliates = Affiliate.query.filter_by(is_active=True).order_by(Affiliate.name.asc()).all()

    if request.method == 'POST':
        plate = (request.form.get('plate') or '').strip().upper()
        brand = (request.form.get('brand') or '').strip()
        model_year_raw = request.form.get('model_year')
        owner_id_raw = request.form.get('owner_id')
        driver_id_raw = request.form.get('driver_id')
        soat_raw = request.form.get('soat_expiration')
        inspection_raw = request.form.get('inspection_expiration')
        is_active = request.form.get('is_active') == 'on'

        errors = []
        if not plate:
            errors.append('La placa es obligatoria.')
        if not brand:
            errors.append('La marca es obligatoria.')

        try:
            owner_id = int(owner_id_raw) if owner_id_raw else None
            if not owner_id:
                errors.append('Debes seleccionar un propietario.')
        except ValueError:
            owner_id = None
            errors.append('Propietario no válido.')

        try:
            driver_id = int(driver_id_raw) if driver_id_raw else None
        except ValueError:
            driver_id = None
            errors.append('Chofer no válido.')

        try:
            model_year = _parse_int(model_year_raw)
        except ValueError:
            model_year = None
            errors.append('El año del modelo debe ser un número válido.')

        try:
            soat_expiration = _parse_date(soat_raw)
            inspection_expiration = _parse_date(inspection_raw)
        except ValueError:
            soat_expiration = None
            inspection_expiration = None
            errors.append('Formato de fecha inválido.')

        if plate and Vehicle.query.filter(Vehicle.plate.ilike(plate)).first():
            errors.append(f'Ya existe un vehículo registrado con la placa {plate}.')

        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template(
                'vehicles/crear.html',
                affiliates=affiliates,
                form_data=request.form,
            )

        vehicle = Vehicle(
            plate=plate,
            brand=brand,
            model_year=model_year,
            owner_id=owner_id,
            driver_id=driver_id,
            soat_expiration=soat_expiration,
            inspection_expiration=inspection_expiration,
            is_active=is_active,
            creation_user_id=current_user.id,
        )

        try:
            db.session.add(vehicle)
            db.session.commit()
            flash(f'Vehículo {vehicle.plate} registrado correctamente.', 'success')
            return redirect(url_for('bp_vehicles.listar'))
        except IntegrityError:
            db.session.rollback()
            flash('Error al guardar el vehículo. Revisa los datos ingresados.', 'danger')

    return render_template('vehicles/crear.html', affiliates=affiliates, form_data={})


@bp_vehicles.route('/editar/<int:vehicle_id>', methods=['GET', 'POST'])
@login_required
def editar(vehicle_id):
    if is_affiliate_only(current_user):
        flash('No tienes permisos para editar vehículos.', 'warning')
        return redirect(url_for('bp_vehicles.listar'))

    vehicle = Vehicle.query.get_or_404(vehicle_id)
    affiliates = Affiliate.query.filter_by(is_active=True).order_by(Affiliate.name.asc()).all()

    if request.method == 'POST':
        plate = (request.form.get('plate') or '').strip().upper()
        brand = (request.form.get('brand') or '').strip()
        model_year_raw = request.form.get('model_year')
        owner_id_raw = request.form.get('owner_id')
        driver_id_raw = request.form.get('driver_id')
        soat_raw = request.form.get('soat_expiration')
        inspection_raw = request.form.get('inspection_expiration')
        is_active = request.form.get('is_active') == 'on'

        errors = []
        if not plate:
            errors.append('La placa es obligatoria.')
        if not brand:
            errors.append('La marca es obligatoria.')

        try:
            owner_id = int(owner_id_raw) if owner_id_raw else None
            if not owner_id:
                errors.append('Debes seleccionar un propietario.')
        except ValueError:
            owner_id = None
            errors.append('Propietario no válido.')

        try:
            driver_id = int(driver_id_raw) if driver_id_raw else None
        except ValueError:
            driver_id = None
            errors.append('Chofer no válido.')

        try:
            model_year = _parse_int(model_year_raw)
        except ValueError:
            model_year = None
            errors.append('El año del modelo debe ser un número válido.')

        try:
            soat_expiration = _parse_date(soat_raw)
            inspection_expiration = _parse_date(inspection_raw)
        except ValueError:
            soat_expiration = None
            inspection_expiration = None
            errors.append('Formato de fecha inválido.')

        duplicate = Vehicle.query.filter(
            Vehicle.plate.ilike(plate),
            Vehicle.id != vehicle.id
        ).first()
        if plate and duplicate:
            errors.append(f'Ya existe otro vehículo registrado con la placa {plate}.')

        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template(
                'vehicles/editar.html',
                vehicle=vehicle,
                affiliates=affiliates,
                form_data=request.form,
            )

        vehicle.plate = plate
        vehicle.brand = brand
        vehicle.model_year = model_year
        vehicle.owner_id = owner_id
        vehicle.driver_id = driver_id
        vehicle.soat_expiration = soat_expiration
        vehicle.inspection_expiration = inspection_expiration
        vehicle.is_active = is_active

        try:
            db.session.commit()
            flash(f'Vehículo {vehicle.plate} actualizado correctamente.', 'success')
            return redirect(url_for('bp_vehicles.listar'))
        except IntegrityError:
            db.session.rollback()
            flash('Error al actualizar el vehículo. Revisa los datos ingresados.', 'danger')

    form_data = {
        'plate': vehicle.plate,
        'brand': vehicle.brand,
        'model_year': vehicle.model_year or '',
        'owner_id': vehicle.owner_id,
        'driver_id': vehicle.driver_id or '',
        'soat_expiration': vehicle.soat_expiration.strftime('%Y-%m-%d') if vehicle.soat_expiration else '',
        'inspection_expiration': vehicle.inspection_expiration.strftime('%Y-%m-%d') if vehicle.inspection_expiration else '',
        'is_active': 'on' if vehicle.is_active else '',
    }
    return render_template(
        'vehicles/editar.html',
        vehicle=vehicle,
        affiliates=affiliates,
        form_data=form_data,
    )


@bp_vehicles.route('/toggle/<int:vehicle_id>', methods=['POST'])
@login_required
def toggle_estado(vehicle_id):
    if is_affiliate_only(current_user):
        flash('No tienes permisos para modificar el estado de vehículos.', 'warning')
        return redirect(url_for('bp_vehicles.listar'))

    vehicle = Vehicle.query.get_or_404(vehicle_id)
    vehicle.is_active = not vehicle.is_active
    db.session.commit()

    estado_txt = 'activado' if vehicle.is_active else 'desactivado'
    flash(f'Vehículo {vehicle.plate} {estado_txt}.', 'info')
    return redirect(url_for('bp_vehicles.listar'))


@bp_vehicles.route('/eliminar/<int:vehicle_id>', methods=['POST'])
@login_required
def eliminar(vehicle_id):
    if is_affiliate_only(current_user):
        flash('No tienes permisos para eliminar vehículos.', 'warning')
        return redirect(url_for('bp_vehicles.listar'))

    vehicle = Vehicle.query.get_or_404(vehicle_id)

    if vehicle.route_assignments or vehicle.dispatches or vehicle.sanctions:
        flash(
            f'No se puede eliminar el vehículo {vehicle.plate} porque tiene rutas, despachos o sanciones asociadas. Puedes desactivarlo.',
            'warning',
        )
        return redirect(url_for('bp_vehicles.listar'))

    plate = vehicle.plate
    db.session.delete(vehicle)
    db.session.commit()

    flash(f'Vehículo {plate} eliminado permanentemente.', 'success')
    return redirect(url_for('bp_vehicles.listar'))