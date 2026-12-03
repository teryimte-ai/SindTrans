import base64
import os
import re
import uuid
from datetime import date, datetime
from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app
from flask_login import login_required, current_user
from sqlalchemy import or_, func
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename
from blueprintapp import db
from blueprintapp.affiliates.models import Affiliate
from blueprintapp.auth.models import User, Role
from blueprintapp.vehicles.models import Vehicle
from blueprintapp.routes_manager.models import RouteVehicle
from blueprintapp.contributions.models import Contribution
from blueprintapp.sanctions.models import Sanction
from blueprintapp.auth.utils import get_system_roles, admin_required

bp_affiliates = Blueprint('bp_affiliates', __name__, template_folder='templates')

VALID_TYPES = ('PROPIETARIO', 'CHOFER', 'AMBOS')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}


def _allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _parse_date(date_str):
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def _split_full_name(full_name):
    parts = [p for p in full_name.strip().split() if p]
    if not parts:
        return 'Afiliado', 'Sindicato'
    if len(parts) == 1:
        return parts[0], 'Sindicato'
    first_name = parts[0]
    last_name = ' '.join(parts[1:])
    return first_name, last_name


def _get_or_create_affiliate_role():
    # Buscar en columnas comunes del modelo Role evitando 'name'
    for attr in ('description', 'code', 'title', 'slug'):
        if hasattr(Role, attr):
            col = getattr(Role, attr)
            role = Role.query.filter(
                func.upper(col).in_(('AFILIADO', 'AFFILIATE', 'SOCIO', 'CONDUCTOR', 'CHOFER'))
            ).first()
            if role:
                return role.id

    first_role = Role.query.first()
    if first_role:
        return first_role.id

    # Si la tabla roles está vacía, crear un rol básico usando los campos disponibles
    kwargs = {}
    if hasattr(Role, 'description'):
        kwargs['description'] = 'Afiliado'
    if hasattr(Role, 'code'):
        kwargs['code'] = 'AFILIADO'

    new_role = Role(**kwargs)
    db.session.add(new_role)
    db.session.flush()
    return new_role.id


def _generate_unique_username(base_text):
    slug = re.sub(r'[^a-z0-9_]+', '', base_text.lower().replace(' ', '_'))[:20] or 'afiliado'
    candidate = slug
    counter = 1
    while User.query.filter_by(username=candidate).first():
        candidate = f"{slug[:16]}_{counter}"
        counter += 1
    return candidate

def _sync_affiliate_user(affiliate, email, password, full_name, selected_role_id=None):
    """Crea o actualiza la cuenta del afiliado con el rol elegido (Afiliado o Administrador)."""
    email = (email or '').strip().lower()
    password = (password or '').strip()
    admin_role, affiliate_role = get_system_roles()
    target_role_id = int(selected_role_id) if str(selected_role_id or '').isdigit() else affiliate_role.id

    if not email and not affiliate.user:
        return None

    first_name, last_name = _split_full_name(full_name)

    if affiliate.user:
        user = affiliate.user
        user.first_name = first_name
        user.last_name = last_name
        user.role_id = target_role_id
        if email:
            existing_email = User.query.filter(User.email == email, User.id != user.id).first()
            if existing_email:
                raise ValueError('Ese correo electrónico ya está en uso por otro usuario.')
            user.email = email
        if password:
            user.set_password(password)
        user.is_active = affiliate.is_active
        return user.id

    if email:
        existing_email = User.query.filter_by(email=email).first()
        if existing_email:
            raise ValueError('Ese correo electrónico ya está en uso por otro usuario.')
        if not password:
            raise ValueError('Debes ingresar una contraseña para crear el acceso del afiliado.')

        new_user = User(
            username=_generate_unique_username(affiliate.internal_number or affiliate.document_id),
            email=email,
            first_name=first_name,
            last_name=last_name,
            role_id=target_role_id,
            is_active=affiliate.is_active,
        )
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.flush()
        return new_user.id

    return None


def _get_upload_folder():
    folder = os.path.join(current_app.static_folder, 'uploads', 'affiliates')
    os.makedirs(folder, exist_ok=True)
    return folder


