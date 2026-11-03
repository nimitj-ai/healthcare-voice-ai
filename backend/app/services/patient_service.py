"""
Patient Service — lookup and create patients with privacy-preserving hashing.
"""
import hashlib
import base64
import re
import uuid
from datetime import timedelta
from typing import Optional

import structlog
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.patient import Patient, PatientPII
from app.models.appointment import Appointment
from app.models.slot import AppointmentSlot
from app.models.doctor import Doctor
from app.models.specialty import Specialty

settings = get_settings()
log = structlog.get_logger()


def _hash(value: str) -> str:
    """SHA-256 hash of normalized string."""
    return hashlib.sha256(value.lower().strip().encode()).hexdigest()


def _mask_email(email: str) -> str:
    """Return r****@gmail.com style masked email."""
    parts = email.split("@")
    if len(parts) != 2:
        return "****@****.com"
    local = parts[0]
    return f"{local[0]}{'*' * min(4, len(local)-1)}@{parts[1]}"


def _encrypt_pii(plaintext: str, key_b64: str) -> bytes:
    """AES-256-GCM encrypt a string. Returns nonce+ciphertext."""
    key = base64.b64decode(key_b64.encode() + b"==")[:32]
    aesgcm = AESGCM(key)
    import os
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return nonce + ct


def _decrypt_pii(nonce_ct: bytes, key_b64: str) -> str:
    """AES-256-GCM decrypt."""
    key = base64.b64decode(key_b64.encode() + b"==")[:32]
    aesgcm = AESGCM(key)
    nonce, ct = nonce_ct[:12], nonce_ct[12:]
    return aesgcm.decrypt(nonce, ct, None).decode()


async def lookup_patient_by_phone(
    db: AsyncSession, phone: str
) -> Optional[Patient]:
    """Find an existing patient by phone number (hashed lookup supporting 10-digit and E.164 formats)."""
    raw_clean = phone.strip().replace(" ", "").replace("-", "")
    digits = re.sub(r"\D", "", raw_clean)
    candidates = [raw_clean]
    if len(digits) == 10:
        candidates.extend([f"+91{digits}", digits])
    elif len(digits) == 12 and digits.startswith("91"):
        candidates.extend([f"+{digits}", digits, digits[2:]])

    hashes = [_hash(c) for c in set(candidates)]
    result = await db.execute(
        select(Patient).where(Patient.phone_hash.in_(hashes), Patient.is_active == True)
    )
    patient = result.scalar_one_or_none()
    if patient:
        log.info("patient.found_by_phone", patient_id=str(patient.id))
    return patient


async def lookup_patient_by_email(
    db: AsyncSession, email: str
) -> Optional[Patient]:
    """Find an existing patient by email (hashed lookup)."""
    email_hash = _hash(email)
    result = await db.execute(
        select(Patient).where(Patient.email_hash == email_hash, Patient.is_active == True)
    )
    return result.scalar_one_or_none()


async def get_or_create_patient(
    db: AsyncSession,
    full_name: str,
    phone: str,
    email: Optional[str] = None,
    preferred_lang: str = "en",
) -> tuple[Patient, bool]:
    """
    Look up existing patient by phone or create a new one.

    Returns:
        (patient, created) — created is True if a new record was inserted.
    """
    # Try phone lookup
    patient = await lookup_patient_by_phone(db, phone)
    if patient:
        # Sync email if provided and not already stored
        if email and not patient.email_hash:
            patient.email_hash = _hash(email)
            patient.email_masked = _mask_email(email)
            if settings.pii_encryption_key:
                pii_result = await db.execute(
                    select(PatientPII).where(PatientPII.patient_id == patient.id)
                )
                pii = pii_result.scalar_one_or_none()
                if pii:
                    pii.email_encrypted = _encrypt_pii(email, settings.pii_encryption_key)
            await db.commit()
            await db.refresh(patient)
        return patient, False

    # Create new patient
    phone_normalized = phone.strip().replace(" ", "").replace("-", "")
    phone_hash = _hash(phone_normalized)
    phone_last4 = phone_normalized[-4:] if len(phone_normalized) >= 4 else phone_normalized

    patient = Patient(
        full_name=full_name,
        phone_hash=phone_hash,
        phone_last4=phone_last4,
        email_hash=_hash(email) if email else None,
        email_masked=_mask_email(email) if email else None,
        preferred_lang=preferred_lang,
    )
    db.add(patient)
    await db.flush()  # get patient.id before PII insert

    # Store encrypted PII if encryption key configured
    if settings.pii_encryption_key:
        pii = PatientPII(
            patient_id=patient.id,
            phone_encrypted=_encrypt_pii(phone_normalized, settings.pii_encryption_key),
            email_encrypted=_encrypt_pii(email, settings.pii_encryption_key) if email else None,
        )
        db.add(pii)

    await db.commit()
    await db.refresh(patient)

    log.info(
        "patient.created",
        patient_id=str(patient.id),
        phone_last4=phone_last4,
    )
    return patient, True


async def get_patient_email_for_notification(
    db: AsyncSession, patient_id: uuid.UUID
) -> Optional[str]:
    """Decrypt and return patient email for notification delivery."""
    if not settings.pii_encryption_key:
        return None

    pii_result = await db.execute(
        select(PatientPII).where(PatientPII.patient_id == patient_id)
    )
    pii = pii_result.scalar_one_or_none()
    if pii and pii.email_encrypted:
        try:
            return _decrypt_pii(pii.email_encrypted, settings.pii_encryption_key)
        except Exception as exc:
            log.error("patient.email_decrypt_failed", error=str(exc))
    return None


async def get_patient_confirmed_appointments(
    db: AsyncSession, phone: str
) -> list[dict]:
    """
    Securely fetch active, confirmed appointments for a verified phone number.
    Only returns sanitized fields necessary for patient verification.
    """
    patient = await lookup_patient_by_phone(db, phone)
    if not patient:
        return []

    stmt = (
        select(Appointment, AppointmentSlot, Doctor, Specialty)
        .join(AppointmentSlot, Appointment.slot_id == AppointmentSlot.id)
        .join(Doctor, Appointment.doctor_id == Doctor.id)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .where(
            Appointment.patient_id == patient.id,
            Appointment.status == "confirmed",
        )
        .order_by(AppointmentSlot.slot_start.desc())
    )
    res = await db.execute(stmt)
    rows = res.all()
    results = []
    IST_OFFSET = timedelta(hours=5, minutes=30)
    for appt, slot, doc, spec in rows:
        ist_start = slot.slot_start + IST_OFFSET
        time_disp = ist_start.strftime("%I:%M %p").lstrip("0")
        results.append({
            "appointment_id": str(appt.id),
            "reference_code": appt.reference_code or f"APT-{slot.slot_date.strftime('%Y%m%d')}",
            "patient_name": patient.full_name,
            "doctor_id": str(doc.id),
            "doctor_name": doc.full_name,
            "doctor_name_hi": doc.full_name_hi or doc.full_name,
            "specialty_name": spec.name,
            "specialty_name_hi": spec.name_hi or spec.name,
            "room_number": doc.room_number or "101",
            "slot_id": str(slot.id),
            "slot_date": ist_start.date(),
            "slot_start": ist_start,
            "slot_end": slot.slot_end + IST_OFFSET,
            "time_str": time_disp,
        })
    return results

