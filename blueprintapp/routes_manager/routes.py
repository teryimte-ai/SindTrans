import string
from datetime import datetime, date, timedelta, time
from decimal import Decimal, InvalidOperation
from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_required, current_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from blueprintapp import db
from blueprintapp.auth.utils import admin_required
from blueprintapp.affiliates.models import Affiliate
from blueprintapp.vehicles.models import Vehicle
from blueprintapp.routes_manager.models import (
    Route,
    RouteVehicle,
    RouteGroup,
    RouteGroupMember,
    DailyRouteGroupAssignment,
)
from blueprintapp.dispatches.models import RouteDispatch

bp_routes = Blueprint('bp_routes', __name__, template_folder='templates')

LETTER_GROUP_NAMES = [f"Grupo {letter}" for letter in string.ascii_uppercase]
LETTER_GROUP_ORDER = {name: idx for idx, name in enumerate(LETTER_GROUP_NAMES)}


def _parse_fare(raw_fare):
    if raw_fare is None:
        return None
    cleaned = str(raw_fare).strip().replace(',', '.')
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
        if val < 0:
            return None
        return float(val)
    except InvalidOperation:
        return None


def _get_monday_of_week(ref_date):
    """Devuelve el lunes de la semana a la que pertenece ref_date."""
    return ref_date - timedelta(days=ref_date.weekday())


def _sync_letter_groups_to_routes_count(user_id):
    """
    Mantiene exactamente tantos grupos activos (Grupo A, Grupo B, ...)
    como rutas existan, sin asignar el grupo a una ruta fija.
    """
    desired_count = min(Route.query.count(), len(LETTER_GROUP_NAMES))
    desired_names = LETTER_GROUP_NAMES[:desired_count]

    existing_by_name = {g.name: g for g in RouteGroup.query.all()}

    # Activa/crea únicamente los primeros `desired_count` grupos (A..N)
    for idx, group_name in enumerate(desired_names, start=1):
        grupo = existing_by_name.get(group_name)
        if grupo:
            grupo.is_active = True
            if hasattr(RouteGroup, 'route_id'):
                grupo.route_id = None
        else:
            kwargs = {
                'name': group_name,
                'observation': f"Grupo #{idx} ({group_name}) sin ruta fija para rotación Lun-Sáb",
                'is_active': True,
                'creation_user_id': user_id,
            }
            if hasattr(RouteGroup, 'route_id'):
                kwargs['route_id'] = None
            grupo = RouteGroup(**kwargs)
            db.session.add(grupo)
            existing_by_name[group_name] = grupo

    # Desactiva cualquier grupo excedente que supere la cantidad actual de rutas
    for group_name in LETTER_GROUP_NAMES[desired_count:]:
        extra_group = existing_by_name.get(group_name)
        if extra_group and extra_group.is_active:
            extra_group.is_active = False

    db.session.flush()
    active_groups = [
        g for g in RouteGroup.query.filter(
            RouteGroup.name.in_(desired_names),
            RouteGroup.is_active.is_(True),
        ).all()
    ]
    active_groups.sort(key=lambda g: LETTER_GROUP_ORDER.get(g.name, 999))
    return active_groups


# =========================================================
# RUTAS Y LÍNEAS
# =========================================================

@bp_routes.route('/')
@login_required
@admin_required
def listar():
    q = request.args.get('q', '').strip()
    estado = request.args.get('estado', '').strip().lower()

    query = Route.query

    if q:
        like_q = f"%{q}%"
        query = query.filter(
            or_(
                Route.code.ilike(like_q) if hasattr(Route, 'code') else False,
                Route.name.ilike(like_q),
                Route.origin.ilike(like_q),
                Route.destination.ilike(like_q),
            )
        )

    if estado == 'activas':
        query = query.filter(Route.is_active.is_(True))
    elif estado == 'inactivas':
        query = query.filter(Route.is_active.is_(False))

    routes_list = query.order_by(Route.is_active.desc(), Route.id.asc()).all()
    active_assignments = RouteVehicle.query.filter_by(is_active=True).all()

    assignments_by_route = {}
    for rv in active_assignments:
        assignments_by_route.setdefault(rv.route_id, []).append(rv)

    counts = {
        'total': Route.query.count(),
        'activas': Route.query.filter_by(is_active=True).count(),
        'inactivas': Route.query.filter_by(is_active=False).count(),
        'asignaciones': len(active_assignments),
    }

    return render_template(
        'routes_manager/listar.html',
        routes_list=routes_list,
        assignments_by_route=assignments_by_route,
        counts=counts,
        q=q,
        estado=estado,
    )


