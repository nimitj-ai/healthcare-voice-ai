"""
Slot Service — generates and fetches available appointment slots.

Slots are generated on-the-fly from doctor schedules or pre-seeded in DB.
Expired holds are cleaned up during queries.
"""
import uuid
from datetime import date, datetime, timedelta, timezone, time as time_type
from typing import Optional

import structlog
from sqlalchemy import and_, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.doctor import Doctor
from app.models.slot import AppointmentSlot, SlotHold
from app.models.schedule import Schedule, LeaveEntry
from app.models.specialty import Specialty

settings = get_settings()
log = structlog.get_logger()


async def cleanup_expired_holds(db: AsyncSession) -> int:
    """Delete expired slot holds and reset slot status to available."""
    now = datetime.now(timezone.utc)

    # Find expired holds
    expired_result = await db.execute(
        select(SlotHold).where(SlotHold.expires_at < now)
    )
    expired = expired_result.scalars().all()

    if not expired:
        return 0

    slot_ids = [h.slot_id for h in expired]

    # Delete holds
    await db.execute(
        delete(SlotHold).where(SlotHold.expires_at < now)
    )

    # Reset slot status
    await db.execute(
        update(AppointmentSlot)
        .where(
            AppointmentSlot.id.in_(slot_ids),
            AppointmentSlot.status == "held",
        )
        .values(status="available", updated_at=now)
    )
    await db.commit()

    log.info("slot.expired_holds_cleaned", count=len(expired))
    return len(expired)


async def get_available_slots(
    db: AsyncSession,
    specialty_id: Optional[uuid.UUID] = None,
    doctor_id: Optional[uuid.UUID] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    limit: int = 10,
) -> list[dict]:
    """
    Fetch available slots for a specialty or specific doctor using high-speed slot_date index.

    Also cleans up expired holds before querying.

    Returns a list of slot dicts with enriched doctor and location info.
    """
    await cleanup_expired_holds(db)

    IST_OFFSET = timedelta(hours=5, minutes=30)
    now_ist = datetime.now(timezone.utc) + IST_OFFSET
    today_ist = now_ist.date()
    now_utc = datetime.now(timezone.utc)

    # Build query with doctor + specialty join leveraging composite index on (slot_date, status)
    stmt = (
        select(AppointmentSlot, Doctor, Specialty)
        .join(Doctor, AppointmentSlot.doctor_id == Doctor.id)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .where(
            AppointmentSlot.status == "available",
            Doctor.is_active == True,  # noqa: E712
        )
    )

    if from_date and to_date and from_date == to_date:
        # High-speed exact date seek (e.g. 'kal ka slot' or specific calendar day)
        stmt = stmt.where(AppointmentSlot.slot_date == from_date)
        if from_date == today_ist:
            stmt = stmt.where(AppointmentSlot.slot_start >= now_utc)
    else:
        # Range or open-ended upcoming slots search
        search_from = from_date or today_ist
        search_to = to_date or (today_ist + timedelta(days=settings.booking_days_ahead))
        stmt = stmt.where(
            AppointmentSlot.slot_date >= search_from,
            AppointmentSlot.slot_date <= search_to,
        )
        if search_from <= today_ist:
            stmt = stmt.where(AppointmentSlot.slot_start >= now_utc)

    if doctor_id:
        stmt = stmt.where(AppointmentSlot.doctor_id == doctor_id)
    elif specialty_id:
        stmt = stmt.where(Doctor.specialty_id == specialty_id)

    stmt = stmt.order_by(AppointmentSlot.slot_date, AppointmentSlot.slot_start).limit(limit)

    result = await db.execute(stmt)
    rows = result.all()

    return [
        {
            "slot_id": str(slot.id),
            "doctor_id": str(doctor.id),
            "doctor_name": doctor.full_name,
            "doctor_name_hi": doctor.full_name_hi or doctor.full_name,
            "qualification": doctor.qualification,
            "specialty_id": str(specialty.id),
            "specialty_name": specialty.name,
            "specialty_name_hi": specialty.name_hi or specialty.name,
            "room_number": doctor.room_number,
            "opd_block": doctor.opd_block,
            "location_id": str(slot.location_id),
            "slot_date": slot.slot_date.isoformat(),
            "slot_start_utc": slot.slot_start.isoformat(),
            "slot_start_ist": (slot.slot_start + IST_OFFSET).strftime("%A, %d %B %Y at %I:%M %p IST"),
            "time_short": (slot.slot_start + IST_OFFSET).strftime("%I:%M %p"),
            "slot_end_utc": slot.slot_end.isoformat(),
            "duration_minutes": int((slot.slot_end - slot.slot_start).total_seconds() / 60),
        }
        for slot, doctor, specialty in rows
    ]


