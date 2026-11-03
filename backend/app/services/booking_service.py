"""
Booking Service — transactional appointment booking with concurrency protection.

Key guarantees:
- SELECT ... FOR UPDATE prevents double-booking under concurrent load
- Slot state machine: available → held → booked
- Idempotency key prevents duplicate bookings from retries
- Reference code generated as APT-YYYYMMDD-NNNN
"""
import uuid
import hashlib
from datetime import datetime, timezone, timedelta
from typing import Optional

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.appointment import Appointment
from app.models.slot import AppointmentSlot, SlotHold
from app.models.patient import Patient
from app.models.audit_event import AuditEvent
from app.services.notification_service import trigger_booking_confirmation

settings = get_settings()
log = structlog.get_logger()


async def hold_slot(
    db: AsyncSession,
    slot_id: uuid.UUID,
    call_session_id: uuid.UUID,
) -> SlotHold:
    """
    Place a temporary hold on a slot for 5 minutes.
    Uses SELECT FOR UPDATE to prevent race conditions.

    Raises:
        ValueError: if slot is not available
    """
    # Lock the slot row
    stmt = (
        select(AppointmentSlot)
        .where(AppointmentSlot.id == slot_id)
        .with_for_update(nowait=True)
    )
    result = await db.execute(stmt)
    slot = result.scalar_one_or_none()

    if slot is None:
        raise ValueError(f"Slot {slot_id} not found.")
    if slot.status != "available":
        raise ValueError(
            f"Slot {slot_id} is not available (current status: {slot.status})."
        )

    # Update slot status to held
    slot.status = "held"
    slot.updated_at = datetime.now(timezone.utc)

    # Create hold record
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.slot_hold_seconds)
    hold = SlotHold(
        slot_id=slot_id,
        call_session_id=call_session_id,
        expires_at=expires_at,
    )
    db.add(hold)
    await db.commit()
    await db.refresh(hold)

    log.info(
        "booking.slot_held",
        slot_id=str(slot_id),
        call_session_id=str(call_session_id),
        expires_at=expires_at.isoformat(),
    )
    return hold


async def release_hold(
    db: AsyncSession,
    slot_id: uuid.UUID,
    call_session_id: Optional[uuid.UUID] = None,
) -> bool:
    """Release a slot hold and set status back to available."""
    stmt = select(SlotHold).where(SlotHold.slot_id == slot_id)
    result = await db.execute(stmt)
    hold = result.scalar_one_or_none()

    if hold is None:
        return False

    if call_session_id and hold.call_session_id != call_session_id:
        log.warning(
            "booking.release_hold.session_mismatch",
            slot_id=str(slot_id),
            expected=str(hold.call_session_id),
            got=str(call_session_id),
        )
        return False

    await db.delete(hold)

    # Reset slot to available
    await db.execute(
        update(AppointmentSlot)
        .where(AppointmentSlot.id == slot_id)
        .values(status="available", updated_at=datetime.now(timezone.utc))
    )
    await db.commit()
    log.info("booking.slot_released", slot_id=str(slot_id))
    return True


async def confirm_booking(
    db: AsyncSession,
    slot_id: uuid.UUID,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    location_id: uuid.UUID,
    specialty_id: Optional[uuid.UUID],
    call_session_id: uuid.UUID,
    stated_concern: Optional[str],
    idempotency_key: str,
) -> Appointment:
    """
    Atomically commit an appointment booking.

    Steps:
    1. Verify idempotency (return cached if duplicate)
    2. Lock slot row with FOR UPDATE
    3. Verify slot is still held by this session
    4. Create appointment record
    5. Mark slot as booked
    6. Delete hold record
    7. Trigger confirmation notification
    8. Write audit event

    Raises:
        ValueError: if slot is not held or held by different session
    """
    # ── Idempotency check ────────────────────────────────────
    existing = await db.execute(
        select(Appointment).where(Appointment.idempotency_key == idempotency_key)
    )
    if existing_appt := existing.scalar_one_or_none():
        log.info("booking.idempotent_return", appointment_id=str(existing_appt.id))
        return existing_appt

    # ── Lock slot ────────────────────────────────────────────
    slot_result = await db.execute(
        select(AppointmentSlot)
        .where(AppointmentSlot.id == slot_id)
        .with_for_update(nowait=True)
    )
    slot = slot_result.scalar_one_or_none()

    if slot is None:
        raise ValueError(f"Slot {slot_id} not found.")

    if slot.status != "held":
        raise ValueError(
            f"Slot {slot_id} cannot be booked (status: {slot.status}). "
            "It may have expired or been taken by another session."
        )

    # Verify hold belongs to this session
    hold_result = await db.execute(
        select(SlotHold).where(
            SlotHold.slot_id == slot_id,
            SlotHold.call_session_id == call_session_id,
        )
    )
    hold = hold_result.scalar_one_or_none()
    if hold is None:
        raise ValueError("Hold session mismatch — slot is held by a different session.")

    if hold.expires_at < datetime.now(timezone.utc):
        raise ValueError("Slot hold has expired. Please select a new slot.")

    # ── Generate reference code ───────────────────────────────
    today_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    # Sequential suffix from idempotency key hash (deterministic but short)
    suffix = int(hashlib.md5(idempotency_key.encode()).hexdigest()[:4], 16) % 9999
    reference_code = f"APT-{today_str}-{suffix:04d}"

    # ── Create appointment ────────────────────────────────────
    appointment = Appointment(
        slot_id=slot_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        location_id=location_id,
        specialty_id=specialty_id,
        call_session_id=call_session_id,
        stated_concern=stated_concern,
        idempotency_key=idempotency_key,
        reference_code=reference_code,
        status="confirmed",
        booking_source="ai_call",
    )
    db.add(appointment)

    # ── Mark slot booked ─────────────────────────────────────
    slot.status = "booked"
    slot.updated_at = datetime.now(timezone.utc)

    # ── Remove hold ───────────────────────────────────────────
    await db.delete(hold)

    # ── Audit ─────────────────────────────────────────────────
    audit = AuditEvent(
        actor_type="ai",
        actor_id=str(call_session_id),
        action="appointment.create",
        resource_type="appointment",
        new_value={
            "slot_id": str(slot_id),
            "patient_id": str(patient_id),
            "doctor_id": str(doctor_id),
            "reference_code": reference_code,
            "idempotency_key": idempotency_key,
        },
        call_session_id=call_session_id,
    )
    db.add(audit)

    await db.commit()
    await db.refresh(appointment)

    log.info(
        "booking.confirmed",
        appointment_id=str(appointment.id),
        reference_code=reference_code,
        slot_id=str(slot_id),
        patient_id=str(patient_id),
    )

    # ── Trigger confirmation notification (async, non-blocking) ──
    await trigger_booking_confirmation(appointment_id=appointment.id, db=db)

    return appointment


