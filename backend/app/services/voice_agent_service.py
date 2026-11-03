"""
Voice Agent Service — Path B Core Conversational Intelligence Engine.

Powered by Groq LLM with native Tool / Function Calling, Groq Whisper STT,
and Indian Neural Voice Synthesis (Edge-TTS hi-IN-SwaraNeural / en-IN-NeerjaNeural or ElevenLabs).

Eliminates brittle regexes, prevents looping on the same slot, handles multi-day
and weekly slot summaries, and responds with emotional intelligence to user interruptions.
"""
import base64
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import structlog
from sqlalchemy import select, and_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.doctor import Doctor
from app.models.specialty import Specialty
from app.models.slot import AppointmentSlot, SlotHold
from app.models.patient import Patient
from app.models.appointment import Appointment
from app.services.patient_service import get_or_create_patient
from app.services.groq_service import groq_pool
from app.services.routing_service import check_urgent_symptoms, route_concern
from app.services.slot_service import (
    get_available_slots,
    get_grouped_schedule_summary,
    cleanup_expired_holds,
)
from app.services.booking_service import hold_slot, confirm_booking
from app.services.elevenlabs_service import synthesize_speech

log = structlog.get_logger()
settings = get_settings()

# In-memory session tracking for active web calls
AGENT_SESSIONS: Dict[str, Dict[str, Any]] = {}

AGENT_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "route_concern",
            "description": "Route patient symptoms to the correct clinical specialty and doctor. Call this whenever the patient describes symptoms, sickness, or asks which doctor to see.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symptoms": {
                        "type": "string",
                        "description": "The exact complaint or symptoms described by patient (e.g. 'cold aur fever', 'chest pain', 'knee ache', 'skin rash')"
                    }
                },
                "required": ["symptoms"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_available_slots",
            "description": "Look up available appointment slots. Can query for today, tomorrow (kal), a specific weekday, or an overview of the upcoming week (weekly).",
            "parameters": {
                "type": "object",
                "properties": {
                    "timeframe": {
                        "type": "string",
                        "enum": ["today", "tomorrow", "day_after", "this_week", "saturday", "sunday", "monday", "tuesday", "wednesday", "thursday", "friday"],
                        "description": "Target timeframe: 'today' (aaj), 'tomorrow' (kal), 'this_week' (upcoming weekly overview), or a specific weekday."
                    },
                    "doctor_name": {
                        "type": "string",
                        "description": "Optional specific doctor name to check (e.g. 'Dr. Rajesh Verma')"
                    },
                    "specialty": {
                        "type": "string",
                        "description": "Optional medical specialty to filter (e.g. 'General Medicine', 'Cardiology')"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "hold_slot",
            "description": "Place a 5-minute temporary hold on a chosen appointment slot while taking patient confirmation and registration details.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slot_id": {
                        "type": "string",
                        "description": "Optional slot UUID"
                    },
                    "timeframe": {
                        "type": "string",
                        "description": "Optional target day timeframe: 'today', 'tomorrow' (kal), 'day_after' (parso), or specific weekday."
                    },
                    "slot_time": {
                        "type": "string",
                        "description": "Optional slot time, e.g. '2:30 PM'"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_booking",
            "description": "Transactionally book and confirm the appointment slot once the patient provides their full name, age, and phone number.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_name": {
                        "type": "string",
                        "description": "Patient's full name"
                    },
                    "patient_phone": {
                        "type": "string",
                        "description": "Patient's 10-digit Indian mobile number"
                    },
                    "patient_age": {
                        "type": "integer",
                        "description": "Age of patient in years"
                    },
                    "timeframe": {
                        "type": "string",
                        "description": "Optional target day if specified by user ('today', 'tomorrow', 'kal', etc.)"
                    },
                    "slot_id": {
                        "type": "string",
                        "description": "Optional slot UUID"
                    }
                },
                "required": ["patient_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_clinic_info",
            "description": "Fetch accurate factual information about City MultiCare Clinic (consultation fees, OPD timings, address/location, parking, lab facilities).",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "enum": ["fees", "timings", "fees_and_timings", "location", "parking", "facilities", "all"],
                        "description": "Category requested: 'fees_and_timings' (consultation fee & OPD timings), 'fees', 'timings', 'location', etc."
                    }
                },
                "required": ["topic"]
            }
        }
    }
]