async def get_grouped_schedule_summary(
    db: AsyncSession,
    doctor_id: Optional[uuid.UUID] = None,
    specialty_id: Optional[uuid.UUID] = None,
    timeframe: str = "today",
    target_date: Optional[date] = None,
) -> dict:
    """
    Returns structured, human-like schedule options grouped by day and time-of-day.
    Solves the problem of single-slot dumping and allows natural multi-day / weekly summaries.
    """
    IST_OFFSET = timedelta(hours=5, minutes=30)
    now_ist = datetime.now(timezone.utc) + IST_OFFSET
    today_ist = now_ist.date()

    if target_date:
        from_d = target_date
        to_d = target_date
        is_weekly = False
    elif timeframe in ["this_week", "weekly", "upcoming", "week", "all", "sare"]:
        from_d = today_ist
        to_d = today_ist + timedelta(days=7)
        is_weekly = True
    elif timeframe in ["tomorrow", "kal", "cal"]:
        from_d = today_ist + timedelta(days=1)
        to_d = from_d
        is_weekly = False
    elif timeframe in ["day_after", "parso"]:
        from_d = today_ist + timedelta(days=2)
        to_d = from_d
        is_weekly = False
    else:
        from_d = today_ist
        to_d = today_ist
        is_weekly = False

    fetch_limit = 150 if is_weekly else 50
    raw_slots = await get_available_slots(
        db,
        specialty_id=specialty_id,
        doctor_id=doctor_id,
        from_date=from_d,
        to_date=to_d,
        limit=fetch_limit,
    )

    if not raw_slots:
        # If no slots found for tomorrow/requested day, search earliest upcoming
        if from_d > today_ist:
            earlier_slots = await get_available_slots(
                db,
                specialty_id=specialty_id,
                doctor_id=doctor_id,
                from_date=today_ist,
                to_date=today_ist + timedelta(days=7),
                limit=10,
            )
            if earlier_slots:
                return {
                    "is_available": False,
                    "requested_timeframe": timeframe,
                    "alternative_slots": earlier_slots[:3],
                    "message": "Requested date has no open slots, but earlier slots are available.",
                }
        return {
            "is_available": False,
            "requested_timeframe": timeframe,
            "slots": [],
            "days": [],
            "message": "No slots available for the requested period.",
        }

    # Group by date
    by_date: dict[str, list[dict]] = {}
    for s in raw_slots:
        d_key = s["slot_date"]
        by_date.setdefault(d_key, []).append(s)

    days_summary = []
    weekday_hi_map = {
        "Monday": "Somwar", "Tuesday": "Mangalwar", "Wednesday": "Budhwar",
        "Thursday": "Guruwar", "Friday": "Shukrawar", "Saturday": "Shaniwar",
        "Sunday": "Ravivar"
    }

    for d_str, day_slots in sorted(by_date.items())[:5]:
        d_obj = date.fromisoformat(d_str)
        wk_en = d_obj.strftime("%A")
        wk_hi = weekday_hi_map.get(wk_en, wk_en)
        if d_obj == today_ist:
            day_label = f"Aaj ({wk_hi})"
        elif d_obj == today_ist + timedelta(days=1):
            day_label = f"Kal ({wk_hi})"
        elif d_obj == today_ist + timedelta(days=2):
            day_label = f"Parso ({wk_hi})"
        else:
            day_label = f"{wk_hi} ({d_obj.day} {d_obj.strftime('%b')})"

        # Pick distinct morning and afternoon/evening slots
        morning = next((s for s in day_slots if "AM" in s["time_short"]), None)
        afternoon = next((s for s in day_slots if "PM" in s["time_short"]), None)
        other = [s["time_short"] for s in day_slots if s != morning and s != afternoon][:3]

        days_summary.append({
            "date": d_str,
            "day_label": day_label,
            "weekday": wk_en,
            "doctor_name": day_slots[0]["doctor_name"],
            "specialty": day_slots[0]["specialty_name"],
            "room_number": day_slots[0]["room_number"],
            "morning_slot": morning["time_short"] if morning else None,
            "morning_slot_id": morning["slot_id"] if morning else None,
            "afternoon_slot": afternoon["time_short"] if afternoon else None,
            "afternoon_slot_id": afternoon["slot_id"] if afternoon else None,
            "other_times": other,
            "total_open": len(day_slots),
            "primary_slot": (morning or afternoon or day_slots[0]),
        })

    primary = days_summary[0]["primary_slot"]
    return {
        "is_available": True,
        "is_weekly": is_weekly,
        "requested_timeframe": timeframe,
        "days": days_summary,
        "primary_slot": primary,
        "total_days_available": len(days_summary),
    }