def _delete_old_photo(filename):
    if not filename:
        return
    path = os.path.join(_get_upload_folder(), filename)
    if os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _save_affiliate_photo(file_storage, base64_data, old_filename=None):
    upload_folder = _get_upload_folder()

    if base64_data and base64_data.startswith('data:image/'):
        try:
            header, encoded = base64_data.split(',', 1)
            ext = 'jpg'
            if 'image/png' in header:
                ext = 'png'
            elif 'image/webp' in header:
                ext = 'webp'

            new_filename = f"aff_{uuid.uuid4().hex[:12]}.{ext}"
            filepath = os.path.join(upload_folder, new_filename)
            with open(filepath, 'wb') as f:
                f.write(base64.b64decode(encoded))

            _delete_old_photo(old_filename)
            return new_filename
        except Exception:
            return old_filename

    if file_storage and file_storage.filename:
        clean_name = secure_filename(file_storage.filename)
        if _allowed_file(clean_name):
            ext = clean_name.rsplit('.', 1)[1].lower()
            new_filename = f"aff_{uuid.uuid4().hex[:12]}.{ext}"
            filepath = os.path.join(upload_folder, new_filename)
            file_storage.save(filepath)

            _delete_old_photo(old_filename)
            return new_filename

    return old_filename

def _get_all_roles():
    """Obtiene todos los roles existentes en la BD y garantiza que exista el rol Afiliado."""
    roles = Role.query.order_by(Role.id.asc()).all()
    has_affiliate = any(
        'AFILIADO' in str(getattr(r, 'description', '') or getattr(r, 'name', '') or '').upper()
        for r in roles
    )
    if not has_affiliate:
        kwargs = {}
        if hasattr(Role, 'description'):
            kwargs['description'] = 'Afiliado'
        elif hasattr(Role, 'name'):
            kwargs['name'] = 'Afiliado'
        new_role = Role(**kwargs)
        db.session.add(new_role)
        db.session.commit()
        roles = Role.query.order_by(Role.id.asc()).all()
    return roles


@bp_affiliates.route('/')
@login_required
def listar():
    q = request.args.get('q', '').strip()
    tipo = request.args.get('tipo', '').strip().upper()
    estado = request.args.get('estado', '').strip().lower()

    query = Affiliate.query

    if q:
        like_q = f"%{q}%"
        query = query.filter(
            or_(
                Affiliate.internal_number.ilike(like_q),
                Affiliate.name.ilike(like_q),
                Affiliate.document_id.ilike(like_q),
                Affiliate.phone.ilike(like_q),
            )
        )

    if tipo in VALID_TYPES:
        query = query.filter(Affiliate.affiliate_type == tipo)

    if estado == 'activos':
        query = query.filter(Affiliate.is_active.is_(True))
    elif estado == 'inactivos':
        query = query.filter(Affiliate.is_active.is_(False))

    affiliates = query.order_by(Affiliate.is_active.desc(), Affiliate.internal_number.asc()).all()

    counts = {
        'total': Affiliate.query.count(),
        'activos': Affiliate.query.filter_by(is_active=True).count(),
        'propietarios': Affiliate.query.filter(
            Affiliate.is_active.is_(True),
            Affiliate.affiliate_type.in_(('PROPIETARIO', 'AMBOS'))
        ).count(),
        'choferes': Affiliate.query.filter(
            Affiliate.is_active.is_(True),
            Affiliate.affiliate_type.in_(('CHOFER', 'AMBOS'))
        ).count(),
    }

    return render_template(
        'affiliates/listar.html',
        affiliates=affiliates,
        counts=counts,
        q=q,
        tipo=tipo,
        estado=estado,
    )


