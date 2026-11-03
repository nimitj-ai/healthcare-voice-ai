-- Auto-generated PostgreSQL schema for Healthcare Voice AI
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";


CREATE TABLE audit_events (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	actor_type VARCHAR(50) NOT NULL, 
	actor_id VARCHAR(200), 
	action VARCHAR(100) NOT NULL, 
	resource_type VARCHAR(100), 
	resource_id UUID, 
	old_value JSONB, 
	new_value JSONB, 
	call_session_id UUID, 
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id)
);

CREATE TABLE idempotency_keys (
	key VARCHAR(200) NOT NULL, 
	operation VARCHAR(100) NOT NULL, 
	response_status INTEGER, 
	response_body JSONB, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (key)
);

CREATE TABLE locations (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	name VARCHAR(200) NOT NULL, 
	address_line1 VARCHAR(300) NOT NULL, 
	address_line2 VARCHAR(300), 
	city VARCHAR(100) NOT NULL, 
	state VARCHAR(100) NOT NULL, 
	pincode VARCHAR(6) NOT NULL, 
	phone VARCHAR(20), 
	maps_url VARCHAR(500), 
	is_active BOOLEAN NOT NULL DEFAULT true, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id)
);

CREATE TABLE patients (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	full_name VARCHAR(200) NOT NULL, 
	phone_hash VARCHAR(64) NOT NULL, 
	phone_last4 VARCHAR(4) NOT NULL, 
	email_hash VARCHAR(64), 
	email_masked VARCHAR(100), 
	dob DATE, 
	preferred_lang VARCHAR(2) NOT NULL, 
	is_active BOOLEAN NOT NULL DEFAULT true, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	UNIQUE (phone_hash)
);

CREATE TABLE specialties (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	name VARCHAR(100) NOT NULL, 
	name_hi VARCHAR(100), 
	description TEXT, 
	is_active BOOLEAN NOT NULL DEFAULT true, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	UNIQUE (name)
);

CREATE TABLE staff_users (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	email VARCHAR(200) NOT NULL, 
	full_name VARCHAR(200) NOT NULL, 
	role VARCHAR(50) NOT NULL, 
	password_hash VARCHAR(200) NOT NULL, 
	is_active BOOLEAN NOT NULL DEFAULT true, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT chk_staff_role CHECK (role IN ('admin', 'receptionist', 'doctor', 'manager')), 
	UNIQUE (email)
);

CREATE TABLE consents (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	patient_id UUID NOT NULL, 
	consent_type VARCHAR(50) NOT NULL, 
	granted BOOLEAN NOT NULL, 
	call_session_id UUID, 
	granted_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	expires_at TIMESTAMP WITH TIME ZONE, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	raw_response TEXT, 
	PRIMARY KEY (id), 
	CONSTRAINT chk_consent_type CHECK (consent_type IN ('ai_interaction', 'recording', 'whatsapp', 'sms', 'data_processing')), 
	FOREIGN KEY(patient_id) REFERENCES patients (id)
);

CREATE TABLE doctors (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	employee_id VARCHAR(50), 
	full_name VARCHAR(200) NOT NULL, 
	full_name_hi VARCHAR(200), 
	specialty_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	qualification VARCHAR(500), 
	room_number VARCHAR(50) NOT NULL, 
	opd_block VARCHAR(100), 
	languages VARCHAR[] NOT NULL, 
	phone_internal VARCHAR(20), 
	is_active BOOLEAN NOT NULL DEFAULT true, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	UNIQUE (employee_id), 
	FOREIGN KEY(specialty_id) REFERENCES specialties (id), 
	FOREIGN KEY(location_id) REFERENCES locations (id)
);

CREATE TABLE patient_pii (
	patient_id UUID NOT NULL, 
	phone_encrypted BYTEA NOT NULL, 
	email_encrypted BYTEA, 
	name_encrypted BYTEA, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (patient_id), 
	FOREIGN KEY(patient_id) REFERENCES patients (id) ON DELETE CASCADE
);

CREATE TABLE routing_rules (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	keyword VARCHAR(200) NOT NULL, 
	keyword_hi VARCHAR(200), 
	specialty_id UUID NOT NULL, 
	is_urgent BOOLEAN NOT NULL, 
	priority SMALLINT NOT NULL, 
	is_active BOOLEAN NOT NULL DEFAULT true, 
	approved_by VARCHAR(200), 
	approved_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(specialty_id) REFERENCES specialties (id)
);

CREATE TABLE leave_entries (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	doctor_id UUID NOT NULL, 
	leave_date DATE NOT NULL, 
	reason VARCHAR(200), 
	created_by UUID, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_doctor_leave_date UNIQUE (doctor_id, leave_date), 
	FOREIGN KEY(doctor_id) REFERENCES doctors (id) ON DELETE CASCADE
);

