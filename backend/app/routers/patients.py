"""Patients router."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db

router = APIRouter()


@router.get("/patients/{patient_id}", summary="Get patient profile")
async def get_patient(patient_id: str, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select
    import uuid
    from app.models.patient import Patient
    result = await db.execute(select(Patient).where(Patient.id == uuid.UUID(patient_id)))
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Patient not found.")
    return {
        "id": str(p.id),
        "full_name": p.full_name,
        "phone_last4": p.phone_last4,
        "email_masked": p.email_masked,
        "preferred_lang": p.preferred_lang,
        "created_at": p.created_at.isoformat(),
    }