@bp_affiliates.route('/crear', methods=['GET', 'POST'])
@login_required
def crear():
    default_reg_date = date.today().strftime('%Y-%m-%d')
    default_internal_number = _next_internal_number()
    roles_list = _get_all_roles()

    if request.method == 'POST':
        internal_number = _next_internal_number()
        name = request.form.get('name', '').strip()
        document_id = request.form.get('document_id', '').strip().upper()
        affiliate_type = request.form.get('affiliate_type', 'PROPIETARIO').strip().upper()
        phone = request.form.get('phone', '').strip() or None
        address = request.form.get('address', '').strip() or None
        observation = request.form.get('observation', '').strip() or None
        registration_date = _parse_date(request.form.get('registration_date', '')) or date.today()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        role_id_raw = request.form.get('role_id', '').strip()
        is_active = bool(request.form.get('is_active'))

        photo_file = request.files.get('photo_file')
        photo_data = request.form.get('photo_data', '').strip()

        # 1. Validaciones ANTES de agregar nada a la sesión de BD
        if not name or not document_id:
            flash('Nombre completo y documento de identidad son obligatorios.', 'warning')
            return render_template(
                'affiliates/crear.html',
                form_data=request.form,
                default_reg_date=default_reg_date,
                default_internal_number=internal_number,
                roles_list=roles_list,
            )

        if Affiliate.query.filter_by(document_id=document_id).first():
            flash(f'La Cédula de Identidad "{document_id}" ya pertenece a otro afiliado.', 'danger')
            return render_template(
                'affiliates/crear.html',
                form_data=request.form,
                default_reg_date=default_reg_date,
                default_internal_number=internal_number,
                roles_list=roles_list,
            )

        if email:
            if User.query.filter_by(email=email).first():
                flash(f'El correo "{email}" ya está registrado en el sistema.', 'danger')
                return render_template(
                    'affiliates/crear.html',
                    form_data=request.form,
                    default_reg_date=default_reg_date,
                    default_internal_number=internal_number,
                    roles_list=roles_list,
                )
            if not password:
                flash('Si ingresas un correo de acceso, debes escribir una contraseña para el afiliado.', 'warning')
                return render_template(
                    'affiliates/crear.html',
                    form_data=request.form,
                    default_reg_date=default_reg_date,
                    default_internal_number=internal_number,
                    roles_list=roles_list,
                )

        if affiliate_type not in VALID_TYPES:
            affiliate_type = 'PROPIETARIO'

        saved_photo = _save_affiliate_photo(photo_file, photo_data)

        try:
            new_user_id = None
            if email and password:
                first_name, last_name = _split_full_name(name)
                default_aff_role = next(
                    (r for r in roles_list if 'AFILIADO' in str(getattr(r, 'description', '') or getattr(r, 'name', '')).upper()),
                    roles_list[-1]
                )
                target_role_id = int(role_id_raw) if role_id_raw.isdigit() else default_aff_role.id

                new_user = User(
                    username=_generate_unique_username(internal_number or document_id),
                    email=email,
                    first_name=first_name,
                    last_name=last_name,
                    role_id=target_role_id,
                    is_active=is_active,
                )
                new_user.set_password(password)
                db.session.add(new_user)
                db.session.flush()
                new_user_id = new_user.id

            affiliate = Affiliate(
                internal_number=internal_number,
                name=name,
                document_id=document_id,
                affiliate_type=affiliate_type,
                phone=phone,
                address=address,
                observation=observation,
                photo_filename=saved_photo,
                registration_date=registration_date,
                user_id=new_user_id,
                is_active=is_active,
                creation_user_id=current_user.id,
            )
            db.session.add(affiliate)
            db.session.commit()
            flash(f'Afiliado "{affiliate.name}" ({affiliate.internal_number}) registrado correctamente.', 'success')
            return redirect(url_for('bp_affiliates.listar'))

        except IntegrityError:
            db.session.rollback()
            _delete_old_photo(saved_photo)
            flash('No se pudo guardar: verifica que el CI o correo no estén repetidos.', 'danger')
            return render_template(
                'affiliates/crear.html',
                form_data=request.form,
                default_reg_date=default_reg_date,
                default_internal_number=_next_internal_number(),
                roles_list=roles_list,
            )

    return render_template(
        'affiliates/crear.html',
        form_data={},
        default_reg_date=default_reg_date,
        default_internal_number=default_internal_number,
        roles_list=roles_list,
    )
