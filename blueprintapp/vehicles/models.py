from datetime import datetime
from blueprintapp import db


class Vehicle(db.Model):
    __tablename__ = 'vehicles'

    id = db.Column(db.Integer, primary_key=True)
    plate = db.Column(db.String(15), nullable=False, unique=True)
    brand = db.Column(db.String(50), nullable=False)
    model_year = db.Column(db.Integer)
    owner_id = db.Column(db.Integer, db.ForeignKey('affiliates.id'), nullable=False)
    driver_id = db.Column(db.Integer, db.ForeignKey('affiliates.id'), nullable=True)
    soat_expiration = db.Column(db.Date)
    inspection_expiration = db.Column(db.Date)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    owner = db.relationship('Affiliate', foreign_keys=[owner_id], back_populates='owned_vehicles')
    driver = db.relationship('Affiliate', foreign_keys=[driver_id], back_populates='driven_vehicles')
    creator = db.relationship('User', foreign_keys=[creation_user_id])
    route_assignments = db.relationship('RouteVehicle', back_populates='vehicle', lazy=True)
    dispatches = db.relationship('RouteDispatch', back_populates='vehicle', lazy=True)
    sanctions = db.relationship('Sanction', back_populates='vehicle', lazy=True)