async def cancel_appointment(
    db: AsyncSession,
    appointment_id: uuid.UUID,
    cancelled_by: str,
    reason: Optional[str] = None,
) -> Appointment:
    """Cancel an existing appointment and free the slot."""
    result = await db.execute(
        select(Appointment).where(Appointment.id == appointment_id).with_for_update()
    )
    appointment = result.scalar_one_or_none()

    if appointment is None:
        raise ValueError(f"Appointment {appointment_id} not found.")
    if appointment.status == "cancelled":
        raise ValueError("Appointment is already cancelled.")

    appointment.status = "cancelled"
    appointment.cancelled_by = cancelled_by
    appointment.cancellation_reason = reason
    appointment.updated_at = datetime.now(timezone.utc)

    # Free the slot
    await db.execute(
        update(AppointmentSlot)
        .where(AppointmentSlot.id == appointment.slot_id)
        .values(status="available", updated_at=datetime.now(timezone.utc))
    )

    await db.commit()
    await db.refresh(appointment)

    log.info(
        "booking.cancelled",
        appointment_id=str(appointment_id),
        cancelled_by=cancelled_by,
    )
    return appointment


async def reschedule_appointment(
    db: AsyncSession,
    appointment_id: uuid.UUID,
    new_slot_id: uuid.UUID,
    rescheduled_by: str = "patient",
    reason: Optional[str] = "rescheduled_by_voice_agent",
) -> Appointment:
    """
    Atomically reschedules an existing appointment to a new slot:
    1. Locks the appointment and ensures status is 'confirmed'.
    2. Frees the old slot (status='available').
    3. Locks the new slot and sets status='booked'.
    4. Updates appointment.slot_id = new_slot_id and commits.
    """
    result = await db.execute(
        select(Appointment).where(Appointment.id == appointment_id).with_for_update()
    )
    appointment = result.scalar_one_or_none()
    if appointment is None:
        raise ValueError(f"Appointment {appointment_id} not found.")
    if appointment.status == "cancelled":
        raise ValueError("Cannot reschedule a cancelled appointment.")

    old_slot_id = appointment.slot_id

    # 1. Lock new slot
    new_slot_res = await db.execute(
        select(AppointmentSlot).where(AppointmentSlot.id == new_slot_id).with_for_update()
    )
    new_slot = new_slot_res.scalar_one_or_none()
    if new_slot is None:
        raise ValueError(f"New slot {new_slot_id} not found.")
    if new_slot.status not in ("available", "held"):
        raise ValueError(f"New slot is no longer available (status: {new_slot.status}).")

    # 2. Free old slot
    if old_slot_id != new_slot_id:
        await db.execute(
            update(AppointmentSlot)
            .where(AppointmentSlot.id == old_slot_id)
            .values(status="available", updated_at=datetime.now(timezone.utc))
        )

    # 3. Book new slot
    await db.execute(
        update(AppointmentSlot)
        .where(AppointmentSlot.id == new_slot_id)
        .values(status="booked", updated_at=datetime.now(timezone.utc))
    )

    # 4. Update appointment
    appointment.slot_id = new_slot_id
    appointment.status = "confirmed"
    appointment.updated_at = datetime.now(timezone.utc)
    if reason:
        appointment.notes = f"{appointment.notes or ''}\nRescheduled: {reason}".strip()

    await db.commit()
    await db.refresh(appointment)

    log.info(
        "booking.rescheduled",
        appointment_id=str(appointment_id),
        old_slot_id=str(old_slot_id),
        new_slot_id=str(new_slot_id),
        rescheduled_by=rescheduled_by,
    )
    return appointment
