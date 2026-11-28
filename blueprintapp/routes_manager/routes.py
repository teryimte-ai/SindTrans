from flask import Blueprint
from flask_login import login_required

bp_routes = Blueprint('bp_routes', __name__, template_folder='templates')

@bp_routes.route('/')
@login_required
def listar():
    return "Módulo Rutas (en construcción)"