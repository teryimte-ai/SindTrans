from datetime import datetime, date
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
    daily_group_assignments = db.relationship('DailyRouteGroupAssignment', back_populates='route', lazy=True)
    group = db.relationship('RouteGroup', back_populates='route', uselist=False)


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


class RouteGroup(db.Model):
    __tablename__ = 'route_groups'
    __table_args__ = (
        db.UniqueConstraint('route_id', name='uq_route_groups_route_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    route_id = db.Column(db.Integer, db.ForeignKey('routes.id'), nullable=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    observation = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    route = db.relationship('Route', back_populates='group')
    creator = db.relationship('User', foreign_keys=[creation_user_id])
    members = db.relationship('RouteGroupMember', back_populates='group', cascade='all, delete-orphan', lazy=True)
    daily_assignments = db.relationship('DailyRouteGroupAssignment', back_populates='group', lazy=True)

class RouteGroupMember(db.Model):
    __tablename__ = 'route_group_members'
    __table_args__ = (
        db.UniqueConstraint('group_id', 'vehicle_id', name='uq_group_vehicle'),
    )

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('route_groups.id'), nullable=False)
    vehicle_id = db.Column(db.Integer, db.ForeignKey('vehicles.id'), nullable=False)
    driver_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    group = db.relationship('RouteGroup', back_populates='members')
    vehicle = db.relationship('Vehicle')
    driver = db.relationship('User', foreign_keys=[driver_user_id])
    creator = db.relationship('User', foreign_keys=[creation_user_id])


class DailyRouteGroupAssignment(db.Model):
    __tablename__ = 'daily_route_group_assignments'
    __table_args__ = (
        db.UniqueConstraint('group_id', 'schedule_date', name='uq_group_schedule_date'),
    )

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('route_groups.id'), nullable=False)
    route_id = db.Column(db.Integer, db.ForeignKey('routes.id'), nullable=False)
    schedule_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    observation = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    creation_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    creation_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    group = db.relationship('RouteGroup', back_populates='daily_assignments')
    route = db.relationship('Route', back_populates='daily_group_assignments')
    creator = db.relationship('User', foreign_keys=[creation_user_id])