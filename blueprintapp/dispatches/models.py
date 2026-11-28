from datetime import datetime
from blueprintapp import db


class RouteDispatch(db.Model):
    __tablename__ = 'route_dispatches'

    id = db.Column(db.Integer, primary_key=True)
    mark_date = db.Column(db.Date, nullable=False)
    mark_hour = db.Column(db.Time, nullable=False)
    shift = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False, default=0.00)
    route_id = db.Column(db.Integer, db.ForeignKey('routes.id'), nullable=False)
    vehicle_id = db.Column(db.Integer, db.ForeignKey('vehicles.id'), nullable=False)
    driver_id = db.Column(db.Integer, db.ForeignKey('affiliates.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='REGISTRADO')
    observation = db.Column(db.Text)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    route = db.relationship('Route', back_populates='dispatches')
    vehicle = db.relationship('Vehicle', back_populates='dispatches')
    driver = db.relationship('Affiliate', foreign_keys=[driver_id])
    creator = db.relationship('User', foreign_keys=[creation_user_id])