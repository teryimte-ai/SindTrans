from flask import Blueprint
from flask_login import login_required

bp_dispatches = Blueprint('bp_dispatches', __name__, template_folder='templates')

@bp_dispatches.route('/')
@login_required
def listar():
    return "Módulo Hojas de Ruta (en construcción)"