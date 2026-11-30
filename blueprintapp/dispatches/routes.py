from datetime import date, datetime, time, timedelta
from decimal import Decimal
from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_required, current_user
from sqlalchemy.exc import SQLAlchemyError
from blueprintapp import db
from blueprintapp.auth.utils import admin_required
from blueprintapp.affiliates.models import Affiliate
from blueprintapp.routes_manager.models import (
    Route,
    RouteGroup,
    RouteGroupMember,
    DailyRouteGroupAssignment,
)
from blueprintapp.vehicles.models import Vehicle
from blueprintapp.dispatches.models import RouteDispatch

bp_dispatches = Blueprint('bp_dispatches', __name__, template_folder='templates')

DAYS_MON_SAT = [
    (0, 'Lunes'),
    (1, 'Martes'),
    (2, 'Miércoles'),
    (3, 'Jueves'),
    (4, 'Viernes'),
    (5, 'Sábado'),
]


def _get_monday(ref_date=None):
    d = ref_date or date.today()
    return d - timedelta(days=d.weekday())


def _ordered_groups():
    groups = RouteGroup.query.filter_by(is_active=True).order_by(RouteGroup.name.asc()).all()
    groups.sort(key=lambda g: (0 if g.name.startswith('Grupo ') else 1, g.name))
    return groups


def _resolve_affiliate_driver_id(member, vehicle):
    """Obtiene un affiliates.id válido para RouteDispatch.driver_id."""
    if getattr(member, 'driver_user_id', None) and getattr(Affiliate, 'user_id', None) is not None:
        aff = Affiliate.query.filter_by(user_id=member.driver_user_id).first()
        if aff:
            return aff.id
    if vehicle:
        return vehicle.driver_id or vehicle.owner_id
    return None


def _upsert_dispatch_for_member(member, route, sched_date, mark_hour, shift, observation, user_id):
    """Crea o actualiza la hoja de ruta del día para el vehículo/chofer del grupo."""
    vehicle = member.vehicle
    if not vehicle or not vehicle.is_active:
        return 'skipped'

    driver_aff_id = _resolve_affiliate_driver_id(member, vehicle)
    if not driver_aff_id:
        return 'skipped'

    fare_val = Decimal(str(route.fare)) if route.fare is not None else Decimal('0.00')

    existing = RouteDispatch.query.filter(
        RouteDispatch.vehicle_id == vehicle.id,
        RouteDispatch.mark_date == sched_date,
        RouteDispatch.status != 'ANULADO',
    ).first()

    if existing:
        if existing.status == 'REGISTRADO':
            existing.route_id = route.id
            existing.amount = fare_val
            existing.driver_id = driver_aff_id
            existing.shift = shift[:20]
            if observation:
                existing.observation = observation
            return 'updated'
        return 'skipped'

    db.session.add(
        RouteDispatch(
            mark_date=sched_date,
            mark_hour=mark_hour,
            shift=shift[:20],
            amount=fare_val,
            route_id=route.id,
            vehicle_id=vehicle.id,
            driver_id=driver_aff_id,
            status='REGISTRADO',
            observation=observation,
            creation_user_id=user_id,
        )
    )
    return 'created'


