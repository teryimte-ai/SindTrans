from datetime import date, datetime, timedelta
from decimal import Decimal
from flask import Blueprint, render_template, request
from flask_login import login_required, current_user
from sqlalchemy import func
from blueprintapp.affiliates.models import Affiliate
from blueprintapp.vehicles.models import Vehicle

from blueprintapp.dispatches.models import RouteDispatch
from blueprintapp.contributions.models import Contribution
from blueprintapp.sanctions.models import Sanction
from blueprintapp import db
from blueprintapp.auth.utils import admin_required





from blueprintapp.routes_manager.models import (
    Route,
    RouteGroup,
    DailyRouteGroupAssignment,
)
DAYS_MON_SAT = [
    (0, 'Lunes'),
    (1, 'Martes'),
    (2, 'Miércoles'),
    (3, 'Jueves'),
    (4, 'Viernes'),
    (5, 'Sábado'),
]

bp_core = Blueprint('bp_core', __name__, template_folder='templates')


def _greeting_by_hour():
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return 'Buenos días'
    if 12 <= hour < 19:
        return 'Buenas tardes'
    return 'Buenas noches'
@bp_core.route('/')
def index():
    fecha_raw = request.args.get('fecha', '').strip()
    try:
        ref_date = datetime.strptime(fecha_raw, '%Y-%m-%d').date() if fecha_raw else date.today()
    except ValueError:
        ref_date = date.today()

    week_start = ref_date - timedelta(days=ref_date.weekday())
    today = date.today()

    affiliates_count = Affiliate.query.filter_by(is_active=True).count()
    vehicles_count = Vehicle.query.filter_by(is_active=True).count()
    active_routes = Route.query.filter_by(is_active=True).order_by(Route.name.asc()).all()
    routes_count = len(active_routes)

    total_ops = (
        RouteDispatch.query.count()
        + Contribution.query.count()
        + Sanction.query.count()
    )
    audited_ops = (
        RouteDispatch.query.filter(RouteDispatch.creation_user_id.isnot(None)).count()
        + Contribution.query.filter(Contribution.creation_user_id.isnot(None)).count()
        + Sanction.query.filter(Sanction.creation_user_id.isnot(None)).count()
    )
    traceability_pct = round((audited_ops / total_ops) * 100) if total_ops > 0 else 0

    hero_stats = {
        'affiliates': affiliates_count,
        'vehicles': vehicles_count,
        'routes': routes_count,
        'traceability': traceability_pct,
    }

    board_days = []
    for idx, label in DAYS_MON_SAT:
        d_date = week_start + timedelta(days=idx)
        board_days.append({
            'index': idx,
            'label': label,
            'date': d_date,
            'is_today': (d_date == today or d_date == ref_date),
        })

    active_groups = RouteGroup.query.filter_by(is_active=True).order_by(RouteGroup.name.asc()).all()
    board_rows = []
    for grp in active_groups:
        active_members = [m for m in grp.members if m.is_active]
        cells = []
        for idx, _ in DAYS_MON_SAT:
            d_date = week_start + timedelta(days=idx)
            asg = DailyRouteGroupAssignment.query.filter_by(
                group_id=grp.id,
                schedule_date=d_date,
                is_active=True,
            ).first()
            cells.append({
                'date': d_date,
                'route': asg.route if asg and asg.route else None,
                'is_today': (d_date == today or d_date == ref_date),
            })
        board_rows.append({
            'group': grp,
            'members_count': len(active_members),
            'cells': cells,
        })

    return render_template(
        'core/index.html',
        hero_stats=hero_stats,
        board_rows=board_rows,
        board_days=board_days,
        active_routes=active_routes,
        week_start=week_start,
        current_ref_date=ref_date,
    )
