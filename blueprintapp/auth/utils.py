from functools import wraps
from flask import redirect, url_for, flash
from flask_login import current_user
from sqlalchemy import func
from blueprintapp import db
from blueprintapp.auth.models import Role

from functools import wraps
from flask import redirect, url_for, flash
from flask_login import current_user


def get_role_label(role):
    if not role:
        return ''
    for attr in ('description', 'name', 'code', 'title', 'slug'):
        if hasattr(role, attr):
            val = getattr(role, attr)
            if val:
                return str(val).strip()
    return ''


def is_affiliate_only(user=None):
    target = user if user is not None else current_user
    if not target or not getattr(target, 'is_authenticated', False):
        return False

    label = get_role_label(getattr(target, 'role', None)).upper()
    if not label:
        return False

    # Si es administrador o operador de sistema, NO es "solo afiliado"
    if any(k in label for k in ('ADMIN', 'OPERADOR', 'SECRETAR', 'TESORER', 'DIRECTIV')):
        return False

    return any(k in label for k in ('AFILIADO', 'AFFILIATE', 'SOCIO', 'CHOFER', 'CONDUCTOR'))


def admin_required(view_func):
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('bp_auth.login'))
        if is_affiliate_only(current_user):
            flash('Tu cuenta tiene acceso exclusivo a tu portal de afiliado.', 'info')
            return redirect(url_for('bp_affiliates.mi_perfil'))
        return view_func(*args, **kwargs)
    return wrapped_view

def _role_text_column():
    for attr in ('description', 'code', 'title', 'slug'):
        if hasattr(Role, attr):
            return attr
    return None


def get_or_create_role(label, is_admin=False):
    col_name = _role_text_column()
    if col_name:
        col = getattr(Role, col_name)
        candidates = (
            ('ADMINISTRADOR', 'ADMIN', 'SUPERADMIN')
            if is_admin
            else ('AFILIADO', 'AFFILIATE', 'SOCIO', 'CONDUCTOR', 'CHOFER')
        )
        role = Role.query.filter(func.upper(col).in_(candidates)).first()
        if role:
            return role

    if is_admin:
        role_by_id_1 = Role.query.get(1)
        if role_by_id_1:
            return role_by_id_1

    kwargs = {}
    if col_name:
        kwargs[col_name] = label
    role = Role(**kwargs)
    db.session.add(role)
    db.session.flush()
    return role


def get_system_roles():
    admin_role = get_or_create_role('Administrador', is_admin=True)
    affiliate_role = get_or_create_role('Afiliado', is_admin=False)
    db.session.commit()
    return admin_role, affiliate_role


def is_affiliate_only(user=None):
    target = user or current_user
    if not target or not getattr(target, 'is_authenticated', False):
        return False
    role_desc = ''
    if getattr(target, 'role', None):
        for attr in ('description', 'code', 'title', 'slug'):
            if hasattr(target.role, attr) and getattr(target.role, attr):
                role_desc = str(getattr(target.role, attr)).strip().upper()
                break
    return role_desc in ('AFILIADO', 'AFFILIATE', 'SOCIO', 'CONDUCTOR', 'CHOFER')


def admin_required(view_func):
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('bp_auth.login'))
        if is_affiliate_only(current_user):
            flash('Tu cuenta tiene acceso exclusivo a tu portal de afiliado.', 'info')
            return redirect(url_for('bp_affiliates.mi_perfil'))
        return view_func(*args, **kwargs)
    return wrapped_view