@bp_dispatches.route('/', methods=['GET', 'POST'])
@login_required
@admin_required
def listar():
    week_raw = request.values.get('week', '').strip()
    group_id_raw = request.args.get('group_id', '').strip()

    try:
        ref_date = datetime.strptime(week_raw, '%Y-%m-%d').date() if week_raw else date.today()
    except ValueError:
        ref_date = date.today()

    week_start = _get_monday(ref_date)
    week_end = week_start + timedelta(days=5)  # Solo Lunes a Sábado

    groups = _ordered_groups()
    active_routes = Route.query.filter_by(is_active=True).order_by(Route.name.asc()).all()
    selected_group_id = int(group_id_raw) if group_id_raw.isdigit() else None

    week_days = [
        {
            'index': idx,
            'label': label,
            'date': week_start + timedelta(days=idx),
        }
        for idx, label in DAYS_MON_SAT
    ]

    # Guardado rápido de grilla semanal (qué grupo cumple qué ruta de Lunes a Sábado)
    if request.method == 'POST' and request.form.get('action') == 'save_grid':
        shift = request.form.get('shift', 'MAÑANA').strip().upper() or 'MAÑANA'
        mark_hour_raw = request.form.get('mark_hour', '06:00').strip()
        try:
            mark_hour = datetime.strptime(mark_hour_raw, '%H:%M').time()
        except ValueError:
            mark_hour = time(6, 0)

        created_count = 0
        updated_count = 0

        try:
            for g in groups:
                active_members = [m for m in g.members if m.is_active and m.vehicle and m.vehicle.is_active]

                for day_info in week_days:
                    day_date = day_info['date']
                    field_name = f"route_{g.id}_{day_info['index']}"
                    r_raw = request.form.get(field_name, '').strip()

                    assignment = DailyRouteGroupAssignment.query.filter_by(
                        group_id=g.id,
                        schedule_date=day_date,
                    ).first()

                    if not r_raw.isdigit():
                        if assignment:
                            assignment.is_active = False
                        continue

                    route_obj = Route.query.get(int(r_raw))
                    if not route_obj:
                        continue

                    obs_text = f"{g.name} - {route_obj.name} ({day_info['label']})"
                    if assignment:
                        assignment.route_id = route_obj.id
                        assignment.observation = obs_text
                        assignment.is_active = True
                    else:
                        db.session.add(
                            DailyRouteGroupAssignment(
                                group_id=g.id,
                                route_id=route_obj.id,
                                schedule_date=day_date,
                                observation=obs_text,
                                is_active=True,
                                creation_user_id=current_user.id,
                            )
                        )

                    for mem in active_members:
                        res = _upsert_dispatch_for_member(
                            member=mem,
                            route=route_obj,
                            sched_date=day_date,
                            mark_hour=mark_hour,
                            shift=shift,
                            observation=obs_text,
                            user_id=current_user.id,
                        )
                        if res == 'created':
                            created_count += 1
                        elif res == 'updated':
                            updated_count += 1

            db.session.commit()
            flash(
                f'Semana Lun–Sáb guardada. Hojas de ruta creadas: {created_count} | Actualizadas: {updated_count}.',
                'success',
            )
            return redirect(url_for('bp_dispatches.listar', week=week_start.strftime('%Y-%m-%d')))
        except SQLAlchemyError as exc:
            db.session.rollback()
            flash(f'Error al guardar la programación semanal: {exc}', 'danger')

    assign_query = DailyRouteGroupAssignment.query.filter(
        DailyRouteGroupAssignment.schedule_date >= week_start,
        DailyRouteGroupAssignment.schedule_date <= week_end,
        DailyRouteGroupAssignment.is_active.is_(True),
    )
    if selected_group_id:
        assign_query = assign_query.filter(DailyRouteGroupAssignment.group_id == selected_group_id)

    assignments = assign_query.all()

    # Matriz por grupo: {group_id: {'group': RouteGroup, 'days': {day_index: DailyRouteGroupAssignment}}}
    matrix = {}
    for g in groups:
        if selected_group_id and g.id != selected_group_id:
            continue
        matrix[g.id] = {'group': g, 'days': {}}

    for a in assignments:
        if not a.group or not a.group.is_active:
            continue
        day_idx = a.schedule_date.weekday()
        if day_idx > 5:
            continue
        entry = matrix.setdefault(a.group_id, {'group': a.group, 'days': {}})
        entry['days'][day_idx] = a

    # Resumen por día (Lunes a Sábado): qué grupo está cumpliendo qué ruta cada día
    all_week_assignments = DailyRouteGroupAssignment.query.filter(
        DailyRouteGroupAssignment.schedule_date >= week_start,
        DailyRouteGroupAssignment.schedule_date <= week_end,
        DailyRouteGroupAssignment.is_active.is_(True),
    ).all()

    daily_summary = []
    for day_info in week_days:
        day_date = day_info['date']
        day_entries = []
        for a in all_week_assignments:
            if a.schedule_date == day_date and a.group and a.group.is_active and a.route:
                if selected_group_id and a.group_id != selected_group_id:
                    continue
                active_units = [m for m in a.group.members if m.is_active and m.vehicle and m.vehicle.is_active]
                day_entries.append({
                    'assignment': a,
                    'group': a.group,
                    'route': a.route,
                    'units_count': len(active_units),
                })
        day_entries.sort(key=lambda item: (item['route'].name, item['group'].name))
        daily_summary.append({
            'index': day_info['index'],
            'label': day_info['label'],
            'date': day_date,
            'entries': day_entries,
        })

    dispatches = (
        RouteDispatch.query
        .filter(
            RouteDispatch.mark_date >= week_start,
            RouteDispatch.mark_date <= week_end,
        )
        .order_by(RouteDispatch.mark_date.desc(), RouteDispatch.id.desc())
        .limit(50)
        .all()
    )

    return render_template(
        'dispatches/listar.html',
        week_start=week_start,
        prev_week=(week_start - timedelta(days=7)).strftime('%Y-%m-%d'),
        next_week=(week_start + timedelta(days=7)).strftime('%Y-%m-%d'),
        week_days=week_days,
        groups=groups,
        active_routes=active_routes,
        selected_group_id=selected_group_id,
        matrix=matrix,
        daily_summary=daily_summary,
        dispatches=dispatches,
    )