@bp_routes.route('/crear', methods=['GET', 'POST'])
@login_required
@admin_required
def crear():
    if request.method == 'POST':
        code = request.form.get('code', '').strip().upper()
        name = request.form.get('name', '').strip()
        origin = request.form.get('origin', '').strip()
        destination = request.form.get('destination', '').strip()
        fare = _parse_fare(request.form.get('fare', ''))
        schedule_notes = request.form.get('schedule_notes', '').strip() or None
        is_active = bool(request.form.get('is_active'))

        if not name or not origin or not destination or fare is None:
            flash('Completa el nombre/línea, origen, destino y una tarifa válida (Bs).', 'warning')
            return render_template('routes_manager/crear.html', form_data=request.form)

        if hasattr(Route, 'code') and code:
            if Route.query.filter_by(code=code).first():
                flash(f'El código de ruta "{code}" ya existe.', 'danger')
                return render_template('routes_manager/crear.html', form_data=request.form)

        kwargs = {
            'name': name,
            'origin': origin,
            'destination': destination,
            'fare': fare,
            'is_active': is_active,
        }
        if hasattr(Route, 'code'):
            kwargs['code'] = code or f"R-{Route.query.count() + 1:02d}"
        if hasattr(Route, 'schedule_notes'):
            kwargs['schedule_notes'] = schedule_notes
        if hasattr(Route, 'creation_user_id'):
            kwargs['creation_user_id'] = current_user.id

        route = Route(**kwargs)
        try:
            db.session.add(route)
            db.session.flush()
            groups_now = _sync_letter_groups_to_routes_count(current_user.id)
            db.session.commit()
            latest_group = groups_now[-1].name if groups_now else None
            if latest_group:
                flash(
                    f'Ruta "{route.name}" creada. Total de grupos activos: {len(groups_now)} (incluye {latest_group}).',
                    'success',
                )
            else:
                flash(f'Ruta "{route.name}" creada correctamente.', 'success')
            return redirect(url_for('bp_routes.listar'))
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar la ruta: revisa que el código o nombre no esté duplicado.', 'danger')
            return render_template('routes_manager/crear.html', form_data=request.form)

    return render_template('routes_manager/crear.html', form_data={})


@bp_routes.route('/<int:route_id>/editar', methods=['GET', 'POST'])
@login_required
@admin_required
def editar(route_id):
    route = Route.query.get_or_404(route_id)

    if request.method == 'POST':
        code = request.form.get('code', '').strip().upper()
        name = request.form.get('name', '').strip()
        origin = request.form.get('origin', '').strip()
        destination = request.form.get('destination', '').strip()
        fare = _parse_fare(request.form.get('fare', ''))
        schedule_notes = request.form.get('schedule_notes', '').strip() or None
        is_active = bool(request.form.get('is_active'))

        if not name or not origin or not destination or fare is None:
            flash('Nombre/línea, origen, destino y tarifa válida son obligatorios.', 'warning')
            return render_template('routes_manager/editar.html', route=route)

        if hasattr(Route, 'code') and code:
            duplicado = Route.query.filter(Route.code == code, Route.id != route.id).first()
            if duplicado:
                flash(f'Otra ruta ya utiliza el código "{code}".', 'danger')
                return render_template('routes_manager/editar.html', route=route)
            route.code = code

        route.name = name
        route.origin = origin
        route.destination = destination
        route.fare = fare
        if hasattr(Route, 'schedule_notes'):
            route.schedule_notes = schedule_notes
        route.is_active = is_active

        try:
            _sync_letter_groups_to_routes_count(current_user.id)
            db.session.commit()
            flash(f'Ruta "{route.name}" actualizada correctamente.', 'success')
            return redirect(url_for('bp_routes.listar'))
        except IntegrityError:
            db.session.rollback()
            flash('Error al actualizar la ruta por conflicto de datos.', 'danger')

    return render_template('routes_manager/editar.html', route=route)