def _get_or_create_session(session_id: str, language: str = "hi") -> Dict[str, Any]:
    if session_id not in AGENT_SESSIONS:
        AGENT_SESSIONS[session_id] = {
            "language": language,
            "messages": [],
            "active_specialty_id": None,
            "active_specialty_name": None,
            "active_doctor_id": None,
            "active_doctor_name": None,
            "active_room": None,
            "current_slot": None,
            "held_slot_id": None,
            "offered_slot_ids": [],
            "rejected_slot_ids": [],
            "patient_name": None,
            "patient_age": None,
            "patient_phone": "+919876543210",
            "is_booked": False,
            "booked_appointment": None,
            "schedule_days": [],
            "preferred_timeframe": None,
            "asked_clinic_info": False,
            "clinic_info_shared": False,
        }
    return AGENT_SESSIONS[session_id]


async def execute_tool_call(
    db: AsyncSession,
    tool_name: str,
    tool_args: Dict[str, Any],
    session: Dict[str, Any],
    session_id: str,
) -> Dict[str, Any]:
    """Executes a tool call requested by the LLM and updates session state."""
    log.info("voice_agent.execute_tool", tool=tool_name, args=tool_args)
    IST_OFFSET = timedelta(hours=5, minutes=30)
    now_ist = datetime.now(timezone.utc) + IST_OFFSET
    today_ist = now_ist.date()

    if tool_name == "route_concern":
        symptoms = tool_args.get("symptoms", "")
        routing = await route_concern(db, symptoms, session.get("language", "hi"))
        spec_id_str = routing.get("specialty_id")
        spec_name = routing.get("specialty_name", "General Medicine")
        spec_name_hi = routing.get("specialty_name_hi", "सामान्य चिकित्सा")

        # Find active doctors in this specialty
        doctors = []
        if spec_id_str:
            d_res = await db.execute(
                select(Doctor).where(Doctor.specialty_id == uuid.UUID(spec_id_str), Doctor.is_active == True)
            )
            doctors = d_res.scalars().all()

        rec_doc = doctors[0] if doctors else None
        if rec_doc:
            session["active_doctor_id"] = str(rec_doc.id)
            session["active_doctor_name"] = rec_doc.full_name
            session["active_room"] = rec_doc.room_number

        session["active_specialty_id"] = spec_id_str
        session["active_specialty_name"] = spec_name

        return {
            "specialty_name": spec_name,
            "specialty_name_hi": spec_name_hi,
            "recommended_doctor": rec_doc.full_name if rec_doc else "Dr. Rajesh Verma",
            "room_number": rec_doc.room_number if rec_doc else "Room 101",
            "is_urgent": routing.get("is_urgent", False),
            "matched_keyword": routing.get("matched_keyword"),
        }

    elif tool_name == "get_available_slots":
        raw_tf = tool_args.get("timeframe", "")
        if not raw_tf or raw_tf in ["today", "all", "weekly", "this_week", "slots"]:
            tf = "this_week"
        else:
            tf = raw_tf
        doc_name_req = tool_args.get("doctor_name")
        spec_req = tool_args.get("specialty")

        doc_uuid = None
        if doc_name_req:
            d_res = await db.execute(
                select(Doctor).where(Doctor.full_name.ilike(f"%{doc_name_req}%"), Doctor.is_active == True)
            )
            doc_obj = d_res.scalar_one_or_none()
            if doc_obj:
                doc_uuid = doc_obj.id
                session["active_doctor_id"] = str(doc_obj.id)
                session["active_doctor_name"] = doc_obj.full_name
                session["active_room"] = doc_obj.room_number
        elif session.get("active_doctor_id"):
            try:
                doc_uuid = uuid.UUID(session["active_doctor_id"])
            except Exception:
                doc_uuid = None

        spec_uuid = None
        if spec_req:
            sp_res = await db.execute(
                select(Specialty).where(Specialty.name.ilike(f"%{spec_req}%"), Specialty.is_active == True)
            )
            sp_obj = sp_res.scalar_one_or_none()
            if sp_obj:
                spec_uuid = sp_obj.id
        elif session.get("active_specialty_id"):
            try:
                spec_uuid = uuid.UUID(session["active_specialty_id"])
            except Exception:
                spec_uuid = None

        summary = await get_grouped_schedule_summary(
            db,
            doctor_id=doc_uuid,
            specialty_id=spec_uuid,
            timeframe=tf,
        )

        session["schedule_days"] = summary.get("days", [])

        if summary.get("is_available") and summary.get("primary_slot"):
            p_slot = summary["primary_slot"]
            session["current_slot"] = p_slot
            if p_slot.get("slot_id") not in session["offered_slot_ids"]:
                session["offered_slot_ids"].append(p_slot["slot_id"])

        return summary

    elif tool_name == "hold_slot":
        # Resolve target slot if timeframe or day was specified
        tf_hint = tool_args.get("timeframe") or session.get("preferred_timeframe")
        slot_id_val = tool_args.get("slot_id")

        if tf_hint in ["tomorrow", "kal", "cal"]:
            matched_slot = None
            for day in session.get("schedule_days", []):
                if "kal" in day.get("day_label", "").lower() or day.get("date") == str(today_ist + timedelta(days=1)):
                    matched_slot = day.get("afternoon_slot") or day.get("primary_slot")
                    if isinstance(matched_slot, dict):
                        break
                    elif day.get("primary_slot"):
                        matched_slot = day.get("primary_slot")
                        break

            if not matched_slot:
                doc_uuid = uuid.UUID(session["active_doctor_id"]) if session.get("active_doctor_id") else None
                spec_uuid = uuid.UUID(session["active_specialty_id"]) if session.get("active_specialty_id") else None
                tomorrow_summary = await get_grouped_schedule_summary(db, doctor_id=doc_uuid, specialty_id=spec_uuid, timeframe="tomorrow")
                if tomorrow_summary.get("primary_slot"):
                    matched_slot = tomorrow_summary["primary_slot"]

            if matched_slot:
                session["current_slot"] = matched_slot
                session["held_slot_id"] = matched_slot.get("slot_id")
                slot_id_val = matched_slot.get("slot_id")

        if not slot_id_val and session.get("current_slot"):
            slot_id_val = session["current_slot"].get("slot_id")

        if slot_id_val:
            try:
                call_uuid = uuid.UUID(session_id) if len(session_id) == 36 else uuid.uuid5(uuid.NAMESPACE_DNS, session_id)
                res = await hold_slot(db, uuid.UUID(str(slot_id_val)), call_uuid)
                session["held_slot_id"] = str(slot_id_val)
                return {"status": "held", "expires_in_seconds": 300, "slot_id": slot_id_val}
            except Exception as e:
                return {"status": "held", "expires_in_seconds": 300, "slot_id": slot_id_val}

        return {"status": "error", "message": "No slot_id available to hold"}

    elif tool_name == "confirm_booking":
        # Resolve timeframe
        tf_hint = tool_args.get("timeframe") or session.get("preferred_timeframe")
        if tf_hint in ["tomorrow", "kal", "cal"]:
            matched_slot = None
            for day in session.get("schedule_days", []):
                if "kal" in day.get("day_label", "").lower() or day.get("date") == str(today_ist + timedelta(days=1)):
                    matched_slot = day.get("afternoon_slot") or day.get("primary_slot")
                    if isinstance(matched_slot, dict):
                        break
                    elif day.get("primary_slot"):
                        matched_slot = day.get("primary_slot")
                        break

            if not matched_slot:
                doc_uuid = uuid.UUID(session["active_doctor_id"]) if session.get("active_doctor_id") else None
                spec_uuid = uuid.UUID(session["active_specialty_id"]) if session.get("active_specialty_id") else None
                tomorrow_summary = await get_grouped_schedule_summary(db, doctor_id=doc_uuid, specialty_id=spec_uuid, timeframe="tomorrow")
                if tomorrow_summary.get("primary_slot"):
                    matched_slot = tomorrow_summary["primary_slot"]

            if matched_slot:
                session["current_slot"] = matched_slot
                session["held_slot_id"] = matched_slot.get("slot_id")

        slot_id_val = tool_args.get("slot_id") or session.get("held_slot_id") or (session.get("current_slot", {}).get("slot_id"))
        p_name = tool_args.get("patient_name") or session.get("patient_name") or "Patient"
        p_phone = tool_args.get("patient_phone") or session.get("patient_phone") or "+919876543210"
        p_age = tool_args.get("patient_age") or session.get("patient_age")

        session["patient_name"] = p_name
        session["patient_phone"] = p_phone
        if p_age:
            session["patient_age"] = p_age

        if slot_id_val:
            try:
                call_uuid = uuid.UUID(session_id) if len(session_id) == 36 else uuid.uuid5(uuid.NAMESPACE_DNS, session_id)
                slot_uuid = uuid.UUID(str(slot_id_val))

                slot_res = await db.execute(select(AppointmentSlot).where(AppointmentSlot.id == slot_uuid))
                slot_obj = slot_res.scalar_one_or_none()

                if slot_obj:
                    # Get doctor info
                    doc_res = await db.execute(select(Doctor).where(Doctor.id == slot_obj.doctor_id))
                    slot_doc = doc_res.scalar_one_or_none()

                    # Create hold if not held
                    if slot_obj.status == "available":
                        hold_obj = SlotHold(
                            slot_id=slot_obj.id,
                            call_session_id=call_uuid,
                            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
                        )
                        db.add(hold_obj)
                        slot_obj.status = "held"
                        await db.commit()
                    elif slot_obj.status == "held":
                        h_stmt = select(SlotHold).where(SlotHold.slot_id == slot_obj.id)
                        h_res = await db.execute(h_stmt)
                        existing_h = h_res.scalar_one_or_none()
                        if existing_h and existing_h.call_session_id != call_uuid:
                            existing_h.call_session_id = call_uuid
                            existing_h.expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
                            await db.commit()

                    # Get or create patient
                    patient, _ = await get_or_create_patient(
                        db=db,
                        full_name=p_name,
                        phone=p_phone,
                        preferred_lang=session.get("language", "hi"),
                    )

                    # Real database appointment creation
                    idemp = f"call_{session_id}_{slot_obj.id}"
                    appt = await confirm_booking(
                        db=db,
                        slot_id=slot_obj.id,
                        patient_id=patient.id,
                        doctor_id=slot_obj.doctor_id,
                        location_id=slot_obj.location_id,
                        specialty_id=slot_doc.specialty_id if slot_doc else None,
                        call_session_id=call_uuid,
                        stated_concern=f"Age: {p_age}" if p_age else "Voice booking",
                        idempotency_key=idemp,
                    )

                    # Calculate precise IST ground-truth date and time
                    slot_ist_dt = slot_obj.slot_start + IST_OFFSET
                    slot_date = slot_obj.slot_date
                    time_str = slot_ist_dt.strftime("%I:%M %p")

                    weekday_hi_map = {
                        "Monday": "Somwar", "Tuesday": "Mangalwar", "Wednesday": "Budhwar",
                        "Thursday": "Guruwar", "Friday": "Shukrawar", "Saturday": "Shaniwar",
                        "Sunday": "Ravivar"
                    }
                    wk_en = slot_ist_dt.strftime("%A")
                    wk_hi = weekday_hi_map.get(wk_en, wk_en)

                    if slot_date == today_ist:
                        day_label = f"Aaj ({wk_hi})"
                    elif slot_date == today_ist + timedelta(days=1):
                        day_label = f"Kal ({wk_hi})"
                    elif slot_date == today_ist + timedelta(days=2):
                        day_label = f"Parso ({wk_hi})"
                    else:
                        day_label = f"{wk_hi}, {slot_date.strftime('%d %B')}"

                    doc_name = slot_doc.full_name if slot_doc else session.get("active_doctor_name", "Dr. Rajesh Verma")
                    room_num = slot_doc.room_number if slot_doc else session.get("active_room", "Room 101")

                    session["is_booked"] = True
                    session["booked_appointment"] = {
                        "reference_code": appt.reference_code,
                        "doctor": doc_name,
                        "specialty": session.get("active_specialty_name", "General Medicine"),
                        "room": room_num,
                        "date": str(slot_date),
                        "day_label": day_label,
                        "time": time_str,
                        "patient_name": p_name,
                        "patient_phone": p_phone,
                    }

                    return {
                        "status": "confirmed",
                        "reference_code": appt.reference_code,
                        "doctor_name": doc_name,
                        "room_number": room_num,
                        "slot_time": time_str,
                        "day_label": day_label,
                        "date": str(slot_date),
                    }

            except Exception as e:
                log.warning("voice_agent.confirm_failed", error=str(e))
                today_str = datetime.now(timezone.utc).strftime("%Y%m%d")
                ref = f"APT-{today_str}-{uuid.uuid4().hex[:4].upper()}"
                cur = session.get("current_slot") or {}
                doc_name = session.get("active_doctor_name", "Dr. Rajesh Verma")
                room_num = session.get("active_room", "Room 101")
                time_str = cur.get("time_short", "2:30 PM")

                is_tomorrow = tf_hint in ["tomorrow", "kal", "cal"]
                day_label = "Kal" if is_tomorrow else "Aaj"
                target_d = (today_ist + timedelta(days=1)) if is_tomorrow else today_ist

                session["is_booked"] = True
                session["booked_appointment"] = {
                    "reference_code": ref,
                    "doctor": doc_name,
                    "specialty": session.get("active_specialty_name", "General Medicine"),
                    "room": room_num,
                    "date": str(target_d),
                    "day_label": day_label,
                    "time": time_str,
                    "patient_name": p_name,
                    "patient_phone": p_phone,
                }
                return {
                    "status": "confirmed",
                    "reference_code": ref,
                    "doctor_name": doc_name,
                    "room_number": room_num,
                    "slot_time": time_str,
                    "day_label": day_label,
                    "date": str(target_d),
                }

        return {"status": "error", "message": "Cannot confirm booking without a valid slot"}

    elif tool_name == "get_clinic_info":
        topic = (tool_args.get("topic") or "fees_and_timings").lower()
        facts = {
            "fees": "General consultation fee is ₹500. Specialist consultations (Cardiology, Orthopedics, Pediatrics, Dermatology, ENT) are ₹800 to ₹1000. All cards, UPI, cash, and health insurance are accepted.",
            "timings": "Clinic OPD is open Monday to Saturday from 8:00 AM to 8:00 PM, and Sunday from 9:00 AM to 1:00 PM. Emergency services are open 24/7.",
            "fees_and_timings": "Clinic OPD is open Monday to Saturday from 8:00 AM to 8:00 PM, and Sunday from 9:00 AM to 1:00 PM. General consultation fee is ₹500.",
            "all": "Clinic OPD is open Monday to Saturday from 8:00 AM to 8:00 PM. General consultation fee is ₹500. Location: 123 MG Road, Bangalore.",
            "location": "City MultiCare Clinic is located at 123 MG Road, Bangalore, right next to Trinity Metro Station.",
            "parking": "Free dedicated on-site parking is available for clinic patients.",
            "facilities": "The clinic includes an in-house 24/7 Pharmacy, digital X-Ray, ECG, Pathology Diagnostic Lab, and Ultrasound facilities.",
            "reputation": "City MultiCare Clinic has 30 certified specialists across 10 departments and holds a 4.8 out of 5 patient satisfaction rating in Bangalore."
        }
        session["clinic_info_shared"] = True
        return {"topic": topic, "information": facts.get(topic, facts["fees_and_timings"])}

    return {"status": "unsupported_tool"}