@bp_dispatches.route('/programar-semana', methods=['GET', 'POST'])
@login_required
@admin_required
def programar_semana():
    groups = _ordered_groups()
    routes_list = Route.query.filter_by(is_active=True).order_by(Route.name.asc()).all()
    default_monday = _get_monday().strftime('%Y-%m-%d')

    if request.method == 'POST':
        group_id_raw = request.form.get('group_id', '').strip()
        week_raw = request.form.get('week_start', '').strip()
        shift = request.form.get('shift', 'MAÑANA').strip().upper() or 'MAÑANA'
        mark_hour_raw = request.form.get('mark_hour', '06:00').strip()
        observation = request.form.get('observation', '').strip() or None
        generate_dispatches = bool(request.form.get('generate_dispatches'))

        try:
            parsed_d = datetime.strptime(week_raw, '%Y-%m-%d').date() if week_raw else date.today()
        except ValueError:
            parsed_d = date.today()
        week_start = _get_monday(parsed_d)

        try:
            mark_hour = datetime.strptime(mark_hour_raw, '%H:%M').time()
        except ValueError:
            mark_hour = time(6, 0)

        if not group_id_raw.isdigit():
            flash('Selecciona un grupo ya creado.', 'warning')
            return render_template(
                'dispatches/programar_semana.html',
                groups=groups,
                routes_list=routes_list,
                days_mon_sat=DAYS_MON_SAT,
                default_monday=default_monday,
                form_data=request.form,
            )

        group = RouteGroup.query.get(int(group_id_raw))
        if not group:
            flash('El grupo seleccionado no existe.', 'danger')
            return render_template(
                'dispatches/programar_semana.html',
                groups=groups,
                routes_list=routes_list,
                days_mon_sat=DAYS_MON_SAT,
                default_monday=default_monday,
                form_data=request.form,
            )

        day_route_map = {}
        for idx, _ in DAYS_MON_SAT:
            r_raw = request.form.get(f'route_day_{idx}', '').strip()
            if r_raw.isdigit():
                day_route_map[idx] = int(r_raw)

        if not day_route_map:
            flash('Asigna al menos una ruta de lunes a sábado.', 'warning')
            return render_template(
                'dispatches/programar_semana.html',
                groups=groups,
                routes_list=routes_list,
                days_mon_sat=DAYS_MON_SAT,
                default_monday=default_monday,
                form_data=request.form,
            )

        active_members = [m for m in group.members if m.is_active and m.vehicle and m.vehicle.is_active]

        try:
            saved_days = 0
            created_dispatches = 0
            updated_dispatches = 0

            for idx, r_id in day_route_map.items():
                route = Route.query.get(r_id)
                if not route:
                    continue

                sched_date = week_start + timedelta(days=idx)
                day_label = DAYS_MON_SAT[idx][1]
                obs_final = observation or f'{group.name} - {route.name} ({day_label})'

                assignment = DailyRouteGroupAssignment.query.filter_by(
                    group_id=group.id,
                    schedule_date=sched_date,
                ).first()

                if assignment:
                    assignment.route_id = route.id
                    assignment.observation = obs_final
                    assignment.is_active = True
                else:
                    db.session.add(
                        DailyRouteGroupAssignment(
                            group_id=group.id,
                            route_id=route.id,
                            schedule_date=sched_date,
                            observation=obs_final,
                            is_active=True,
                            creation_user_id=current_user.id,
                        )
                    )
                saved_days += 1

                if generate_dispatches and active_members:
                    for mem in active_members:
                        res = _upsert_dispatch_for_member(
                            member=mem,
                            route=route,
                            sched_date=sched_date,
                            mark_hour=mark_hour,
                            shift=shift,
                            observation=obs_final,
                            user_id=current_user.id,
                        )
                        if res == 'created':
                            created_dispatches += 1
                        elif res == 'updated':
                            updated_dispatches += 1

            db.session.commit()
            msg = f'Asignación semanal guardada para "{group.name}" ({saved_days} días Lun–Sáb).'
            if created_dispatches or updated_dispatches:
                msg += f' Hojas de ruta creadas: {created_dispatches} | Actualizadas: {updated_dispatches}.'
            flash(msg, 'success')
            return redirect(url_for('bp_dispatches.listar', week=week_start.strftime('%Y-%m-%d'), group_id=group.id))
        except SQLAlchemyError as exc:
            db.session.rollback()
            flash(f'Error al guardar la programación semanal: {exc}', 'danger')

    return render_template(
        'dispatches/programar_semana.html',
        groups=groups,
        routes_list=routes_list,
        days_mon_sat=DAYS_MON_SAT,
        default_monday=default_monday,
        form_data={},
    )