@bp_routes.route('/<int:route_id>/asignar', methods=['GET', 'POST'])
@login_required
@admin_required
def asignar(route_id):
    route = Route.query.get_or_404(route_id)
    vehicles = Vehicle.query.filter_by(is_active=True).order_by(Vehicle.plate.asc()).all()
    active_assignments = RouteVehicle.query.filter_by(route_id=route.id, is_active=True).all()

    if request.method == 'POST':
        vehicle_id_raw = request.form.get('vehicle_id', '').strip()
        turn_label = request.form.get('turn_label', '').strip() or None

        if not vehicle_id_raw.isdigit():
            flash('Selecciona un vehículo válido para asignar a la ruta.', 'warning')
            return render_template(
                'routes_manager/asignar.html',
                route=route,
                vehicles=vehicles,
                active_assignments=active_assignments,
            )

        vehicle_id = int(vehicle_id_raw)
        existing = RouteVehicle.query.filter_by(
            route_id=route.id, vehicle_id=vehicle_id, is_active=True
        ).first()
        if existing:
            flash('Ese vehículo ya se encuentra asignado y activo en esta ruta.', 'info')
            return redirect(url_for('bp_routes.asignar', route_id=route.id))

        rv_kwargs = {
            'route_id': route.id,
            'vehicle_id': vehicle_id,
            'is_active': True,
            'creation_user_id': current_user.id,
        }
        if hasattr(RouteVehicle, 'turn_label'):
            rv_kwargs['turn_label'] = turn_label
        elif hasattr(RouteVehicle, 'group_name'):
            rv_kwargs['group_name'] = turn_label

        db.session.add(RouteVehicle(**rv_kwargs))
        db.session.commit()
        flash('Vehículo asignado a la ruta correctamente.', 'success')
        return redirect(url_for('bp_routes.asignar', route_id=route.id))

    return render_template(
        'routes_manager/asignar.html',
        route=route,
        vehicles=vehicles,
        active_assignments=active_assignments,
    )


@bp_routes.route('/asignaciones/<int:assignment_id>/quitar', methods=['POST'])
@login_required
@admin_required
def quitar_asignacion(assignment_id):
    rv = RouteVehicle.query.get_or_404(assignment_id)
    route_id = rv.route_id
    rv.is_active = False
    db.session.commit()
    flash('Asignación de vehículo retirada de la ruta.', 'info')
    return redirect(url_for('bp_routes.asignar', route_id=route_id))


@bp_routes.route('/<int:route_id>/toggle-estado', methods=['POST'])
@login_required
@admin_required
def toggle_estado(route_id):
    route = Route.query.get_or_404(route_id)
    route.is_active = not route.is_active
    _sync_letter_groups_to_routes_count(current_user.id)
    db.session.commit()
    flash(f'Ruta "{route.name}" {"activada" if route.is_active else "desactivada"}.', 'info')
    return redirect(url_for('bp_routes.listar'))


# =========================================================
# GRUPOS (SEGÚN CANTIDAD DE RUTAS, A - Z) Y ASIGNACIÓN DE CHOFERES
# =========================================================

@bp_routes.route('/grupos', methods=['GET'])
@login_required
@admin_required
def grupos():
    groups_list = _sync_letter_groups_to_routes_count(current_user.id)
    db.session.commit()
    return render_template('routes_manager/grupos.html', groups_list=groups_list)


@bp_routes.route('/grupos/<int:group_id>/miembros', methods=['GET', 'POST'])
@login_required
@admin_required
def grupo_miembros(group_id):
    group = RouteGroup.query.get_or_404(group_id)

    assigned_vehicle_ids = [
        m.vehicle_id for m in RouteGroupMember.query.filter_by(is_active=True).all()
    ]

    available_query = Vehicle.query.filter(
        Vehicle.is_active.is_(True),
        or_(
            Vehicle.driver_id.isnot(None),
            Vehicle.owner_id.isnot(None),
        ),
    )
    if assigned_vehicle_ids:
        available_query = available_query.filter(~Vehicle.id.in_(assigned_vehicle_ids))

    vehicles = available_query.order_by(Vehicle.plate.asc()).all()
    active_members = RouteGroupMember.query.filter_by(group_id=group.id, is_active=True).all()

    if request.method == 'POST':
        vehicle_id = request.form.get('vehicle_id', type=int)

        if not vehicle_id:
            flash('Selecciona un chofer/vehículo válido.', 'warning')
            return redirect(url_for('bp_routes.grupo_miembros', group_id=group.id))

        vehicle = Vehicle.query.get(vehicle_id)
        if not vehicle or not vehicle.is_active:
            flash('El vehículo seleccionado no existe o está inactivo.', 'danger')
            return redirect(url_for('bp_routes.grupo_miembros', group_id=group.id))

        already_in_group = RouteGroupMember.query.filter_by(
            vehicle_id=vehicle_id, is_active=True
        ).first()
        if already_in_group:
            flash(f'Ese chofer/vehículo ya pertenece al grupo "{already_in_group.group.name}".', 'warning')
            return redirect(url_for('bp_routes.grupo_miembros', group_id=group.id))

        effective_affiliate = vehicle.driver or vehicle.owner
        driver_user_id = (
            effective_affiliate.user_id
            if (effective_affiliate and getattr(effective_affiliate, 'user_id', None))
            else None
        )

        previous_record = RouteGroupMember.query.filter_by(
            group_id=group.id, vehicle_id=vehicle_id
        ).first()
        if previous_record:
            previous_record.is_active = True
            if hasattr(RouteGroupMember, 'driver_user_id'):
                previous_record.driver_user_id = driver_user_id
        else:
            kwargs = {
                'group_id': group.id,
                'vehicle_id': vehicle_id,
                'is_active': True,
                'creation_user_id': current_user.id,
            }
            if hasattr(RouteGroupMember, 'driver_user_id'):
                kwargs['driver_user_id'] = driver_user_id
            db.session.add(RouteGroupMember(**kwargs))

        db.session.commit()
        flash('Chofer y vehículo asignados al grupo correctamente.', 'success')
        return redirect(url_for('bp_routes.grupo_miembros', group_id=group.id))

    return render_template(
        'routes_manager/grupo_miembros.html',
        group=group,
        vehicles=vehicles,
        active_members=active_members,
    )

