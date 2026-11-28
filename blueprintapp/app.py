import os
from flask import Flask
from flask_login import current_user
from blueprintapp import db, migrate, login_manager
from blueprintapp.auth.models import Role, User
from blueprintapp.auth.utils import is_affiliate_only


def create_app():
    app = Flask(__name__, template_folder='templates')
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'sindtrans-secret-key-2026')
    app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///bd_sindtrans.db')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = 'bp_auth.login'

    # Importar modelos para que Flask-Migrate reconozca todas las tablas
    from blueprintapp.auth.models import Role, Module, Access, User
    from blueprintapp.affiliates.models import Affiliate
    from blueprintapp.vehicles.models import Vehicle
    from blueprintapp.routes_manager.models import Route, RouteVehicle
    from blueprintapp.dispatches.models import RouteDispatch
    from blueprintapp.contributions.models import Contribution
    from blueprintapp.sanctions.models import Sanction

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    @app.context_processor
    def inject_globals():
        return {
            'is_affiliate_user': is_affiliate_only(current_user)
        }

    # Importaciones dentro de la función para evitar bucles
    from blueprintapp.core.routes import bp_core
    from blueprintapp.auth.routes import bp_auth
    from blueprintapp.affiliates.routes import bp_affiliates
    from blueprintapp.vehicles.routes import bp_vehicles
    from blueprintapp.routes_manager.routes import bp_routes
    from blueprintapp.dispatches.routes import bp_dispatches
    from blueprintapp.contributions.routes import bp_contributions
    from blueprintapp.sanctions.routes import bp_sanctions

    app.register_blueprint(bp_core, url_prefix='/')
    app.register_blueprint(bp_auth, url_prefix='/auth')
    app.register_blueprint(bp_affiliates, url_prefix='/affiliates')
    app.register_blueprint(bp_vehicles, url_prefix='/vehicles')
    app.register_blueprint(bp_routes, url_prefix='/routes')
    app.register_blueprint(bp_dispatches, url_prefix='/dispatches')
    app.register_blueprint(bp_contributions, url_prefix='/contributions')
    app.register_blueprint(bp_sanctions, url_prefix='/sanctions')

    return app