@bp_dispatches.route('/emitir-dia', methods=['POST'])
@login_required
@admin_required
def emitir_dia():
    """Emite o actualiza hojas de ruta en RouteDispatch a partir de una DailyRouteGroupAssignment."""
    assignment_id_raw = request.form.get('assignment_id', '').strip()
    shift = request.form.get('shift', 'MAÑANA').strip().upper() or 'MAÑANA'

    if not assignment_id_raw.isdigit():
        flash('Asignación diaria inválida.', 'warning')
        return redirect(url_for('bp_dispatches.listar'))

    assignment = DailyRouteGroupAssignment.query.get_or_404(int(assignment_id_raw))
    group = assignment.group
    route = assignment.route

    if not group or not route:
        flash('Falta información del grupo o la ruta.', 'danger')
        return redirect(url_for('bp_dispatches.listar'))

    active_members = [m for m in group.members if m.is_active and m.vehicle and m.vehicle.is_active]
    if not active_members:
        flash(f'El grupo "{group.name}" no tiene miembros/vehículos activos.', 'warning')
        return redirect(url_for('bp_dispatches.listar', week=_get_monday(assignment.schedule_date).strftime('%Y-%m-%d')))

    now_time = datetime.now().time().replace(microsecond=0)
    obs_text = assignment.observation or f'{group.name} - {route.name}'
    created = 0
    updated = 0

    for mem in active_members:
        res = _upsert_dispatch_for_member(
            member=mem,
            route=route,
            sched_date=assignment.schedule_date,
            mark_hour=now_time,
            shift=shift,
            observation=obs_text,
            user_id=current_user.id,
        )
        if res == 'created':
            created += 1
        elif res == 'updated':
            updated += 1

    db.session.commit()
    flash(
        f'Hojas de ruta para "{group.name}" ({assignment.schedule_date.strftime("%d/%m/%Y")}): creadas {created}, actualizadas {updated}.',
        'success',
    )
    return redirect(url_for('bp_dispatches.listar', week=_get_monday(assignment.schedule_date).strftime('%Y-%m-%d')))


@bp_dispatches.route('/<int:dispatch_id>/completar', methods=['POST'])
@login_required
@admin_required
def completar(dispatch_id):
    dispatch = RouteDispatch.query.get_or_404(dispatch_id)
    dispatch.status = 'COMPLETADO'
    db.session.commit()
    flash(f'Hoja de ruta #{dispatch.id} marcada como COMPLETADA.', 'success')
    return redirect(url_for('bp_dispatches.listar'))


@bp_dispatches.route('/<int:dispatch_id>/anular', methods=['POST'])
@login_required
@admin_required
def anular(dispatch_id):
    dispatch = RouteDispatch.query.get_or_404(dispatch_id)
    dispatch.status = 'ANULADO'
    db.session.commit()
    flash(f'Hoja de ruta #{dispatch.id} ANULADA.', 'info')
    return redirect(url_for('bp_dispatches.listar'))