@bp_routes.route('/grupos/miembros/<int:member_id>/quitar', methods=['POST'])
@login_required
@admin_required
def quitar_miembro_grupo(member_id):
    member = RouteGroupMember.query.get_or_404(member_id)
    group_id = member.group_id
    member.is_active = False
    db.session.commit()
    flash('Chofer/vehículo retirado del grupo.', 'info')
    return redirect(url_for('bp_routes.grupo_miembros', group_id=group_id))


@bp_routes.route('/grupos/rol-semanal', methods=['GET', 'POST'])
@login_required
@admin_required
def rol_semanal():
    groups = _sync_letter_groups_to_routes_count(current_user.id)

    fecha_raw = request.values.get('semana', '').strip()
    try:
        base_date = datetime.strptime(fecha_raw, '%Y-%m-%d').date() if fecha_raw else date.today()
    except ValueError:
        base_date = date.today()

    monday = _get_monday_of_week(base_date)
    week_days = [monday + timedelta(days=i) for i in range(6)]  # Lunes a Sábado

    routes_list = Route.query.filter_by(is_active=True).order_by(Route.name.asc()).all()

    if request.method == 'POST':
        shift = request.form.get('shift', 'MAÑANA').strip().upper() or 'MAÑANA'
        generar_hojas = request.form.get('generar_hojas') == '1'
        creadas_count = 0
        actualizadas_count = 0

        for g in groups:
            active_members = RouteGroupMember.query.filter_by(group_id=g.id, is_active=True).all()

            for day in week_days:
                field_name = f"route_{g.id}_{day.isoformat()}"
                route_id = request.form.get(field_name, type=int)

                existing_assign = DailyRouteGroupAssignment.query.filter_by(
                    group_id=g.id, schedule_date=day
                ).first()

                if not route_id:
                    if existing_assign:
                        existing_assign.is_active = False
                    continue

                route_obj = Route.query.get(route_id)
                if not route_obj:
                    continue

                if existing_assign:
                    existing_assign.route_id = route_obj.id
                    existing_assign.is_active = True
                else:
                    db.session.add(DailyRouteGroupAssignment(
                        group_id=g.id,
                        route_id=route_obj.id,
                        schedule_date=day,
                        is_active=True,
                        creation_user_id=current_user.id,
                    ))

                if generar_hojas:
                    fare_amount = Decimal(str(route_obj.fare or 0))
                    for member in active_members:
                        vehicle = member.vehicle
                        if not vehicle or not vehicle.is_active:
                            continue

                        driver_id = vehicle.driver_id or vehicle.owner_id
                        if not driver_id:
                            continue

                        dispatch = RouteDispatch.query.filter(
                            RouteDispatch.vehicle_id == vehicle.id,
                            RouteDispatch.mark_date == day,
                            RouteDispatch.status != 'ANULADO',
                        ).first()

                        if dispatch:
                            if dispatch.status == 'REGISTRADO' and dispatch.route_id != route_obj.id:
                                dispatch.route_id = route_obj.id
                                dispatch.amount = fare_amount
                                dispatch.driver_id = driver_id
                                actualizadas_count += 1
                        else:
                            db.session.add(RouteDispatch(
                                mark_date=day,
                                mark_hour=time(6, 0),
                                shift=shift,
                                amount=fare_amount,
                                route_id=route_obj.id,
                                vehicle_id=vehicle.id,
                                driver_id=driver_id,
                                status='REGISTRADO',
                                observation=f'Generado automáticamente ({g.name})',
                                creation_user_id=current_user.id,
                            ))
                            creadas_count += 1

        db.session.commit()
        if generar_hojas:
            flash(
                f'Rol semanal guardado. Hojas de ruta generadas: {creadas_count} | Actualizadas: {actualizadas_count}.',
                'success'
            )
        else:
            flash('Planificación semanal guardada correctamente.', 'success')

        return redirect(url_for('bp_routes.rol_semanal', semana=monday.isoformat()))

    assignments = DailyRouteGroupAssignment.query.filter(
        DailyRouteGroupAssignment.schedule_date >= week_days[0],
        DailyRouteGroupAssignment.schedule_date <= week_days[-1],
        DailyRouteGroupAssignment.is_active.is_(True),
    ).all()
    matrix = {(a.group_id, a.schedule_date): a.route_id for a in assignments}

    dispatches_week_count = RouteDispatch.query.filter(
        RouteDispatch.mark_date >= week_days[0],
        RouteDispatch.mark_date <= week_days[-1],
        RouteDispatch.status != 'ANULADO',
    ).count()

    return render_template(
        'routes_manager/rol_semanal.html',
        monday=monday,
        prev_week=(monday - timedelta(days=7)).isoformat(),
        next_week=(monday + timedelta(days=7)).isoformat(),
        week_days=week_days,
        groups=groups,
        routes_list=routes_list,
        matrix=matrix,
        dispatches_week_count=dispatches_week_count,
    )