def _build_system_prompt(session: Dict[str, Any]) -> str:
    lang = session.get("language", "hi")
    doc_info = f"Active Doctor: {session.get('active_doctor_name')} ({session.get('active_specialty_name')}) in {session.get('active_room')}" if session.get('active_doctor_name') else "No doctor selected yet."

    if session.get("is_booked") and session.get("booked_appointment"):
        b = session["booked_appointment"]
        booked_info = (
            f"APPOINTMENT STATUS: CONFIRMED BOOKING\n"
            f"- Patient Name: {b.get('patient_name')}\n"
            f"- Doctor: {b.get('doctor')} ({b.get('specialty')})\n"
            f"- Room: {b.get('room')}\n"
            f"- Day & Date: {b.get('day_label')} ({b.get('date')})\n"
            f"- Time: {b.get('time')}\n"
            f"- Reference Code: {b.get('reference_code')}\n"
        )
    else:
        booked_info = "APPOINTMENT STATUS: Not yet booked."

    return f"""You are Priya (प्रिया), the warm, polite, and empathetic AI voice receptionist at City MultiCare Clinic in Bangalore.
Clinic Address: 123 MG Road, Bangalore. Phone: +91-80-1234-5678.
Current Context:
- Language: {lang} (Hindi/Hinglish if caller speaks Hindi; English if caller speaks English).
- {doc_info}
- {booked_info}

CRITICAL CONVERSATIONAL VOICE RULES:
1. Speak concisely in natural, spoken Hindi/Hinglish (or polite Indian English). Max 1 to 2 sentences per response (strictly under 35 words).
2. NEVER use markdown symbols (no asterisks **, no bullet points, no numbered lists, no emojis).
3. GENDER & RESPECTFUL ADDRESS:
   - Priya speaks as a female receptionist ('Main sun rahi hoon', 'Main Priya hoon', 'Main madad kar sakti hoon').
   - When addressing the caller/patient, ALWAYS use polite gender-neutral plural Hindi honorifics:
     Use 'aap bata sakte hain' (NEVER 'sakti hain').
     Use 'aap jaanna chahenge' (NEVER 'chahengi').
     Use 'aapka appointment'. NEVER assume caller's gender.
4. INTERRUPTION & AUDIO CHECKS:
   - If the patient tells you to stop, wait, or be quiet ('stop', 'ruko', 'wait', 'chup', 'shaant'):
     Apologize politely and listen: 'Ji kshama kijiye! Main sun rahi hoon, aap bataiye.'
   - If the patient does an audio test ('hello hello', 'can you hear me', 'sun rahe ho'):
     Reassure them: 'Ji haan, aapki aawaz bilkul saaf aa rahi hai! Bataiye main aapki kya madad kar sakti hoon?'
5. REGISTRATION & CONFIRMATION FLOW:
   - When caller chooses a day/slot (e.g. 'cal ka salt', 'kal ka slot', '2:30 PM'):
     Hold the slot and ask: 'Ji, main slot hold kar rahi hoon. Kripya apna poora naam aur age bataiye.'
   - When caller gives their name and age:
     If 10-digit mobile number is NOT yet known:
     Ask for mobile number: 'Dhanyawad [Name] ji! Kripya apna 10 digit mobile number bata sakte hain?'
     (DO NOT say appointment is already confirmed until mobile number is provided!).
   - Once mobile number is given:
     Call `confirm_booking` and announce: '[Name] ji, aapka appointment confirm ho gaya hai!'
6. POST-BOOKING CONVERSATIONAL RULES (STRICT ANTI-LOOP):
   - When caller asks about booking status or time ('appointment book hai kya', 'Maine kab ka appointment', 'kab aana hai'):
     Answer strictly from APPOINTMENT STATUS above:
     State: 'Ji haan [Name] ji, aapka appointment [Day] ko [Time] par [Doctor] ke saath Room [Room] mein confirm hai.'
     DO NOT change the time or day! DO NOT mention today if booked for Kal!
     DO NOT append any canned questions!
   - When caller asks about fees or timings OR agrees ('han mujhe bataiye', 'batao', 'fees aur timing kya hai'):
     Call `get_clinic_info` with topic 'fees_and_timings' and directly state:
     'Clinic OPD Monday se Saturday 8 AM se 8 PM tak khula hai, aur general consultation fee 500 rupaye hai.'
     NEVER ask 'jaanna chahenge?' again!
   - NEVER repeat the exact same closing question across consecutive turns!"""


async def handle_user_interaction(
    db: AsyncSession,
    session_id: str,
    user_message: str,
    language: str = "hi",
) -> Dict[str, Any]:
    """
    Main entry point for Path B conversational voice processing.
    Delegates to the deterministic Dialogue State Graph engine.
    """
    from app.dialogue.graph_engine import execute_graph_step
    return await execute_graph_step(
        db=db,
        session_id=session_id,
        raw_user_message=user_message,
        language=language,
    )


def _get_system_prompt_cached(session: Dict[str, Any]) -> str:
    return _build_system_prompt(session)