def _next_internal_number():
    max_num = 0
    rows = db.session.query(Affiliate.internal_number).filter(
        Affiliate.internal_number.isnot(None)
    ).all()
    for (raw_val,) in rows:
        digits = ''.join(ch for ch in str(raw_val) if ch.isdigit())
        if digits:
            num = int(digits)
            if num > max_num:
                max_num = num
    return f"INT-{max_num + 1:03d}"

@bp_affiliates.route('/<int:affiliate_id>/editar', methods=['GET', 'POST'])
@login_required
def editar(affiliate_id):
    affiliate = Affiliate.query.get_or_404(affiliate_id)
    roles_list = _get_all_roles()  # 1. Definir roles_list al inicio

    if request.method == 'POST':
        internal_number = request.form.get('internal_number', '').strip().upper()
        name = request.form.get('name', '').strip()
        document_id = request.form.get('document_id', '').strip().upper()
        affiliate_type = request.form.get('affiliate_type', 'PROPIETARIO').strip().upper()
        phone = request.form.get('phone', '').strip() or None
        address = request.form.get('address', '').strip() or None
        observation = request.form.get('observation', '').strip() or None
        registration_date = _parse_date(request.form.get('registration_date', '')) or affiliate.registration_date or date.today()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        role_id_raw = request.form.get('role_id', '').strip()
        is_active = bool(request.form.get('is_active'))
        remove_photo = bool(request.form.get('remove_photo'))

        photo_file = request.files.get('photo_file')
        photo_data = request.form.get('photo_data', '').strip()

        if not internal_number or not name or not document_id:
            flash('Número interno, nombre completo y documento de identidad son obligatorios.', 'warning')
            return render_template('affiliates/editar.html', affiliate=affiliate, roles_list=roles_list)

        if affiliate_type not in VALID_TYPES:
            affiliate_type = 'PROPIETARIO'

        conflicto = Affiliate.query.filter(
            Affiliate.id != affiliate.id,
            or_(
                Affiliate.internal_number == internal_number,
                Affiliate.document_id == document_id,
            )
        ).first()
        if conflicto:
            flash('Otro afiliado ya utiliza ese número interno o documento de identidad.', 'danger')
            return render_template('affiliates/editar.html', affiliate=affiliate, roles_list=roles_list)

        affiliate.internal_number = internal_number
        affiliate.name = name
        affiliate.document_id = document_id
        affiliate.affiliate_type = affiliate_type
        affiliate.phone = phone
        affiliate.address = address
        affiliate.observation = observation
        affiliate.registration_date = registration_date
        affiliate.is_active = is_active

        try:
            # 2. Sincronizar usuario ANTES de tocar archivos físicos de fotos
            affiliate.user_id = _sync_affiliate_user(affiliate, email, password, name)
            
            # Actualizar rol si el usuario existe y se seleccionó uno en el formulario
            if affiliate.user and role_id_raw.isdigit():
                affiliate.user.role_id = int(role_id_raw)

            # 3. Gestionar la foto solo cuando la BD ya validó usuario y correo
            if remove_photo and not photo_data and not (photo_file and photo_file.filename):
                _delete_old_photo(affiliate.photo_filename)
                affiliate.photo_filename = None
            else:
                affiliate.photo_filename = _save_affiliate_photo(
                    photo_file, photo_data, old_filename=affiliate.photo_filename
                )

            db.session.commit()
            flash(f'Datos de "{affiliate.name}" actualizados correctamente.', 'success')
            return redirect(url_for('bp_affiliates.listar'))

        except ValueError as ve:
            db.session.rollback()
            flash(str(ve), 'warning')
            return render_template('affiliates/editar.html', affiliate=affiliate, roles_list=roles_list)
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar el cambio por un conflicto de datos únicos.', 'danger')
            return render_template('affiliates/editar.html', affiliate=affiliate, roles_list=roles_list)

    return render_template('affiliates/editar.html', affiliate=affiliate, roles_list=roles_list)



