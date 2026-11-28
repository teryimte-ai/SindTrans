from datetime import datetime
from blueprintapp import db


class Contribution(db.Model):
    __tablename__ = 'contributions'

    id = db.Column(db.Integer, primary_key=True)
    affiliate_id = db.Column(db.Integer, db.ForeignKey('affiliates.id'), nullable=False)
    concept = db.Column(db.String(100), nullable=False)
    period = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    receipt_number = db.Column(db.String(50), unique=True)
    payment_date = db.Column(db.Date)
    status = db.Column(db.String(20), nullable=False, default='PENDIENTE')
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    affiliate = db.relationship('Affiliate', back_populates='contributions')
    creator = db.relationship('User', foreign_keys=[creation_user_id])