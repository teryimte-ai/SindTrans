from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy import or_, func
from blueprintapp.auth.models import User
from blueprintapp.auth.utils import is_affiliate_only

bp_auth = Blueprint('bp_auth', __name__, template_folder='templates')


@bp_auth.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if is_affiliate_only(current_user):
            return redirect(url_for('bp_affiliates.mi_perfil'))
        return redirect(url_for('bp_core.dashboard'))

    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip().lower()
        password = request.form.get('password', '')
        remember = bool(request.form.get('remember'))

        user = User.query.filter(
            or_(
                func.lower(User.email) == identifier,
                func.lower(User.username) == identifier
            )
        ).first()

        if user and user.check_password(password):
            if not user.is_active:
                flash('Tu cuenta está inactiva. Contacta con la directiva del sindicato.', 'warning')
                return render_template('auth/login.html')

            login_user(user, remember=remember)

            if is_affiliate_only(user):
                return redirect(url_for('bp_affiliates.mi_perfil'))

            next_page = request.args.get('next')
            if next_page and next_page.startswith('/') and not next_page.startswith('//'):
                return redirect(next_page)
            return redirect(url_for('bp_core.dashboard'))

        flash('Correo/usuario o contraseña incorrectos.', 'danger')

    return render_template('auth/login.html')


@bp_auth.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Has cerrado sesión correctamente.', 'info')
    return redirect(url_for('bp_core.index'))