async def generate_slots_from_schedule(
    db: AsyncSession,
    doctor_id: uuid.UUID,
    target_date: date,
) -> list[AppointmentSlot]:
    """
    Generate AppointmentSlot rows for a doctor on a specific date
    based on their Schedule, excluding leave days.

    This is called by a background job / admin endpoint.
    """
    # Check for leave
    leave_result = await db.execute(
        select(LeaveEntry).where(
            LeaveEntry.doctor_id == doctor_id,
            LeaveEntry.leave_date == target_date,
        )
    )
    if leave_result.scalar_one_or_none():
        log.info("slot_gen.skipped_leave", doctor_id=str(doctor_id), date=str(target_date))
        return []

    # Get schedules for this day
    day_of_week = target_date.weekday()  # 0=Mon
    sched_result = await db.execute(
        select(Schedule).where(
            Schedule.doctor_id == doctor_id,
            Schedule.day_of_week == day_of_week,
            Schedule.is_active == True,
            Schedule.valid_from <= target_date,
        )
    )
    schedules = sched_result.scalars().all()

    # Get doctor location
    doctor_result = await db.execute(select(Doctor).where(Doctor.id == doctor_id))
    doctor = doctor_result.scalar_one_or_none()
    if not doctor:
        return []

    created_slots = []
    for sched in schedules:
        # Check valid_until
        if sched.valid_until and target_date > sched.valid_until:
            continue

        current = datetime.combine(target_date, sched.start_time, tzinfo=timezone.utc)
        end = datetime.combine(target_date, sched.end_time, tzinfo=timezone.utc)
        duration = timedelta(minutes=sched.slot_duration)

        while current + duration <= end:
            # Check if slot already exists
            existing = await db.execute(
                select(AppointmentSlot).where(
                    AppointmentSlot.doctor_id == doctor_id,
                    AppointmentSlot.slot_start == current,
                )
            )
            if not existing.scalar_one_or_none():
                slot = AppointmentSlot(
                    doctor_id=doctor_id,
                    location_id=doctor.location_id,
                    schedule_id=sched.id,
                    slot_date=target_date,
                    slot_start=current,
                    slot_end=current + duration,
                    status="available",
                )
                db.add(slot)
                created_slots.append(slot)
            current += duration

    await db.commit()
    log.info(
        "slot_gen.complete",
        doctor_id=str(doctor_id),
        date=str(target_date),
        count=len(created_slots),
    )
    return created_slots


