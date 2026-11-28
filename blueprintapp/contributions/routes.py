from flask import Blueprint
from flask_login import login_required

bp_contributions = Blueprint('bp_contributions', __name__, template_folder='templates')

@bp_contributions.route('/')
@login_required
def listar():
    return "Módulo Aportes (en construcción)"