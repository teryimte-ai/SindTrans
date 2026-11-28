from datetime import datetime
from blueprintapp import db


class Sanction(db.Model):
    __tablename__ = 'sanctions'

    id = db.Column(db.Integer, primary_key=True)
    affiliate_id = db.Column(db.Integer, db.ForeignKey('affiliates.id'), nullable=False)
    vehicle_id = db.Column(db.Integer, db.ForeignKey('vehicles.id'), nullable=True)
    reason = db.Column(db.Text, nullable=False)
    fine_amount = db.Column(db.Numeric(10, 2), nullable=False, default=0.00)
    suspension_days = db.Column(db.Integer, nullable=False, default=0)
    sanction_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='ACTIVA')
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    affiliate = db.relationship('Affiliate', back_populates='sanctions')
    vehicle = db.relationship('Vehicle', back_populates='sanctions')
    creator = db.relationship('User', foreign_keys=[creation_user_id])