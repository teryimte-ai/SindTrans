CREATE TABLE modules (
	id INTEGER NOT NULL, 
	description VARCHAR(50) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (description)
);

CREATE TABLE roles (
	id INTEGER NOT NULL, 
	description VARCHAR(50) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (description)
);

CREATE TABLE access (
	id INTEGER NOT NULL, 
	module_id INTEGER NOT NULL, 
	role_id INTEGER NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(module_id) REFERENCES modules (id), 
	FOREIGN KEY(role_id) REFERENCES roles (id), 
	CONSTRAINT uq_module_role UNIQUE (module_id, role_id)
);

CREATE TABLE users (
	id INTEGER NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	first_name VARCHAR(80) NOT NULL, 
	last_name VARCHAR(80) NOT NULL, 
	email VARCHAR(120) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role_id INTEGER NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(role_id) REFERENCES roles (id), 
	UNIQUE (email), 
	UNIQUE (username)
);

CREATE TABLE routes (
	id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	origin VARCHAR(100) NOT NULL, 
	destination VARCHAR(100) NOT NULL, 
	fare NUMERIC(10, 2) NOT NULL, 
	observation TEXT, 
	is_active BOOLEAN NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	UNIQUE (name)
);

CREATE TABLE contributions (
	id INTEGER NOT NULL, 
	affiliate_id INTEGER NOT NULL, 
	concept VARCHAR(100) NOT NULL, 
	period VARCHAR(20) NOT NULL, 
	amount NUMERIC(10, 2) NOT NULL, 
	receipt_number VARCHAR(50), 
	payment_date DATE, 
	status VARCHAR(20) NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(affiliate_id) REFERENCES affiliates (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	UNIQUE (receipt_number)
);

CREATE TABLE vehicles (
	id INTEGER NOT NULL, 
	plate VARCHAR(15) NOT NULL, 
	brand VARCHAR(50) NOT NULL, 
	model_year INTEGER, 
	owner_id INTEGER NOT NULL, 
	driver_id INTEGER, 
	soat_expiration DATE, 
	inspection_expiration DATE, 
	is_active BOOLEAN NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	FOREIGN KEY(driver_id) REFERENCES affiliates (id), 
	FOREIGN KEY(owner_id) REFERENCES affiliates (id), 
	UNIQUE (plate)
);

CREATE TABLE route_dispatches (
	id INTEGER NOT NULL, 
	mark_date DATE NOT NULL, 
	mark_hour TIME NOT NULL, 
	shift VARCHAR(20) NOT NULL, 
	amount NUMERIC(10, 2) NOT NULL, 
	route_id INTEGER NOT NULL, 
	vehicle_id INTEGER NOT NULL, 
	driver_id INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	observation TEXT, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	FOREIGN KEY(driver_id) REFERENCES affiliates (id), 
	FOREIGN KEY(route_id) REFERENCES routes (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE TABLE routes_vehicles (
	id INTEGER NOT NULL, 
	route_id INTEGER NOT NULL, 
	vehicle_id INTEGER NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	FOREIGN KEY(route_id) REFERENCES routes (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), 
	CONSTRAINT uq_route_vehicle UNIQUE (route_id, vehicle_id)
);

CREATE TABLE sanctions (
	id INTEGER NOT NULL, 
	affiliate_id INTEGER NOT NULL, 
	vehicle_id INTEGER, 
	reason TEXT NOT NULL, 
	fine_amount NUMERIC(10, 2) NOT NULL, 
	suspension_days INTEGER NOT NULL, 
	sanction_date DATE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(affiliate_id) REFERENCES affiliates (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE TABLE "affiliates" (
	id INTEGER NOT NULL, 
	internal_number VARCHAR(20) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	document_id VARCHAR(30) NOT NULL, 
	affiliate_type VARCHAR(20) NOT NULL, 
	phone VARCHAR(30), 
	address VARCHAR(255), 
	observation TEXT, 
	is_active BOOLEAN NOT NULL, 
	creation_user_id INTEGER, 
	creation_date DATETIME NOT NULL, 
	photo_filename VARCHAR(255), 
	registration_date DATE NOT NULL, 
	user_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_affiliates_user_id UNIQUE (user_id), 
	CONSTRAINT fk_affiliates_user_id FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (internal_number), 
	UNIQUE (document_id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id)
);

CREATE TABLE daily_route_group_assignments (
	id INTEGER NOT NULL, 
	group_id INTEGER NOT NULL, 
	route_id INTEGER NOT NULL, 
	schedule_date DATE NOT NULL, 
	observation TEXT, 
	is_active BOOLEAN NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	FOREIGN KEY(group_id) REFERENCES route_groups (id), 
	FOREIGN KEY(route_id) REFERENCES routes (id), 
	CONSTRAINT uq_group_schedule_date UNIQUE (group_id, schedule_date)
);

CREATE TABLE route_group_members (
	id INTEGER NOT NULL, 
	group_id INTEGER NOT NULL, 
	vehicle_id INTEGER NOT NULL, 
	driver_user_id INTEGER, 
	is_active BOOLEAN NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	FOREIGN KEY(driver_user_id) REFERENCES users (id), 
	FOREIGN KEY(group_id) REFERENCES route_groups (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), 
	CONSTRAINT uq_group_vehicle UNIQUE (group_id, vehicle_id)
);

CREATE TABLE "route_groups" (
	id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	observation TEXT, 
	is_active BOOLEAN NOT NULL, 
	creation_user_id INTEGER NOT NULL, 
	creation_date DATETIME NOT NULL, 
	route_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_route_groups_route_id UNIQUE (route_id), 
	CONSTRAINT fk_route_groups_route_id FOREIGN KEY(route_id) REFERENCES routes (id), 
	FOREIGN KEY(creation_user_id) REFERENCES users (id), 
	UNIQUE (name)
);