# =========================================================
# VISTA PARA EL CHOFER / AFILIADO LOGUEADO
# =========================================================

@bp_routes.route('/mi-ruta-hoy')
@login_required
def mi_ruta_hoy():
    fecha_raw = request.args.get('fecha', '').strip()
    try:
        target_date = datetime.strptime(fecha_raw, '%Y-%m-%d').date() if fecha_raw else date.today()
    except ValueError:
        target_date = date.today()

    affiliate = getattr(current_user, 'affiliate_profile', None)
    if not affiliate:
        affiliate = Affiliate.query.filter_by(user_id=current_user.id).first()

    vehicle_ids = []
    if affiliate:
        my_vehicles = Vehicle.query.filter(
            Vehicle.is_active.is_(True),
            or_(
                Vehicle.driver_id == affiliate.id,
                Vehicle.owner_id == affiliate.id,
            )
        ).all()
        vehicle_ids = [v.id for v in my_vehicles]

    member_filters = []
    if hasattr(RouteGroupMember, 'driver_user_id'):
        member_filters.append(RouteGroupMember.driver_user_id == current_user.id)
    if vehicle_ids:
        member_filters.append(RouteGroupMember.vehicle_id.in_(vehicle_ids))

    memberships = []
    if member_filters:
        memberships = (
            RouteGroupMember.query
            .join(RouteGroup)
            .filter(
                or_(*member_filters),
                RouteGroupMember.is_active.is_(True),
                RouteGroup.is_active.is_(True),
            )
            .all()
        )

    group_ids = list({m.group_id for m in memberships})
    assignments_by_group = {}
    if group_ids:
        daily = (
            DailyRouteGroupAssignment.query
            .filter(
                DailyRouteGroupAssignment.group_id.in_(group_ids),
                DailyRouteGroupAssignment.schedule_date == target_date,
                DailyRouteGroupAssignment.is_active.is_(True),
            )
            .all()
        )
        assignments_by_group = {a.group_id: a for a in daily}

    week_monday = _get_monday_of_week(target_date)
    week_sunday = week_monday + timedelta(days=6)

    my_dispatches = []
    if vehicle_ids:
        my_dispatches = (
            RouteDispatch.query
            .filter(
                RouteDispatch.vehicle_id.in_(vehicle_ids),
                RouteDispatch.mark_date >= week_monday,
                RouteDispatch.mark_date <= week_sunday,
                RouteDispatch.status != 'ANULADO',
            )
            .order_by(RouteDispatch.mark_date.asc(), RouteDispatch.id.asc())
            .all()
        )

    return render_template(
        'routes_manager/mi_ruta_hoy.html',
        target_date=target_date,
        affiliate=affiliate,
        memberships=memberships,
        assignments_by_group=assignments_by_group,
        my_dispatches=my_dispatches,
        week_monday=week_monday,
        week_sunday=week_sunday,
    )