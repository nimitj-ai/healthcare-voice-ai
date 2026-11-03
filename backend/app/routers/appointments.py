"""
Appointments router — AI-callable booking endpoints.

These endpoints are called by the ElevenLabs AI agent tool calls:
- POST /appointments/hold     → hold_slot tool
- POST /appointments/confirm  → confirm_booking tool
- DELETE /appointments/hold   → release_hold tool
- GET /appointments/{id}      → get appointment details
"""
import uuid
from typing import Optional

import structlog
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.booking_service import (
    hold_slot,
    release_hold,
    confirm_booking,
    cancel_appointment,
)
from app.services.routing_service import route_concern

router = APIRouter()
log = structlog.get_logger()


# ─── Schemas ────────────────────────────────────────────────────────────────

class HoldSlotRequest(BaseModel):
    slot_id: str
    call_session_id: str


class ReleaseHoldRequest(BaseModel):
    slot_id: str
    call_session_id: str


class ConfirmBookingRequest(BaseModel):
    slot_id: str
    call_session_id: str
    patient_name: str
    patient_phone: str
    patient_email: Optional[str] = None
    patient_language: str = "en"
    doctor_id: str
    location_id: str
    specialty_id: Optional[str] = None
    stated_concern: Optional[str] = None
    idempotency_key: str


class RouteRequest(BaseModel):
    concern_text: str
    language: str = "en"


# ─── Endpoints ──────────────────────────────────────────────────────────────