async def format_doctor_available_slots(
    db: AsyncSession,
    doctor_id: uuid.UUID,
    doctor_name_disp: str,
    target_date: date,
    day_label: str = "Aaj",
    language: str = "hi",
    show_all: bool = False,
) -> dict:
    """
    Queries real database slots for a doctor on target_date and formats a natural voice response.
    If no slots exist on target_date, looks up the earliest upcoming available date.
    """
    IST_OFFSET = timedelta(hours=5, minutes=30)
    now_ist = datetime.now(timezone.utc) + IST_OFFSET
    today_ist = now_ist.date()

    # Query slots for this doctor on target_date
    fetch_limit = 12 if show_all else 8
    slots = await get_available_slots(
        db,
        doctor_id=doctor_id,
        from_date=target_date,
        to_date=target_date,
        limit=fetch_limit,
    )

    if slots:
        seen_times = []
        for s in slots:
            t = s.get("time_short")
            if t and t not in seen_times:
                seen_times.append(t)

        sample_times = seen_times[:6] if show_all else seen_times[:3]
        if len(sample_times) == 1:
            times_str = sample_times[0]
        elif len(sample_times) == 2:
            times_str = f"{sample_times[0]} और {sample_times[1]}" if language == "hi" else f"{sample_times[0]} and {sample_times[1]}"
        else:
            times_str = f"{', '.join(sample_times[:-1])} और {sample_times[-1]}" if language == "hi" else f"{', '.join(sample_times[:-1])}, and {sample_times[-1]}"

        date_disp = target_date.strftime("%d %B") if target_date > today_ist + timedelta(days=2) else day_label
        room_raw = slots[0].get("room_number") or ""
        room_disp = f" (कमरा {room_raw.replace('Room ', '')})" if (language == "hi" and room_raw) else (f" in {room_raw}" if room_raw else "")

        if show_all:
            reply_txt = (
                f"जी हाँ! {date_disp} के लिए {doctor_name_disp}{room_disp} के सभी उपलब्ध स्लॉट हैं: {times_str}। आप कौन सा समय पसंद करेंगे?"
                if language == "hi"
                else f"Yes! {doctor_name_disp}{room_disp} has all available slots on {date_disp}: {times_str}. Which time would you prefer?"
            )
        else:
            reply_txt = (
                f"जी हाँ! {date_disp} के लिए {doctor_name_disp}{room_disp} के पास {times_str} पर स्लॉट उपलब्ध हैं। आप कौन सा समय पसंद करेंगे?"
                if language == "hi"
                else f"Yes! {doctor_name_disp}{room_disp} has slots available on {date_disp} at {times_str}. Which time would you prefer?"
            )

        return {
            "found": True,
            "target_date": target_date,
            "day_label": day_label,
            "slots": slots,
            "times": seen_times,
            "reply_text": reply_txt,
            "primary_slot": slots[0],
        }

    # If no slots on target_date, look for upcoming slots within next 7 days
    upcoming_from = target_date + timedelta(days=1) if target_date >= today_ist else today_ist
    upcoming = await get_available_slots(
        db,
        doctor_id=doctor_id,
        from_date=upcoming_from,
        to_date=upcoming_from + timedelta(days=7),
        limit=5,
    )

    if upcoming:
        first = upcoming[0]
        first_d = date.fromisoformat(first["slot_date"])
        first_t = first["time_short"]
        if first_d == today_ist:
            up_label = "आज" if language == "hi" else "today"
        elif first_d == today_ist + timedelta(days=1):
            up_label = "कल" if language == "hi" else "tomorrow"
        elif first_d == today_ist + timedelta(days=2):
            up_label = "परसों" if language == "hi" else "day after tomorrow"
        else:
            up_label = first_d.strftime("%d %B")

        reply_txt = (
            f"क्षमा करें, {day_label} को {doctor_name_disp} का कोई नया स्लॉट उपलब्ध नहीं है। उनका अगला उपलब्ध स्लॉट {up_label} को {first_t} पर है। क्या मैं यह समय आपके लिए बुक करूँ?"
            if language == "hi"
            else f"Apologies, {doctor_name_disp} has no open slots on {day_label}. Their next available slot is {up_label} at {first_t}. Would you like me to book this for you?"
        )
        return {
            "found": False,
            "target_date": first_d,
            "day_label": up_label,
            "slots": upcoming,
            "times": [first_t],
            "reply_text": reply_txt,
            "primary_slot": first,
        }

    # No upcoming slots found for doctor
    reply_txt = (
        f"क्षमा करें, इस समय {doctor_name_disp} के पास आगामी दिनों में कोई स्लॉट उपलब्ध नहीं है। क्या आप किसी अन्य डॉक्टर का स्लॉट देखना चाहेंगे?"
        if language == "hi"
        else f"Apologies, {doctor_name_disp} has no available slots in the upcoming days. Would you like to check with another specialist?"
    )
    return {
        "found": False,
        "target_date": target_date,
        "day_label": day_label,
        "slots": [],
        "times": [],
        "reply_text": reply_txt,
        "primary_slot": None,
    }

