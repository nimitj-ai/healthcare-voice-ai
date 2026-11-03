"""
Notification Service — triggers Gmail confirmation emails via n8n webhook.
Also supports direct SMTP as a fallback.
"""
import uuid
import hmac
import hashlib
import json
from datetime import datetime, timezone, timedelta
from typing import Optional

import httpx
import structlog
import aiosmtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

from app.config import get_settings

settings = get_settings()
log = structlog.get_logger()

IST_OFFSET = timedelta(hours=5, minutes=30)


def _make_webhook_signature(payload: bytes, secret: str) -> str:
    """HMAC-SHA256 signature for n8n webhook security."""
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


async def trigger_booking_confirmation(appointment_id: uuid.UUID, db=None) -> bool:
    """
    Fire a webhook to n8n to send the booking confirmation email.

    Sends enriched appointment details directly in the payload so n8n can
    render the email immediately without a secondary API callback.

    This is fire-and-forget — failures are logged but not raised.
    """
    if not settings.n8n_webhook_base_url:
        log.warning("notification.n8n_not_configured")
        return False

    url = settings.n8n_webhook_base_url.rstrip("/") + settings.n8n_booking_confirmed_webhook

    # Build payload — enriched with appointment details when db is available
    payload: dict = {
        "appointment_id": str(appointment_id),
        "triggered_at": datetime.now(timezone.utc).isoformat(),
        "event": "booking_confirmed",
    }

    if db is not None:
        try:
            from sqlalchemy import select
            from app.models.appointment import Appointment
            from app.models.doctor import Doctor
            from app.models.slot import AppointmentSlot
            from app.models.location import Location
            from app.models.specialty import Specialty
            from app.models.patient import Patient

            result = await db.execute(
                select(Appointment, Doctor, AppointmentSlot, Location, Specialty, Patient)
                .join(Doctor, Appointment.doctor_id == Doctor.id)
                .join(AppointmentSlot, Appointment.slot_id == AppointmentSlot.id)
                .join(Location, Appointment.location_id == Location.id)
                .join(Patient, Appointment.patient_id == Patient.id)
                .outerjoin(Specialty, Appointment.specialty_id == Specialty.id)
                .where(Appointment.id == appointment_id)
            )
            row = result.first()
            if row:
                appt, doctor, slot, location, specialty, patient = row
                ist_start = slot.slot_start + IST_OFFSET
                payload.update({
                    "patient_name": patient.full_name,
                    "patient_email": patient.email_masked or "",
                    "doctor_name": doctor.full_name,
                    "specialty": specialty.name if specialty else "General Medicine",
                    "room_number": doctor.room_number,
                    "opd_block": doctor.opd_block or "",
                    "slot_start_time": ist_start.strftime("%A, %d %B %Y at %I:%M %p IST"),
                    "clinic_name": settings.clinic_name,
                    "clinic_address": settings.clinic_address,
                    "clinic_phone": settings.clinic_phone,
                    "reference_code": appt.reference_code or str(appointment_id)[:8].upper(),
                })
        except Exception as exc:
            log.warning("notification.enrich_failed", error=str(exc))

    payload_bytes = json.dumps(payload).encode()

    headers = {
        "Content-Type": "application/json",
    }
    if settings.n8n_webhook_secret:
        sig = _make_webhook_signature(payload_bytes, settings.n8n_webhook_secret)
        headers["X-Webhook-Signature"] = sig

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, content=payload_bytes, headers=headers)
            if resp.is_success:
                log.info("notification.webhook_triggered", appointment_id=str(appointment_id))
                return True
            else:
                log.error(
                    "notification.webhook_failed",
                    appointment_id=str(appointment_id),
                    status=resp.status_code,
                    body=resp.text[:200],
                )
    except Exception as exc:
        log.error("notification.webhook_error", appointment_id=str(appointment_id), error=str(exc))

    # Fallback: send directly via SMTP
    return await _send_confirmation_via_smtp_fallback(appointment_id)


async def trigger_escalation_alert(
    call_session_id: uuid.UUID,
    reason: str,
    caller_phone_last4: Optional[str] = None,
) -> bool:
    """Alert clinic staff of an escalation via n8n → Gmail."""
    if not settings.n8n_webhook_base_url:
        return False

    url = settings.n8n_webhook_base_url.rstrip("/") + settings.n8n_escalation_webhook
    payload = {
        "call_session_id": str(call_session_id),
        "reason": reason,
        "caller_last4": caller_phone_last4,
        "triggered_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(url, json=payload)
            return resp.is_success
    except Exception as exc:
        log.error("notification.escalation_webhook_error", error=str(exc))
    return False


async def _send_confirmation_via_smtp_fallback(appointment_id: uuid.UUID) -> bool:
    """
    Direct SMTP fallback when n8n is not available.
    Sends a simple text email to the clinic admin for manual follow-up.
    """
    if not (settings.gmail_sender_email and settings.gmail_sender_password):
        return False

    try:
        msg = MIMEText(
            f"Appointment {appointment_id} was confirmed but n8n notification failed. "
            f"Please send manual confirmation. Time: {datetime.now(timezone.utc).isoformat()}",
            "plain",
        )
        msg["Subject"] = f"[ACTION NEEDED] Appointment {appointment_id} — Manual Confirmation"
        msg["From"] = settings.gmail_sender_email
        msg["To"] = settings.gmail_sender_email  # alert the clinic

        await aiosmtplib.send(
            msg,
            hostname=settings.gmail_smtp_host,
            port=settings.gmail_smtp_port,
            username=settings.gmail_sender_email,
            password=settings.gmail_sender_password,
            start_tls=True,
        )
        log.info("notification.smtp_fallback_sent", appointment_id=str(appointment_id))
        return True
    except Exception as exc:
        log.error("notification.smtp_fallback_failed", error=str(exc))
        return False