CREATE TABLE schedules (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	doctor_id UUID NOT NULL, 
	day_of_week SMALLINT NOT NULL, 
	start_time TIME WITHOUT TIME ZONE NOT NULL, 
	end_time TIME WITHOUT TIME ZONE NOT NULL, 
	slot_duration SMALLINT NOT NULL, 
	is_active BOOLEAN NOT NULL DEFAULT true, 
	valid_from DATE NOT NULL, 
	valid_until DATE, 
	PRIMARY KEY (id), 
	CONSTRAINT chk_day_of_week CHECK (day_of_week BETWEEN 0 AND 6), 
	CONSTRAINT chk_schedule_times CHECK (end_time > start_time), 
	FOREIGN KEY(doctor_id) REFERENCES doctors (id) ON DELETE CASCADE
);

CREATE TABLE appointment_slots (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	doctor_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	schedule_id UUID, 
	slot_start TIMESTAMP WITH TIME ZONE NOT NULL, 
	slot_end TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT chk_slot_status CHECK (status IN ('available', 'held', 'booked', 'cancelled', 'blocked')), 
	CONSTRAINT chk_slot_times CHECK (slot_end > slot_start), 
	CONSTRAINT uq_doctor_slot_start UNIQUE (doctor_id, slot_start), 
	FOREIGN KEY(doctor_id) REFERENCES doctors (id), 
	FOREIGN KEY(location_id) REFERENCES locations (id), 
	FOREIGN KEY(schedule_id) REFERENCES schedules (id)
);

CREATE TABLE appointments (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	slot_id UUID NOT NULL, 
	patient_id UUID NOT NULL, 
	doctor_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	specialty_id UUID, 
	status VARCHAR(20) NOT NULL, 
	booking_source VARCHAR(20) NOT NULL, 
	call_session_id UUID, 
	stated_concern VARCHAR(500), 
	notes TEXT, 
	cancellation_reason VARCHAR(200), 
	cancelled_by VARCHAR(50), 
	reference_code VARCHAR(50), 
	booked_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	idempotency_key VARCHAR(100), 
	PRIMARY KEY (id), 
	CONSTRAINT chk_appt_status CHECK (status IN ('confirmed', 'cancelled', 'rescheduled', 'completed', 'no_show')), 
	CONSTRAINT chk_booking_source CHECK (booking_source IN ('ai_call', 'staff_manual', 'patient_web', 'patient_app')), 
	UNIQUE (slot_id), 
	FOREIGN KEY(slot_id) REFERENCES appointment_slots (id), 
	FOREIGN KEY(patient_id) REFERENCES patients (id), 
	FOREIGN KEY(doctor_id) REFERENCES doctors (id), 
	FOREIGN KEY(location_id) REFERENCES locations (id), 
	FOREIGN KEY(specialty_id) REFERENCES specialties (id), 
	UNIQUE (reference_code), 
	UNIQUE (idempotency_key)
);

CREATE TABLE slot_holds (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	slot_id UUID NOT NULL, 
	call_session_id UUID NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	UNIQUE (slot_id), 
	FOREIGN KEY(slot_id) REFERENCES appointment_slots (id)
);

CREATE TABLE call_sessions (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	telephony_call_id VARCHAR(200) NOT NULL, 
	caller_number_hash VARCHAR(64), 
	caller_number_last4 VARCHAR(4), 
	direction VARCHAR(10) NOT NULL, 
	language VARCHAR(2), 
	call_started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	call_ended_at TIMESTAMP WITH TIME ZONE, 
	duration_seconds INTEGER, 
	outcome VARCHAR(50), 
	appointment_id UUID, 
	error_details TEXT, 
	recording_url VARCHAR(500), 
	patient_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT chk_call_outcome CHECK (outcome IN ('booked', 'transferred', 'failed', 'emergency', 'abandoned', 'no_action')), 
	UNIQUE (telephony_call_id), 
	FOREIGN KEY(appointment_id) REFERENCES appointments (id)
);

CREATE TABLE notification_attempts (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	appointment_id UUID, 
	notification_type VARCHAR(50) NOT NULL, 
	channel VARCHAR(20) NOT NULL, 
	recipient_hash VARCHAR(64), 
	status VARCHAR(20) NOT NULL, 
	provider_message_id VARCHAR(200), 
	sent_at TIMESTAMP WITH TIME ZONE, 
	delivered_at TIMESTAMP WITH TIME ZONE, 
	error_message TEXT, 
	attempt_count SMALLINT NOT NULL, 
	idempotency_key VARCHAR(100), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(appointment_id) REFERENCES appointments (id), 
	UNIQUE (idempotency_key)
);

CREATE TABLE call_events (
	id UUID NOT NULL DEFAULT gen_random_uuid(), 
	call_session_id UUID NOT NULL, 
	event_type VARCHAR(100) NOT NULL, 
	event_data JSONB, 
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(call_session_id) REFERENCES call_sessions (id) ON DELETE CASCADE
);

