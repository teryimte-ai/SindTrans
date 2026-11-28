from flask import Blueprint
from flask_login import login_required

bp_sanctions = Blueprint('bp_sanctions', __name__, template_folder='templates')

@bp_sanctions.route('/')
@login_required
def listar():
    return "Módulo Sanciones (en construcción)"