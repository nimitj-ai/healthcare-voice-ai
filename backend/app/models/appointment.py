"""Appointment ORM model."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

APPOINTMENT_STATUS = ("confirmed", "cancelled", "rescheduled", "completed", "no_show")
BOOKING_SOURCE = ("ai_call", "staff_manual", "patient_web", "patient_app")


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointment_slots.id"), nullable=False, unique=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id"), nullable=False
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctors.id"), nullable=False
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False
    )
    specialty_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("specialties.id")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="confirmed")
    booking_source: Mapped[str] = mapped_column(String(20), nullable=False, default="ai_call")
    call_session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    stated_concern: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    cancellation_reason: Mapped[str | None] = mapped_column(String(200))
    cancelled_by: Mapped[str | None] = mapped_column(String(50))
    reference_code: Mapped[str | None] = mapped_column(String(50), unique=True)  # e.g. APT-20241014-0042
    booked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)

    __table_args__ = (
        CheckConstraint(f"status IN {APPOINTMENT_STATUS}", name="chk_appt_status"),
        CheckConstraint(f"booking_source IN {BOOKING_SOURCE}", name="chk_booking_source"),
    )

    # Relationships
    slot: Mapped["AppointmentSlot"] = relationship(back_populates="appointment")
    patient: Mapped["Patient"] = relationship(back_populates="appointments")
    doctor: Mapped["Doctor"] = relationship(back_populates="appointments")
    location: Mapped["Location"] = relationship()
    specialty: Mapped["Specialty | None"] = relationship()
    notifications: Mapped[list["NotificationAttempt"]] = relationship(back_populates="appointment")

    def __repr__(self) -> str:
        return f"<Appointment {self.reference_code} [{self.status}]>"