@router.post("/appointments/route", summary="Route concern to specialty (AI tool)")
async def route_concern_endpoint(
    request: RouteRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Maps patient concern text to a specialty.
    Called by ElevenLabs `route_concern` tool.
    """
    result = await route_concern(
        db=db,
        concern_text=request.concern_text,
        language=request.language,
    )
    return result


@router.post("/appointments/hold", summary="Hold a slot (AI tool)")
async def hold_slot_endpoint(
    request: HoldSlotRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Places a 5-minute hold on a slot.
    Called by ElevenLabs `hold_slot` tool.
    """
    try:
        hold = await hold_slot(
            db=db,
            slot_id=uuid.UUID(request.slot_id),
            call_session_id=uuid.UUID(request.call_session_id),
        )
        return {
            "success": True,
            "hold_id": str(hold.id),
            "slot_id": request.slot_id,
            "expires_at": hold.expires_at.isoformat(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        log.error("appointments.hold.error", error=str(exc))
        raise HTTPException(status_code=500, detail="Failed to hold slot.")


@router.delete("/appointments/hold", summary="Release a slot hold (AI tool)")
async def release_hold_endpoint(
    request: ReleaseHoldRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Releases a slot hold without booking.
    Called when patient declines or session ends.
    """
    released = await release_hold(
        db=db,
        slot_id=uuid.UUID(request.slot_id),
        call_session_id=uuid.UUID(request.call_session_id),
    )
    return {"released": released, "slot_id": request.slot_id}


@router.post("/appointments/confirm", summary="Confirm booking (AI tool)")
async def confirm_booking_endpoint(
    request: ConfirmBookingRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Creates the final appointment record.
    Called by ElevenLabs `confirm_booking` tool after patient verbal confirmation.
    """
    from app.services.patient_service import get_or_create_patient

    # Get or create patient
    patient, created = await get_or_create_patient(
        db=db,
        full_name=request.patient_name,
        phone=request.patient_phone,
        email=request.patient_email,
        preferred_lang=request.patient_language,
    )

    try:
        appointment = await confirm_booking(
            db=db,
            slot_id=uuid.UUID(request.slot_id),
            patient_id=patient.id,
            doctor_id=uuid.UUID(request.doctor_id),
            location_id=uuid.UUID(request.location_id),
            specialty_id=uuid.UUID(request.specialty_id) if request.specialty_id else None,
            call_session_id=uuid.UUID(request.call_session_id),
            stated_concern=request.stated_concern,
            idempotency_key=request.idempotency_key,
        )
        return {
            "success": True,
            "appointment_id": str(appointment.id),
            "reference_code": appointment.reference_code,
            "status": appointment.status,
            "patient_created": created,
        }
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        log.error("appointments.confirm.error", error=str(exc))
        raise HTTPException(status_code=500, detail="Failed to confirm booking.")


@router.get("/appointments/{appointment_id}", summary="Get appointment details")
async def get_appointment(
    appointment_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Returns full appointment details for notifications/dashboard."""
    from sqlalchemy import select
    from app.models.appointment import Appointment
    from app.models.doctor import Doctor
    from app.models.slot import AppointmentSlot
    from app.models.location import Location
    from app.models.specialty import Specialty

    result = await db.execute(
        select(Appointment, Doctor, AppointmentSlot, Location, Specialty)
        .join(Doctor, Appointment.doctor_id == Doctor.id)
        .join(AppointmentSlot, Appointment.slot_id == AppointmentSlot.id)
        .join(Location, Appointment.location_id == Location.id)
        .outerjoin(Specialty, Appointment.specialty_id == Specialty.id)
        .where(Appointment.id == uuid.UUID(appointment_id))
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    appt, doctor, slot, location, specialty = row
    IST_OFFSET_SECS = 5.5 * 3600
    from datetime import timedelta
    ist_start = slot.slot_start + timedelta(seconds=IST_OFFSET_SECS)
    ist_end = slot.slot_end + timedelta(seconds=IST_OFFSET_SECS)

    return {
        "appointment_id": str(appt.id),
        "reference_code": appt.reference_code,
        "status": appt.status,
        "patient_id": str(appt.patient_id),
        "doctor_name": doctor.full_name,
        "doctor_name_hi": doctor.full_name_hi,
        "doctor_qualification": doctor.qualification,
        "specialty_name": specialty.name if specialty else None,
        "specialty_name_hi": specialty.name_hi if specialty else None,
        "room_number": doctor.room_number,
        "opd_block": doctor.opd_block,
        "location_name": location.name,
        "location_address": f"{location.address_line1}, {location.city}",
        "slot_start_ist": ist_start.strftime("%A, %d %B %Y at %I:%M %p IST"),
        "slot_end_ist": ist_end.strftime("%I:%M %p IST"),
        "slot_start_utc": slot.slot_start.isoformat(),
        "stated_concern": appt.stated_concern,
        "booked_at": appt.booked_at.isoformat(),
    }


@router.get("/appointments", summary="List appointments (staff dashboard)")
async def list_appointments(
    doctor_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import select
    from app.models.appointment import Appointment
    from app.models.doctor import Doctor
    from app.models.slot import AppointmentSlot

    stmt = (
        select(Appointment, Doctor, AppointmentSlot)
        .join(Doctor, Appointment.doctor_id == Doctor.id)
        .join(AppointmentSlot, Appointment.slot_id == AppointmentSlot.id)
        .order_by(AppointmentSlot.slot_start)
        .offset(offset).limit(limit)
    )
    if doctor_id:
        stmt = stmt.where(Appointment.doctor_id == uuid.UUID(doctor_id))
    if status:
        stmt = stmt.where(Appointment.status == status)

    result = await db.execute(stmt)
    rows = result.all()

    from datetime import timedelta
    IST_OFFSET = timedelta(hours=5, minutes=30)

    return [
        {
            "appointment_id": str(a.id),
            "reference_code": a.reference_code,
            "status": a.status,
            "doctor_name": d.full_name,
            "slot_start_ist": (s.slot_start + IST_OFFSET).strftime("%d %b %Y %I:%M %p"),
            "patient_id": str(a.patient_id),
            "stated_concern": a.stated_concern,
            "booking_source": a.booking_source,
        }
        for a, d, s in rows
    ]
