"""Doctor ORM model."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, ARRAY, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[str | None] = mapped_column(String(50), unique=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    full_name_hi: Mapped[str | None] = mapped_column(String(200))
    specialty_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("specialties.id"), nullable=False
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False
    )
    qualification: Mapped[str | None] = mapped_column(String(500))
    experience_years: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    consultation_fee: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    room_number: Mapped[str] = mapped_column(String(50), nullable=False)
    opd_block: Mapped[str | None] = mapped_column(String(100))
    languages: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, default=list
    )
    phone_internal: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    specialty: Mapped["Specialty"] = relationship(back_populates="doctors")
    location: Mapped["Location"] = relationship(back_populates="doctors")
    schedules: Mapped[list["Schedule"]] = relationship(back_populates="doctor")
    leave_entries: Mapped[list["LeaveEntry"]] = relationship(back_populates="doctor")
    slots: Mapped[list["AppointmentSlot"]] = relationship(back_populates="doctor")
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="doctor")

    def __repr__(self) -> str:
        return f"<Doctor {self.full_name}>"
