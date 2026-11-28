from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
login_manager.login_view = 'bp_auth.login'
login_manager.login_message = 'Inicia sesión para acceder a este módulo.'
login_manager.login_message_category = 'warning'