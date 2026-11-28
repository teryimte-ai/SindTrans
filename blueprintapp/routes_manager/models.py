from datetime import datetime
from blueprintapp import db


class Route(db.Model):
    __tablename__ = 'routes'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    origin = db.Column(db.String(100), nullable=False)
    destination = db.Column(db.String(100), nullable=False)
    fare = db.Column(db.Numeric(10, 2), nullable=False)
    observation = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    creator = db.relationship('User', foreign_keys=[creation_user_id])
    vehicle_assignments = db.relationship('RouteVehicle', back_populates='route', lazy=True)
    dispatches = db.relationship('RouteDispatch', back_populates='route', lazy=True)


class RouteVehicle(db.Model):
    __tablename__ = 'routes_vehicles'
    __table_args__ = (db.UniqueConstraint('route_id', 'vehicle_id', name='uq_route_vehicle'),)

    id = db.Column(db.Integer, primary_key=True)
    route_id = db.Column(db.Integer, db.ForeignKey('routes.id'), nullable=False)
    vehicle_id = db.Column(db.Integer, db.ForeignKey('vehicles.id'), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    route = db.relationship('Route', back_populates='vehicle_assignments')
    vehicle = db.relationship('Vehicle', back_populates='route_assignments')
    creator = db.relationship('User', foreign_keys=[creation_user_id])