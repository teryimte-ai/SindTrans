from flask import Blueprint
from flask_login import login_required

bp_vehicles = Blueprint('bp_vehicles', __name__, template_folder='templates')

@bp_vehicles.route('/')
@login_required
def listar():
    return "Módulo Vehículos (en construcción)"