@bp_affiliates.route('/<int:affiliate_id>/toggle-estado', methods=['POST'])
@login_required
def toggle_estado(affiliate_id):
    affiliate = Affiliate.query.get_or_404(affiliate_id)
    affiliate.is_active = not affiliate.is_active
    if affiliate.user:
        affiliate.user.is_active = affiliate.is_active
    db.session.commit()

    estado_texto = 'activado' if affiliate.is_active else 'desactivado'
    flash(f'Afiliado "{affiliate.name}" {estado_texto}.', 'info')
    return redirect(url_for('bp_affiliates.listar'))


@bp_affiliates.route('/mi-perfil')
@login_required
def mi_perfil():
    """Portal del afiliado: muestra sus vehículos/grupo, rutas asignadas, aportes y sanciones."""
    affiliate = Affiliate.query.filter_by(user_id=current_user.id).first()
    if not affiliate:
        flash('Tu cuenta no está vinculada a un perfil de afiliado.', 'info')
        return redirect(url_for('bp_core.dashboard'))

    vehicles = Vehicle.query.filter(
        or_(Vehicle.owner_id == affiliate.id, Vehicle.driver_id == affiliate.id)
    ).all()
    vehicle_ids = [v.id for v in vehicles]

    route_assignments = []
    if vehicle_ids:
        route_assignments = (
            RouteVehicle.query.filter(
                RouteVehicle.vehicle_id.in_(vehicle_ids),
                RouteVehicle.is_active.is_(True)
            ).all()
        )

    contributions = (
        Contribution.query.filter_by(affiliate_id=affiliate.id)
        .order_by(Contribution.period.desc(), Contribution.id.desc())
        .all()
    )
    sanctions = (
        Sanction.query.filter_by(affiliate_id=affiliate.id)
        .order_by(Sanction.id.desc())
        .all()
    )

    return render_template(
        'affiliates/mi_perfil.html',
        affiliate=affiliate,
        vehicles=vehicles,
        route_assignments=route_assignments,
        contributions=contributions,
        sanctions=sanctions,
    )
@bp_affiliates.route('/<int:affiliate_id>/eliminar', methods=['POST'])
@login_required
def eliminar(affiliate_id):
    affiliate = Affiliate.query.get_or_404(affiliate_id)

    # Verificar si tiene vehículos (como propietario o chofer)
    has_vehicles = Vehicle.query.filter(
        or_(Vehicle.owner_id == affiliate.id, Vehicle.driver_id == affiliate.id)
    ).first() is not None

    # Verificar si tiene aportes o sanciones
    has_contributions = Contribution.query.filter_by(affiliate_id=affiliate.id).first() is not None
    has_sanctions = Sanction.query.filter_by(affiliate_id=affiliate.id).first() is not None

    # Verificar hojas de ruta si el modelo está disponible
    has_dispatches = False
    try:
        from blueprintapp.dispatches.models import RouteDispatch
        if hasattr(RouteDispatch, 'driver_id'):
            has_dispatches = RouteDispatch.query.filter_by(driver_id=affiliate.id).first() is not None
        elif hasattr(RouteDispatch, 'affiliate_id'):
            has_dispatches = RouteDispatch.query.filter_by(affiliate_id=affiliate.id).first() is not None
    except Exception:
        pass

    if has_vehicles or has_contributions or has_sanctions or has_dispatches:
        flash(
            f'No se puede eliminar a "{affiliate.name}" porque tiene historial operativo '
            f'(vehículos, aportes, hojas de ruta o sanciones). Puedes desactivarlo para conservar su historial.',
            'warning'
        )
        return redirect(url_for('bp_affiliates.listar'))

    photo_to_delete = affiliate.photo_filename
    linked_user = affiliate.user
    aff_name = affiliate.name

    try:
        db.session.delete(affiliate)
        # Eliminar también su usuario de acceso si no es el usuario logueado actualmente
        if linked_user and linked_user.id != current_user.id:
            db.session.delete(linked_user)

        db.session.commit()
        _delete_old_photo(photo_to_delete)
        flash(f'Afiliado "{aff_name}" eliminado permanentemente.', 'success')
    except IntegrityError:
        db.session.rollback()
        flash(
            f'No se pudo eliminar a "{aff_name}" por dependencias en la base de datos. Intenta desactivarlo.',
            'danger'
        )

    return redirect(url_for('bp_affiliates.listar'))