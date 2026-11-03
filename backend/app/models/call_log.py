"""CallSession and CallEvent ORM models."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

CALL_OUTCOMES = ("booked", "transferred", "failed", "emergency", "abandoned", "no_action")


class CallSession(Base):
    __tablename__ = "call_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # For browser calls this is the session UUID itself; for PSTN it's the carrier's call ID
    telephony_call_id: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    caller_number_hash: Mapped[str | None] = mapped_column(String(64))
    caller_number_last4: Mapped[str | None] = mapped_column(String(4))
    direction: Mapped[str] = mapped_column(String(10), nullable=False, default="inbound")
    language: Mapped[str | None] = mapped_column(String(2))
    call_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    call_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str | None] = mapped_column(String(50))
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id")
    )
    error_details: Mapped[str | None] = mapped_column(Text)
    recording_url: Mapped[str | None] = mapped_column(String(500))
    patient_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        CheckConstraint(f"outcome IN {CALL_OUTCOMES}", name="chk_call_outcome"),
    )

    # Relationships
    events: Mapped[list["CallEvent"]] = relationship(back_populates="session")

    def __repr__(self) -> str:
        return f"<CallSession {self.id} [{self.outcome}]>"


class CallEvent(Base):
    __tablename__ = "call_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    call_session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sessions.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    event_data: Mapped[dict | None] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    session: Mapped["CallSession"] = relationship(back_populates="events")

    def __repr__(self) -> str:
        return f"<CallEvent {self.event_type} at {self.occurred_at}>"