@bp_core.route('/dashboard')
@login_required
@admin_required
def dashboard():
    today = date.today()
    current_period = today.strftime('%Y-%m')
    soon_limit = today + timedelta(days=30)

    total_affiliates = Affiliate.query.filter_by(is_active=True).count()
    new_affiliates_month = Affiliate.query.filter(
        Affiliate.is_active.is_(True),
        func.strftime('%Y-%m', Affiliate.creation_date) == current_period
    ).count()

    total_vehicles = Vehicle.query.filter_by(is_active=True).count()
    active_sanctions_count = Sanction.query.filter_by(status='ACTIVA').count()

    # Aportes recaudados en el mes actual (o total pagado si no hay registros del mes)
    collected_month = (
        db_sum := Contribution.query.with_entities(func.coalesce(func.sum(Contribution.amount), 0))
        .filter(Contribution.status == 'PAGADO', Contribution.period == current_period)
        .scalar()
    )
    collected_month = Decimal(str(collected_month or 0))

    pending_month_amount = (
        Contribution.query.with_entities(func.coalesce(func.sum(Contribution.amount), 0))
        .filter(Contribution.status == 'PENDIENTE', Contribution.period == current_period)
        .scalar()
    )
    pending_month_amount = Decimal(str(pending_month_amount or 0))

    expected_month = collected_month + pending_month_amount
    recaudacion_pct = round(float(collected_month / expected_month) * 100) if expected_month > 0 else 0

    paid_affiliates_count = (
        Contribution.query.with_entities(func.count(func.distinct(Contribution.affiliate_id)))
        .filter(Contribution.status == 'PAGADO', Contribution.period == current_period)
        .scalar()
        or 0
    )
    pending_affiliates_count = max(total_affiliates - paid_affiliates_count, 0)

   # Documentos por vencer en próximos 30 días (SOAT e inspección)
    expiring_docs = []
    vehicles = Vehicle.query.filter_by(is_active=True).all()
    for v in vehicles:
        owner_ref = v.owner.internal_number if v.owner and v.owner.internal_number else f"VEH-{v.id}"
        owner_name = v.owner.name if v.owner and v.owner.name else ''
        if v.soat_expiration and v.soat_expiration <= soon_limit:
            days_left = (v.soat_expiration - today).days
            expiring_docs.append({
                'code': owner_ref,
                'owner_name': owner_name,
                'plate': v.plate,
                'doc_type': 'SOAT',
                'due_label': f"Vence {v.soat_expiration.strftime('%d %b')}" if days_left >= 0 else 'Vencido',
                'days_badge': f"{max(days_left, 0)} días",
                'urgent': days_left <= 7,
                'sort_key': v.soat_expiration,
            })
        if v.inspection_expiration and v.inspection_expiration <= soon_limit:
            days_left = (v.inspection_expiration - today).days
            expiring_docs.append({
                'code': owner_ref,
                'owner_name': owner_name,
                'plate': v.plate,
                'doc_type': 'Inspección',
                'due_label': f"Vence {v.inspection_expiration.strftime('%d %b')}" if days_left >= 0 else 'Vencido',
                'days_badge': f"{max(days_left, 0)} días",
                'urgent': days_left <= 7,
                'sort_key': v.inspection_expiration,
            })
    expiring_docs.sort(key=lambda item: item['sort_key'])

    # Alertas pendientes: documentos próximos a vencer + sanciones activas + aportes pendientes
    pending_contributions_count = Contribution.query.filter_by(status='PENDIENTE').count()
    pending_alerts = active_sanctions_count + pending_contributions_count

    # Actividad reciente combinada
    recent_activities = []
    for aff in Affiliate.query.order_by(Affiliate.creation_date.desc()).limit(2).all():
        recent_activities.append({
            'icon': 'bi-people-fill',
            'color': 'primary',
            'title': 'Nuevo afiliado registrado',
            'subtitle': f"{aff.name} · {aff.affiliate_type.title()}",
            'time_label': aff.creation_date.strftime('%d/%m %H:%M') if aff.creation_date else 'Reciente',
            'sort_dt': aff.creation_date or datetime.min,
        })

    for contrib in Contribution.query.order_by(Contribution.creation_date.desc()).limit(2).all():
        aff_name = contrib.affiliate.name if contrib.affiliate else 'Afiliado'
        recent_activities.append({
            'icon': 'bi-credit-card-2-front',
            'color': 'success',
            'title': 'Aporte sindical registrado',
            'subtitle': f"{aff_name} · Bs {contrib.amount:,.2f}",
            'time_label': contrib.creation_date.strftime('%d/%m %H:%M') if contrib.creation_date else 'Reciente',
            'sort_dt': contrib.creation_date or datetime.min,
        })

    for disp in RouteDispatch.query.order_by(RouteDispatch.creation_date.desc()).limit(2).all():
        rt_name = disp.route.name if disp.route else 'Ruta'
        veh_code = disp.vehicle.plate if disp.vehicle else 'Unidad'
        recent_activities.append({
            'icon': 'bi-file-earmark-text',
            'color': 'indigo',
            'title': 'Hoja de ruta emitida',
            'subtitle': f"{rt_name} · {veh_code}",
            'time_label': disp.creation_date.strftime('%d/%m %H:%M') if disp.creation_date else 'Reciente',
            'sort_dt': disp.creation_date or datetime.min,
        })

    for sanc in Sanction.query.order_by(Sanction.creation_date.desc()).limit(2).all():
        aff_name = sanc.affiliate.name if sanc.affiliate else 'Afiliado'
        recent_activities.append({
            'icon': 'bi-exclamation-triangle',
            'color': 'warning',
            'title': 'Sanción registrada',
            'subtitle': f"{aff_name} · Bs {sanc.fine_amount:,.2f}",
            'time_label': sanc.creation_date.strftime('%d/%m %H:%M') if sanc.creation_date else 'Reciente',
            'sort_dt': sanc.creation_date or datetime.min,
        })

    recent_activities.sort(key=lambda x: x['sort_dt'], reverse=True)
    recent_activities = recent_activities[:4]

    # Operación de rutas (hoy)
    routes_operation = []
    active_routes = Route.query.filter_by(is_active=True).order_by(Route.name.asc()).limit(4).all()
    for idx, rt in enumerate(active_routes):
        units_today = (
            RouteDispatch.query.with_entities(func.count(func.distinct(RouteDispatch.vehicle_id)))
            .filter(RouteDispatch.route_id == rt.id, RouteDispatch.mark_date == today)
            .scalar()
        )
        if not units_today:
            units_today = len([rv for rv in rt.vehicle_assignments if rv.is_active])
        routes_operation.append({
            'name': rt.name,
            'corridor': f"{rt.origin} — {rt.destination}",
            'units': units_today,
            'accent': '#1864e0' if idx % 2 == 0 else '#10b981',
        })

    # Contadores para badges del sidebar
    sidebar_badges = {
        'affiliates': total_affiliates,
        'sanctions': active_sanctions_count,
    }

    stats = {
        'greeting': _greeting_by_hour(),
        'user_display_name': current_user.first_name or current_user.username,
        'today_label': today.strftime('%d de %B de %Y').capitalize(),
        'total_affiliates': total_affiliates,
        'new_affiliates_month': new_affiliates_month,
        'total_vehicles': total_vehicles,
        'operational_vehicles': max(total_vehicles - active_sanctions_count, 0),
        'collected_month': f"{collected_month:,.2f}".replace(',', '.'),
        'expected_month': f"{expected_month:,.2f}".replace(',', '.'),
        'recaudacion_pct': recaudacion_pct,
        'paid_affiliates_count': paid_affiliates_count,
        'pending_affiliates_count': pending_affiliates_count,
        'pending_alerts': pending_alerts,
        'period_label': today.strftime('%B %Y').capitalize(),
        'recent_activities': recent_activities,
        'routes_operation': routes_operation,
        'search_q': request.args.get('q', '').strip(),
        'expiring_docs': expiring_docs,
        'expiring_docs_total': len(expiring_docs),
    }

    return render_template('core/dashboard.html', stats=stats, sidebar_badges=sidebar_badges)