from datetime import date, datetime
from blueprintapp import db


class Affiliate(db.Model):
    __tablename__ = 'affiliates'

    id = db.Column(db.Integer, primary_key=True)
    internal_number = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    document_id = db.Column(db.String(30), unique=True, nullable=False)
    affiliate_type = db.Column(db.String(20), nullable=False, default='PROPIETARIO')
    phone = db.Column(db.String(30), nullable=True)
    address = db.Column(db.String(255), nullable=True)
    observation = db.Column(db.Text, nullable=True)
    photo_filename = db.Column(db.String(255), nullable=True)
    registration_date = db.Column(db.Date, nullable=False, default=date.today)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('affiliate_profile', uselist=False))

    creator = db.relationship('User', foreign_keys=[creation_user_id])
    owned_vehicles = db.relationship('Vehicle', foreign_keys='Vehicle.owner_id', back_populates='owner')
    driven_vehicles = db.relationship('Vehicle', foreign_keys='Vehicle.driver_id', back_populates='driver')
    contributions = db.relationship('Contribution', back_populates='affiliate', lazy=True)
    sanctions = db.relationship('Sanction', back_populates='affiliate', lazy=True)