"""Slots router — AI tool-callable slot availability endpoint."""
import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.slot_service import get_available_slots

router = APIRouter()


@router.get("/slots/available", summary="Get available appointment slots (AI tool endpoint)")
async def available_slots(
    specialty_id: Optional[str] = Query(None, description="Filter by specialty UUID"),
    specialty_name: Optional[str] = Query(None, description="Filter by specialty name (e.g. Cardiology)"),
    doctor_id: Optional[str] = Query(None, description="Filter by specific doctor UUID"),
    doctor_name: Optional[str] = Query(None, description="Filter by partial doctor name"),
    from_date: Optional[date] = Query(None, description="Start date (YYYY-MM-DD)"),
    to_date: Optional[date] = Query(None, description="End date (YYYY-MM-DD)"),
    target_date: Optional[date] = Query(None, description="Convenience alias: single target date (YYYY-MM-DD)"),
    limit: int = Query(default=5, le=20),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns available appointment slots.

    Called by:
    - ElevenLabs AI agent tool call: `check_doctor_availability`
    - Staff dashboard calendar view
    - Patient-facing booking UI

    Accepts both UUID and name-based lookups for specialty and doctor.
    """
    from app.models.specialty import Specialty
    from app.models.doctor import Doctor

    # Resolve specialty name → UUID
    resolved_specialty_id: Optional[uuid.UUID] = None
    if specialty_id:
        resolved_specialty_id = uuid.UUID(specialty_id)
    elif specialty_name:
        sp_result = await db.execute(
            select(Specialty).where(
                Specialty.name.ilike(f"%{specialty_name}%"),
                Specialty.is_active == True,  # noqa: E712
            )
        )
        sp = sp_result.scalars().first()
        if sp:
            resolved_specialty_id = sp.id

    # Resolve doctor name → UUID
    resolved_doctor_id: Optional[uuid.UUID] = None
    if doctor_id:
        resolved_doctor_id = uuid.UUID(doctor_id)
    elif doctor_name:
        dr_result = await db.execute(
            select(Doctor).where(
                Doctor.full_name.ilike(f"%{doctor_name}%"),
                Doctor.is_active == True,  # noqa: E712
            )
        )
        dr = dr_result.scalars().first()
        if dr:
            resolved_doctor_id = dr.id

    # target_date is a convenience alias — maps to from_date
    effective_from_date = from_date or target_date

    slots = await get_available_slots(
        db=db,
        specialty_id=resolved_specialty_id,
        doctor_id=resolved_doctor_id,
        from_date=effective_from_date,
        to_date=to_date or (target_date if target_date else None),
        limit=limit,
    )
    return {"slots": slots, "count": len(slots)}


@router.post("/slots/generate", summary="Generate slots from schedules (admin/cron)")
async def generate_slots(
    doctor_id: str,
    target_date: date,
    db: AsyncSession = Depends(get_db),
):
    """Admin endpoint to generate slots from a doctor's schedule for a specific date."""
    from app.services.slot_service import generate_slots_from_schedule
    slots = await generate_slots_from_schedule(
        db=db,
        doctor_id=uuid.UUID(doctor_id),
        target_date=target_date,
    )
    return {"generated": len(slots), "date": str(target_date), "doctor_id": doctor_id}
