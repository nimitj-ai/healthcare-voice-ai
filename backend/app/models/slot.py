"""AppointmentSlot and SlotHold ORM models."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

SLOT_STATUS = ("available", "held", "booked", "cancelled", "blocked")


class AppointmentSlot(Base):
    __tablename__ = "appointment_slots"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctors.id"), nullable=False
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False
    )
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schedules.id")
    )
    slot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    slot_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="available"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        CheckConstraint(f"status IN {SLOT_STATUS}", name="chk_slot_status"),
        CheckConstraint("slot_end > slot_start", name="chk_slot_times"),
        UniqueConstraint("doctor_id", "slot_start", name="uq_doctor_slot_start"),
        Index("idx_slots_doc_date_status", "doctor_id", "slot_date", "status"),
        Index("idx_slots_date_status", "slot_date", "status"),
    )

    # Relationships
    doctor: Mapped["Doctor"] = relationship(back_populates="slots")
    location: Mapped["Location"] = relationship()
    schedule: Mapped["Schedule"] = relationship(back_populates="slots")
    hold: Mapped["SlotHold | None"] = relationship(back_populates="slot", uselist=False)
    appointment: Mapped["Appointment | None"] = relationship(back_populates="slot", uselist=False)

    def __repr__(self) -> str:
        return f"<Slot {self.slot_start} [{self.status}]>"


class SlotHold(Base):
    __tablename__ = "slot_holds"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointment_slots.id"), nullable=False, unique=True
    )
    call_session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    slot: Mapped["AppointmentSlot"] = relationship(back_populates="hold")

    def __repr__(self) -> str:
        return f"<SlotHold slot={self.slot_id} expires={self.expires_at}>"
