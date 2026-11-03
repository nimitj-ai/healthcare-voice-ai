"""
Doctors router — CRUD for doctor directory + search.
"""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.doctor import Doctor
from app.models.specialty import Specialty
from app.models.location import Location

router = APIRouter()


class DoctorOut(BaseModel):
    id: str
    full_name: str
    full_name_hi: Optional[str]
    specialty_name: str
    specialty_name_hi: Optional[str]
    qualification: Optional[str]
    experience_years: int
    consultation_fee: int
    room_number: str
    opd_block: Optional[str]
    languages: list[str]
    location_name: str
    is_active: bool

    class Config:
        from_attributes = True


@router.get("/doctors", summary="List doctors with optional specialty filter")
async def list_doctors(
    specialty_id: Optional[str] = Query(None),
    active_only: bool = Query(True),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Doctor, Specialty, Location)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .join(Location, Doctor.location_id == Location.id)
    )
    if active_only:
        stmt = stmt.where(Doctor.is_active == True)  # noqa: E712
    if specialty_id:
        stmt = stmt.where(Doctor.specialty_id == uuid.UUID(specialty_id))
    stmt = stmt.order_by(Specialty.name, Doctor.full_name)

    result = await db.execute(stmt)
    rows = result.all()

    return [
        {
            "id": str(doctor.id),
            "full_name": doctor.full_name,
            "full_name_hi": doctor.full_name_hi,
            "specialty_id": str(doctor.specialty_id),
            "specialty_name": specialty.name,
            "specialty_name_hi": specialty.name_hi,
            "qualification": doctor.qualification,
            "experience_years": getattr(doctor, "experience_years", 5),
            "consultation_fee": getattr(doctor, "consultation_fee", 500),
            "room_number": doctor.room_number,
            "opd_block": doctor.opd_block,
            "languages": doctor.languages,
            "location_name": location.name,
            "location_id": str(doctor.location_id),
            "is_active": doctor.is_active,
        }
        for doctor, specialty, location in rows
    ]


@router.get("/doctors/{doctor_id}", summary="Get doctor by ID")
async def get_doctor(doctor_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Doctor, Specialty, Location)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .join(Location, Doctor.location_id == Location.id)
        .where(Doctor.id == uuid.UUID(doctor_id))
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Doctor not found.")
    doctor, specialty, location = row
    return {
        "id": str(doctor.id),
        "full_name": doctor.full_name,
        "full_name_hi": doctor.full_name_hi,
        "specialty_id": str(doctor.specialty_id),
        "specialty_name": specialty.name,
        "specialty_name_hi": specialty.name_hi,
        "qualification": doctor.qualification,
        "room_number": doctor.room_number,
        "opd_block": doctor.opd_block,
        "languages": doctor.languages,
        "phone_internal": doctor.phone_internal,
        "location_name": location.name,
        "location_id": str(doctor.location_id),
        "is_active": doctor.is_active,
    }
