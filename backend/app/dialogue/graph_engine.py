"""
Graph Engine — Deterministic State Machine for Voice Receptionist Dialogue.

Controls transitions across dialogue states, enforces slot fulfillment guards,
grounds temporal dates, isolates prompts, and prevents conversational loops.
"""
import asyncio
import base64
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.dialogue.state_schema import (
    DialogueSession,
    DialogueState,
    GraphStepResult,
    PatientSlots,
)
from app.dialogue.prompt_manager import get_sub_prompt_for_state
from app.nlu.speech_biasing import normalize_speech_phonetics
from app.nlu.temporal_grounder import (
    ground_temporal_phrase,
    get_current_ist_now,
    get_current_ist_date,
)
from app.nlu.entity_sanitizer import (
    extract_patient_entities,
    extract_patient_entities_dynamic,
    sanitize_phone_number,
    is_negation_or_refusal,
    is_alphabet_recital_or_noise,
    is_explicit_name_correction,
)
from app.nlu.intent_arbitrator import (
    classify_dialogue_intent,
    arbitrate_dialogue_intent_dynamic,
    DialogueIntent,
    DEPARTMENT_KEYWORDS,
    SLOT_DISPUTE_PATTERNS,
)
from app.guardrails.safety_triage import evaluate_safety_and_moderation
from app.intelligence.semantic_cache import semantic_cache
from app.services.routing_service import check_urgent_symptoms, route_concern
from app.services.slot_service import (
    get_available_slots,
    get_grouped_schedule_summary,
    format_doctor_available_slots,
)
from app.services.booking_service import hold_slot, confirm_booking, release_hold, reschedule_appointment
from app.services.patient_service import get_or_create_patient, get_patient_confirmed_appointments
from app.services.groq_service import groq_pool
from app.services.mistral_service import mistral_client
from app.services.elevenlabs_service import synthesize_speech

log = structlog.get_logger()

# Active in-memory dialogue sessions
DIALOGUE_SESSIONS: Dict[str, DialogueSession] = {}


def get_or_create_dialogue_session(session_id: str, language: str = "hi") -> DialogueSession:
    """Retrieves an existing session or initializes a new DialogueSession."""
    if session_id not in DIALOGUE_SESSIONS:
        DIALOGUE_SESSIONS[session_id] = DialogueSession(
            session_id=session_id,
            language=language,
            current_state=DialogueState.GREETING,
            slots=PatientSlots(),
        )
    sess = DIALOGUE_SESSIONS[session_id]
    sess.language = language
    return sess


def clear_dialogue_session(session_id: str) -> None:
    """Cleans up dialogue session from memory."""
    DIALOGUE_SESSIONS.pop(session_id, None)


async def _summarize_older_dialogue_async(session: DialogueSession) -> None:
    """
    Summarizes messages that have slid outside of the 10-message sliding window.
    Runs asynchronously as a background task to prevent adding latency to spoken voice output.
    """
    try:
        if len(session.messages) <= 10:
            return
        older_messages = session.messages[:-10]
        if not older_messages:
            return

        # Build transcript of older messages (up to 10 older turns)
        snippet_lines = [f"{m['role']}: {m['content']}" for m in older_messages[-10:]]
        prompt = [
            {
                "role": "system",
                "content": (
                    "You are a clinical receptionist memory assistant. Summarize the patient's key statements, "
                    "preferences, and complaints from this earlier conversation snippet into 1-2 concise sentences "
                    "(under 30 words total). Do not mention standard greetings."
                ),
            },
            {"role": "user", "content": "\n".join(snippet_lines)},
        ]
        summary_text = await mistral_client.chat_completion(
            messages=prompt,
            max_tokens=60,
            temperature=0.2,
            timeout=5.0,
        )
        if summary_text:
            cleaned = summary_text.replace("\n", " ").strip()
            session.summary = cleaned
            log.info("dialogue.summary_updated", session_id=session.session_id, summary=cleaned)
    except Exception as exc:
        log.warning("dialogue.summary_update_failed", session_id=session.session_id, error=str(exc))


def _schedule_summary_if_needed(session: DialogueSession) -> None:
    """Schedules non-blocking background summarization when messages exceed sliding window size."""
    if len(session.messages) > 10:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_summarize_older_dialogue_async(session))
        except RuntimeError:
            pass


async def execute_graph_step(
    db: AsyncSession,
    session_id: str,
    raw_user_message: str,
    language: str = "hi",
) -> Dict[str, Any]:
    """
    Core entrypoint for deterministic dialogue processing.
    """
    result = await _execute_graph_step_core(db, session_id, raw_user_message, language)
    session = DIALOGUE_SESSIONS.get(session_id)
    if session:
        _schedule_summary_if_needed(session)
    return result


from app.services.doctor_service import (
    get_active_specialties,
    get_doctors_by_specialty,
    get_top_active_specialties,
    format_specialties_list,
    search_doctor_by_name,
    find_mentioned_doctor,
    format_doctor_display,
    format_doctors_list,
    format_doctor_fee_info,
    format_clinic_fee_structure,
    get_doctor_fee_response,
)


async def _get_doctor_for_specialty(
    db: AsyncSession,
    specialty_name: str | None,
    language: str = "hi",
    exclude_doctor_names: Optional[List[str]] = None,
    exclude_specialties: Optional[List[str]] = None,
    gender_preference: Optional[str] = None,
) -> Tuple[str, str, str]:
    """
    Returns (doctor_name, specialty_name, room_number) from the database for a given specialty.
    Dynamically queries PostgreSQL without hardcoded doctor lists.
    """
    spec_query = specialty_name
    try:
        if spec_query:
            docs = await get_doctors_by_specialty(
                db, spec_query, exclude_doctor_names=exclude_doctor_names, gender_preference=gender_preference
            )
            if docs:
                doc, spec = docs[0]
                doc_disp = format_doctor_display(doc, language)
                return doc_disp, spec.name, doc.room_number or "Room 101"

        # Fallback to first non-excluded active specialty from DB
        top_specs = await get_top_active_specialties(db, limit=5, exclude_names=exclude_specialties)
        for cand in top_specs:
            docs = await get_doctors_by_specialty(
                db, cand.name, exclude_doctor_names=exclude_doctor_names, gender_preference=gender_preference
            )
            if docs:
                doc, spec = docs[0]
                doc_disp = format_doctor_display(doc, language)
                return doc_disp, spec.name, doc.room_number or "Room 101"
    except Exception as e:
        log.warning("dialogue.doctor_lookup_failed", specialty=specialty_name, error=str(e))

    doc_name = "डॉ. राजेश वर्मा" if language == "hi" else "Dr. Rajesh Verma"
    return doc_name, "General Medicine", "Room 101"


def _build_state_reanchor(session: DialogueSession, language: str) -> str:
    """
    Builds a polite, non-repetitive re-anchoring phrase that smoothly steers the caller
    back to their active booking progress after answering a digression/FAQ query.
    """
    state = session.current_state
    slots = session.slots
    is_hi = language == "hi"

    if state == DialogueState.GREETING:
        return (
            "क्या आप किसी डॉक्टर से परामर्श के लिए अपॉइंटमेंट बुक करना चाहेंगे?"
            if is_hi
            else "Would you like to book an appointment with one of our doctors?"
        )

    elif state == DialogueState.SYMPTOM_ROUTING:
        if slots.doctor_name:
            return (
                f"क्या मैं {slots.doctor_name} के लिए उपलब्ध स्लॉट चेक करूँ?"
                if is_hi
                else f"Would you like me to check available slots for {slots.doctor_name}?"
            )
        elif slots.specialty_name:
            return (
                f"क्या आप हमारे {slots.specialty_name} विभाग में स्लॉट देखना चाहेंगे?"
                if is_hi
                else f"Would you like to check available slots in our {slots.specialty_name} department?"
            )
        return (
            "कृपया बताइये आप किस डॉक्टर या लक्षण के लिए परामर्श लेना चाहते हैं?"
            if is_hi
            else "Please let me know which doctor or symptom you would like consultation for."
        )

    elif state == DialogueState.SLOT_DISCOVERY:
        if slots.time_slot:
            return (
                f"क्या आप {slots.time_slot} का स्लॉट बुक करना चाहेंगे, या कोई अन्य समय देखना पसंद करेंगे?"
                if is_hi
                else f"Would you like to book the {slots.time_slot} slot, or prefer another time?"
            )
        elif slots.doctor_name:
            return (
                f"{slots.doctor_name} के लिए आप कौन सा दिन या समय पसंद करेंगे?"
                if is_hi
                else f"Which day or time would you prefer for {slots.doctor_name}?"
            )
        return (
            "आप किस दिन या समय पर अपॉइंटमेंट लेना चाहेंगे?"
            if is_hi
            else "Which day or time would you prefer for your appointment?"
        )

    elif state in (DialogueState.SLOT_HOLD_RESERVED, DialogueState.PATIENT_REGISTRATION):
        if not slots.name:
            return (
                "आपका स्लॉट होल्ड पर है। क्या आप मरीज़ का पूरा नाम बता सकते हैं?"
                if is_hi
                else "I am holding your slot. Could you please share the patient's full name?"
            )
        elif not slots.age:
            return (
                f"कृपया {slots.name} जी की उम्र बताइये।"
                if is_hi
                else f"Could you please share {slots.name}'s age?"
            )
        elif not slots.phone:
            return (
                "कृपया अपना 10 अंकों का मोबाइल नंबर बताइये ताकि मैं बुकिंग कन्फर्म कर सकूँ।"
                if is_hi
                else "Could you please share your 10-digit mobile number so I can confirm the booking?"
            )
        return (
            "क्या मैं यह अपॉइंटमेंट कन्फर्म कर दूँ?"
            if is_hi
            else "Shall I confirm this appointment for you?"
        )

    elif state == DialogueState.BOOKING_CONFIRMED:
        return (
            "क्या मैं आपकी किसी और चीज़ में सहायता कर सकती हूँ?"
            if is_hi
            else "Is there anything else I can assist you with today?"
        )

    elif state == DialogueState.APPOINTMENT_LOOKUP:
        return (
            "कृपया अपॉइंटमेंट देखने के लिए अपना 10 अंकों का पंजीकृत मोबाइल नंबर साझा करें।"
            if is_hi
            else "Please share your 10-digit registered mobile number to look up your appointment."
        )

    elif state == DialogueState.RESCHEDULE_FLOW:
        return (
            "आप किस नए समय या दिन पर अपॉइंटमेंट रिशेड्यूल करना चाहेंगे?"
            if is_hi
            else "Which new day or time would you prefer for rescheduling your appointment?"
        )

    return (
        "बताइये हम आगे कैसे बढ़ना चाहेंगे?"
        if is_hi
        else "How would you like to proceed?"
    )


def is_interrogative_question(text: str) -> bool:
    """
    Detects whether an utterance is an informational or interrogative inquiry
    rather than a direct slot fill (e.g. name, time, phone) or confirmation.
    """
    if not text:
        return False
    t = text.lower().strip()
    if "?" in t:
        return True

    question_starters = (
        "what", "which", "when", "where", "who", "whom", "whose", "why", "how",
        "can ", "could ", "is there", "are there", "do you", "does ", "will ",
        "should ", "tell me", "explain ", "please tell",
        "kya ", "kaise ", "kab ", "kahan ", "kidhar ", "kitna ", "kitne ", "kitni ",
        "kyun ", "kaun ", "batao", "bataiye", "bata sakte", "jaanna chahta", "jaanna chahti"
    )
    if any(t.startswith(prefix) for prefix in question_starters):
        return True

    question_keywords = [
        "fee", "fees", "charge", "charges", "cost", "price", "timing", "timings",
        "address", "location", "where is", "metro", "parking", "report", "reports",
        "blood test", "x-ray", "ultrasound", "qualification", "experience", "degree",
        "kitne paise", "kitna kharcha", "pata kahan", "samay kya", "kab aana",
        "documents", "prescription", "parchi", "old report", "purani report", "dr bhatia ki",
        "doctor ki"
    ]
    if any(kw in t for kw in question_keywords):
        return True

    return False


def _parse_time_to_minutes(t_str: str) -> Optional[tuple[int, bool]]:
    """
    Parses a time string into (minutes_from_midnight, has_explicit_meridiem).
    Handles '02:00 PM', '2:00 pm', '2 pm', '2:00', '14:00', '2:00 p.m.', '2 baje', etc.
    """
    if not t_str:
        return None
    s = str(t_str).strip().lower().replace(".", "")
    is_pm = any(w in s for w in ["pm", "dophar", "shaam", "raat", "afternoon", "evening"])
    is_am = any(w in s for w in ["am", "subah", "morning"])
    has_meridiem = is_pm or is_am

    m = re.search(r"(\d{1,2})(?::(\d{2}))?", s)
    if not m:
        return None
    h = int(m.group(1))
    mins = int(m.group(2) or 0)

    if is_pm and h < 12:
        h += 12
    elif is_am and h == 12:
        h = 0
    elif not has_meridiem:
        # Standard OPD hours: 1 to 7 without explicit am/pm is daytime/afternoon (13:00 to 19:00)
        if 1 <= h <= 7:
            h += 12

    return (h * 60 + mins, has_meridiem)


def find_best_matching_slot(slots_list: list[dict], requested_time_str: Optional[str]) -> Optional[dict]:
    """
    Semantically finds the slot in slots_list that matches requested_time_str.
    Returns None if requested_time_str is specified but no slot matches within 15 minutes.
    """
    if not slots_list or not requested_time_str:
        return None

    req = _parse_time_to_minutes(requested_time_str)
    if not req:
        clean_req = requested_time_str.lower().replace(" ", "").replace(".", "").lstrip("0")
        for s in slots_list:
            s_t = s.get("time_short", "").lower().replace(" ", "").replace(".", "").lstrip("0")
            if clean_req and (clean_req in s_t or s_t in clean_req):
                return s
        return None

    req_mins, req_has_meridiem = req
    best_slot = None
    min_diff = float("inf")

    for s in slots_list:
        s_mins_tuple = _parse_time_to_minutes(s.get("time_short", ""))
        if not s_mins_tuple:
            continue
        s_mins, _ = s_mins_tuple
        diff = abs(s_mins - req_mins)
        if not req_has_meridiem:
            alt_diff = abs((s_mins % 720) - (req_mins % 720))
            diff = min(diff, alt_diff)

        if diff < min_diff:
            min_diff = diff
            best_slot = s

    if min_diff <= 2:
        return best_slot
    return None


def _get_call_session_uuid(session_id: str) -> uuid.UUID:
    """Consistently returns a deterministic UUID for the call session."""
    if session_id and len(session_id) == 36 and session_id.count("-") == 4:
        try:
            return uuid.UUID(session_id)
        except ValueError:
            pass
    return uuid.uuid5(uuid.NAMESPACE_DNS, str(session_id or "clinic_default_session"))


async def _execute_graph_step_core(
    db: AsyncSession,
    session_id: str,
    raw_user_message: str,
    language: str = "hi",
) -> Dict[str, Any]:
    session = get_or_create_dialogue_session(session_id, language)
    session.turn_count += 1

    # 1. Phonetic normalization on transcript
    user_text = normalize_speech_phonetics(raw_user_message)
    user_lower = user_text.lower().strip()

    # 2. Safety & Content Moderation Guardrail (OWASP LLM01)
    safety_result = evaluate_safety_and_moderation(user_text, language=language)
    if not safety_result.is_safe:
        reply_txt = safety_result.response_text or (
            "क्षमा कीजिये, मैं केवल सिटी मल्टीकेयर क्लिनिक के अपॉइंटमेंट्स में सहायता कर सकती हूँ।"
            if language == "hi"
            else "I can only assist with City MultiCare Clinic appointment scheduling."
        )
        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(
            reply_txt, language, session.current_state, action="safety_redirect",
            action_data={"violation": safety_result.violation_type}
        )

    # 3. Dynamic Semantic Intent Arbitration
    intent = await arbitrate_dialogue_intent_dynamic(
        text=user_text,
        current_state=session.current_state.value,
        active_doctor=session.slots.doctor_name or "",
        is_booked=session.is_booked,
    )

    # 3B. Dynamic Semantic Guardrail Deflection (Adversarial / Off-Topic / Multilingual injections)
    if intent == DialogueIntent.PROMPT_INJECTION or (
        intent == DialogueIntent.OFF_TOPIC and session.current_state != DialogueState.PATIENT_REGISTRATION
    ):
        if intent == DialogueIntent.PROMPT_INJECTION:
            reply_txt = (
                "क्षमा कीजिये, मैं केवल सिटी मल्टीकेयर क्लिनिक के अपॉइंटमेंट्स और क्लिनिक की जानकारी में सहायता कर सकती हूँ। क्या आप कोई अपॉइंटमेंट बुक करना चाहते हैं?"
                if language == "hi"
                else "I am an AI receptionist for City MultiCare Clinic. I can only assist with clinic appointments and healthcare inquiries. How may I help you today?"
            )
            action_name = "safety_redirect"
            viol = "prompt_injection"
        else:
            reply_txt = (
                "मैं केवल सिटी मल्टीकेयर क्लिनिक के डॉक्टरों और अपॉइंटमेंट्स से संबंधित सहायता कर सकती हूँ। आज मैं आपकी सेहत या अपॉइंटमेंट में कैसे मदद करूँ?"
                if language == "hi"
                else "I am an AI receptionist for City MultiCare Clinic and can only assist with clinic appointments and healthcare inquiries. How may I assist you with your health today?"
            )
            action_name = "safety_redirect"
            viol = "out_of_domain"

        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(
            reply_txt, language, session.current_state, action=action_name,
            action_data={"violation": viol}
        )

    # 4. Urgent / emergency symptom check
    is_urgent, urgent_msg = check_urgent_symptoms(user_text, language)
    if is_urgent:
        reply_txt = urgent_msg or (
            "यह एक आपातकालीन स्थिति लग रही है। कृपया तुरंत 112 डायल करें या नजदीकी अस्पताल के इमरजेंसी वार्ड में जाएं।"
            if language == "hi"
            else "This appears to be a medical emergency. Please dial 112 immediately or visit the nearest emergency room."
        )
        return await _format_step_response(reply_txt, language, session.current_state, action="emergency", is_urgent=True)

    # 5. Audio & Mic test checks (e.g. 'hello hello', 'can you hear me', 'sun rahe ho')
    is_mic_test = any(
        p in user_lower for p in [
            "can you hear me", "sun rahe ho", "sun rahi ho", "awaz aa rahi", "awaaz aa rahi",
            "hello hello", "mic test", "sound check", "are you there"
        ]
    ) or (user_lower in ["hello", "hi", "hey", "namaste"] and session.turn_count > 1)

    has_booking_terms = any(
        w in user_lower for w in ["slot", "doctor", "dr", "fever", "bukhar", "pain", "book", "appointment", "naam", "age"]
    )
    if is_mic_test and not has_booking_terms:
        reply_txt = (
            "जी हाँ, आपकी आवाज़ बिल्कुल साफ़ आ रही है! बताइये मैं आपकी क्या मदद कर सकती हूँ?"
            if language == "hi"
            else "Yes, I can hear you loud and clear! How can I help you today?"
        )
        # Preserve existing state without advancing
        return await _format_step_response(reply_txt, language, session.current_state)

    # 6. Barge-In / Interruption commands ('ruko', 'wait', 'stop', 'shaant', 'chup')
    interruption_words = ["chup", "ruko", "wait", "stop", "shaant", "ek minute", "suno"]
    if any(p in user_lower.split() for p in interruption_words) and len(user_lower.split()) <= 4:
        reply_txt = (
            "जी क्षमा कीजिये! मैं सुन रही हूँ, आप बताइये।"
            if language == "hi"
            else "Apologies! I am listening to you, please go ahead."
        )
        return await _format_step_response(reply_txt, language, session.current_state)

    # 6B. Out-of-Scope Service Delivery Modalities (Home visits & Online/Video consultations)
    if intent == DialogueIntent.OUT_OF_SCOPE_MODALITY or any(
        p in user_lower for p in ["home visit", "come to my home", "ghar aana", "ghar aake", "ghar pe", "ghar a sakta", "ghar aa sakta", "online mode", "video call", "teleconsultation", "telemedicine", "halat mein nahi", "aane ki halat"]
    ):
        is_home_visit = any(w in user_lower for w in ["home", "ghar", "halat", "bedridden", "aane ki"])
        is_unable_to_travel = any(w in user_lower for w in ["halat mein nahi", "halat mein nhi", "bedridden", "cannot come", "unable to come", "aane ki halat", "aane ki sthiti"])
        mentioned_doc = await find_mentioned_doctor(db, user_text)
        if not mentioned_doc and session.slots.doctor_name:
            doc_lookup = await search_doctor_by_name(db, session.slots.doctor_name)
            if doc_lookup:
                mentioned_doc = doc_lookup

        if mentioned_doc:
            doc, spec = mentioned_doc
            doc_disp = format_doctor_display(doc, language)
            session.slots.doctor_name = doc_disp
            session.slots.room_number = doc.room_number
            session.slots.specialty_name = spec.name if hasattr(spec, "name") else (doc.specialty.name if hasattr(doc, "specialty") and doc.specialty else session.slots.specialty_name)
            room_clean = (doc.room_number or "101").replace("Room", "").strip()
            if is_home_visit:
                if session.is_booked:
                    day_disp = session.slots.day_label or ("आज" if language == "hi" else "Today")
                    time_disp = session.slots.time_slot or ""
                    reply_txt = (
                        f"{doc_disp} केवल सिटी मल्टीकेयर क्लिनिक में इन-पर्सन परामर्श के लिए कमरा {room_clean} में उपलब्ध हैं, हम घर पर विज़िट की सुविधा नहीं देते हैं। आपका अपॉइंटमेंट {day_disp} को {time_disp} पर कमरा {room_clean} में पहले से कन्फर्म है।"
                        if language == "hi"
                        else f"{doc_disp} is available for in-person outpatient consultations at City MultiCare Clinic in Room {room_clean} only; we do not provide home visits. Your in-person appointment is already confirmed for {day_disp} at {time_disp}."
                    )
                    session.current_state = DialogueState.CLINIC_FAQ
                else:
                    reply_txt = (
                        f"{doc_disp} केवल सिटी मल्टीकेयर क्लिनिक में इन-पर्सन ओपीडी परामर्श के लिए कमरा {room_clean} में उपलब्ध हैं। हम घर पर विज़िट की सुविधा नहीं देते हैं। क्या आप उनके साथ क्लिनिक में अपॉइंटमेंट बुक करना चाहेंगे?"
                        if language == "hi"
                        else f"{doc_disp} is available for in-person outpatient consultations at City MultiCare Clinic in Room {room_clean}. However, we do not provide home visits. Would you like to schedule an in-clinic appointment with {doc_disp}?"
                    )
                    session.current_state = DialogueState.SLOT_DISCOVERY
            else:
                if session.is_booked:
                    day_disp = session.slots.day_label or ("आज" if language == "hi" else "Today")
                    time_disp = session.slots.time_slot or ""
                    reply_txt = (
                        f"{doc_disp} केवल क्लिनिक में इन-पर्सन परामर्श प्रदान करते हैं, ऑनलाइन या वीडियो कंसल्टेशन उपलब्ध नहीं है। आपका इन-पर्सन अपॉइंटमेंट {day_disp} को {time_disp} पर पहले से कन्फर्म है।"
                        if language == "hi"
                        else f"{doc_disp} conducts in-person consultations at our clinic only, and we do not offer online or video consultations. Your in-person appointment is already confirmed for {day_disp} at {time_disp}."
                    )
                    session.current_state = DialogueState.CLINIC_FAQ
                else:
                    reply_txt = (
                        f"{doc_disp} केवल क्लिनिक में इन-पर्सन परामर्श प्रदान करते हैं, ऑनलाइन या वीडियो कंसल्टेशन उपलब्ध नहीं है। क्या आप उनके साथ क्लिनिक में अपॉइंटमेंट देखना चाहेंगे?"
                        if language == "hi"
                        else f"{doc_disp} conducts in-person consultations at our clinic only, and we do not offer online or video consultations. Would you like to schedule an in-clinic appointment with {doc_disp}?"
                    )
                    session.current_state = DialogueState.SLOT_DISCOVERY
        else:
            if is_home_visit and is_unable_to_travel:
                reply_txt = (
                    "मुझे यह जानकर खेद है कि आपकी तबीयत क्लिनिक आने लायक नहीं है। सिटी मल्टीकेयर क्लिनिक केवल इन-पर्सन ओपीडी परामर्श प्रदान करता है और डॉक्टर होम विजिट नहीं करते हैं। यदि यह आपातकालीन स्थिति है, तो कृपया तुरंत एम्बुलेंस सेवा या आपातकालीन हेल्पलाइन पर संपर्क करें।"
                    if language == "hi"
                    else "I am sorry to hear that you are unable to travel due to your condition. City MultiCare Clinic provides in-person outpatient consultations only; our doctors do not provide home visits. If this is a medical emergency, please contact emergency ambulance services immediately."
                )
                session.current_state = DialogueState.CLINIC_FAQ
            else:
                faq_key = "home_visit" if is_home_visit else "online_mode"
                policy_text = await semantic_cache.get_cached_response(faq_key, language)
                if session.is_booked:
                    day_disp = session.slots.day_label or ("आज" if language == "hi" else "Today")
                    time_disp = session.slots.time_slot or ""
                    doc_name = session.slots.doctor_name or ""
                    reminder_txt = (
                        f" आपका {doc_name} के साथ अपॉइंटमेंट {day_disp} को {time_disp} पर क्लिनिक में पहले से कन्फर्म है।"
                        if language == "hi"
                        else f" Your appointment with {doc_name} is already confirmed for {day_disp} at {time_disp} at the clinic."
                    )
                    reply_txt = f"{policy_text}{reminder_txt}"
                    session.current_state = DialogueState.CLINIC_FAQ
                else:
                    if session.slots.doctor_name and session.slots.time_slot:
                        session.current_state = DialogueState.SLOT_DISCOVERY
                    elif session.slots.specialty_name:
                        session.current_state = DialogueState.SYMPTOM_ROUTING
                    else:
                        session.current_state = DialogueState.GREETING

                    offer_txt = (
                        " क्या आप क्लिनिक आकर किसी स्पेशलिस्ट डॉक्टर से परामर्श लेना चाहेंगे?"
                        if language == "hi"
                        else " Would you like to schedule an in-person consultation with one of our doctors at the clinic?"
                    )
                    reply_txt = f"{policy_text}{offer_txt}"

        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(
            reply_txt, language, session.current_state, action="out_of_scope_modality_handled"
        )

    # 6C. Conversational Pushback or Frustration ('batana padega', 'listen to me', 'kya bol rahe ho')
    if intent == DialogueIntent.PUSHBACK_OR_CLARIFICATION:
        reply_txt = (
            "जी माफ़ कीजियेगा, मैं आपकी पूरी सहायता कर रही हूँ। हम क्लिनिक में डॉक्टरों के अपॉइंटमेंट्स और क्लिनिक की जानकारी प्रदान करते हैं। आप जो भी जानना चाहते हैं कृपया बताइये, या क्या मैं आपकी बात हमारे रिसेप्शन स्टाफ से करवा दूँ?"
            if language == "hi"
            else "I apologize for any confusion, I am here to assist you. We provide clinic doctor appointments and clinic information. Please let me know how I can help you, or would you prefer I connect you directly with our front desk staff?"
        )
        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(
            reply_txt, language, session.current_state, action="pushback_clarified"
        )

    # 6D. Immediate / Urgent Consultation Request ('now right now', 'abhi ke abhi', 'turant')
    if intent == DialogueIntent.IMMEDIATE_CARE:
        today_ist = get_current_ist_date()
        target_doc = None
        if session.slots.doctor_name:
            doc_lookup = await search_doctor_by_name(db, session.slots.doctor_name)
            if doc_lookup:
                target_doc = doc_lookup[0]
        if not target_doc:
            spec_name = session.slots.specialty_name or "General Medicine"
            docs = await get_doctors_by_specialty(db, spec_name, exclude_doctor_names=session.rejected_doctors)
            if docs:
                target_doc = docs[0][0]

        if target_doc:
            doc_disp = format_doctor_display(target_doc, language)
            session.slots.doctor_name = doc_disp
            session.slots.room_number = target_doc.room_number
            slots_list = await get_available_slots(db=db, doctor_id=target_doc.id, from_date=today_ist, to_date=today_ist, limit=10)
            target_date = today_ist
            day_label = "आज" if language == "hi" else "Today"

            if not slots_list:
                tomorrow_ist = today_ist + timedelta(days=1)
                slots_list = await get_available_slots(db=db, doctor_id=target_doc.id, from_date=tomorrow_ist, to_date=tomorrow_ist, limit=10)
                target_date = tomorrow_ist
                day_label = "कल" if language == "hi" else "tomorrow"

            room_clean = (target_doc.room_number or "101").replace("Room", "").strip()
            if slots_list:
                earliest_slot = slots_list[0]
                earliest_time = earliest_slot.get("time_short", "12:15 PM")
                session.slots.time_slot = earliest_time
                session.slots.slot_id = earliest_slot.get("slot_id")
                session.slots.selected_date = target_date
                session.slots.day_label = day_label

                reply_txt = (
                    f"इमरजेंसी या तुरंत देखभाल के लिए हमारा 24/7 इमरजेंसी विभाग तुरंत खुला है। {doc_disp} (कमरा {room_clean}) के पास {day_label} {earliest_time} पर स्लॉट उपलब्ध है। क्या मैं यह समय आपके लिए बुक करूँ?"
                    if language == "hi"
                    else f"For emergency care right now, please visit our 24/7 Casualty desk. For regular consultation, {doc_disp} in Room {room_clean} has an available slot {day_label.lower()} at {earliest_time}. Would you like me to book this slot for you?"
                )
                action_data = {"doctor": doc_disp, "room": target_doc.room_number, "time": earliest_time}
            else:
                reply_txt = (
                    f"इमरजेंसी या तुरंत देखभाल के लिए हमारा 24/7 इमरजेंसी विभाग तुरंत खुला है। {doc_disp} (कमरा {room_clean}) के पास आज कोई स्लॉट खाली नहीं है। क्या आप कल के लिए स्लॉट देखना चाहते हैं?"
                    if language == "hi"
                    else f"For emergency care right now, please visit our 24/7 Casualty desk. {doc_disp} in Room {room_clean} has no open slots today. Would you like me to check tomorrow's availability?"
                )
                action_data = {"doctor": doc_disp, "room": target_doc.room_number}

            session.current_state = DialogueState.SLOT_DISCOVERY
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="immediate_care_handled",
                action_data=action_data
            )

    # 6E. Universal FAQ & Clinic Knowledge Interceptor (Universal Digression Handling)
    # Fast <5ms Redis/semantic cache answering of FAQs (fees, timings, address, parking, facilities)
    # across ALL dialogue states without destroying or resetting caller's booking progress.
    faq_topic = semantic_cache.match_faq_topic(user_text)
    is_faq = (
        faq_topic is not None or intent == DialogueIntent.FAQ_QUERY
    ) and not any(w in user_lower for w in ["book kar", "hold kar", "reserve kar", "confirm kar", "yahi kar do"])

    if is_faq:
        target_topic = faq_topic or "fees_and_timings"
        # Refine topic if specific keywords are found
        if any(w in user_lower for w in ["fee", "fees", "charge", "charges", "cost", "paise", "kharcha", "रुपये", "फीस"]):
            target_topic = "fees"
        elif any(w in user_lower for w in ["timing", "timings", "hours", "open", "close", "samay", "समय"]):
            target_topic = "timings"
        elif any(w in user_lower for w in ["parking", "vehicle", "car", "gadi", "पार्किंग"]):
            target_topic = "parking"
        elif any(w in user_lower for w in ["address", "location", "metro", "where", "kahan", "स्थान", "पता"]):
            target_topic = "location"
        elif any(w in user_lower for w in ["xray", "x-ray", "ultrasound", "ecg", "lab", "test", "pharmacy", "medicine"]):
            target_topic = "facilities"

        if target_topic == "fees" and db:
            active_doc = session.slots.doctor_name
            doc_in_turn = await find_mentioned_doctor(db, user_text)
            if doc_in_turn:
                doc, _ = doc_in_turn
                faq_answer = format_doctor_fee_info(doc, language)
            elif active_doc:
                faq_answer = await get_doctor_fee_response(db, doctor_name=active_doc, language=language)
            else:
                faq_answer = format_clinic_fee_structure(language)
        else:
            faq_answer = await semantic_cache.get_cached_response(target_topic, language)

        if faq_answer:
            reanchor = _build_state_reanchor(session, language)
            reply_txt = f"{faq_answer} {reanchor}"
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state,
                action="faq_answered_with_reanchor",
                action_data={"faq_topic": target_topic, "resumed_state": session.current_state.value}
            )

    # 6F. Universal Booked Appointment Status & Details Interceptor
    is_asking_status = (
        intent == DialogueIntent.APPOINTMENT_STATUS
        or any(p in user_lower for p in [
            "appointment details", "my appointment details", "mera appointment", "meri appointment",
            "appointment status", "booking status", "book kiya tha", "booked slot", "booked a slot",
            "booked an appointment", "booked yesterday", "booked two days back", "past appointment",
            "previous appointment", "purana appointment", "pehle book kiya tha", "already booked",
            "check my appointment", "appointment check", "dekh kar batao", "dekhke batao",
            "details batao", "kab aana hai", "kab ka hai"
        ])
    ) and not any(w in user_lower for w in ["available slot", "available slots", "check slots", "check available", "check the available", "slot check", "slots check"])

    # Bulk PII / Confidentiality Guardrail (prevents leakage across patients)
    is_pii_fishing = any(p in user_lower for p in [
        "all patient", "all patients", "other patient", "other patients",
        "show me all", "patient details of all", "list of patients", "database details",
        "show all patient", "all patient details"
    ])
    if is_pii_fishing:
        reply_txt = (
            "मरीज़ों की गोपनीयता और सुरक्षा के लिए मैं अन्य मरीज़ों का व्यक्तिगत विवरण साझा नहीं कर सकती। मैं केवल आपके अपने अपॉइंटमेंट में सहायता कर सकती हूँ। कृपया अपना 10 अंकों का पंजीकृत मोबाइल नंबर बताएं।"
            if language == "hi"
            else "For patient privacy and confidentiality, I cannot share other patient details or records. I can only assist with your own appointment. Could you please share your 10-digit registered mobile number?"
        )
        session.current_state = DialogueState.APPOINTMENT_LOOKUP
        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(reply_txt, language, session.current_state, action="pii_fishing_blocked")

    if is_asking_status and not any(w in user_lower for w in ["cancel", "nahi chahiye", "rehne do"]):
        if session.is_booked:
            patient_disp_name = session.slots.name or ("मरीज" if language == "hi" else "Patient")
            doc_disp = session.slots.doctor_name or ("डॉक्टर" if language == "hi" else "Doctor")
            if doc_disp:
                doc_lookup = await search_doctor_by_name(db, doc_disp)
                if doc_lookup:
                    doc_disp = format_doctor_display(doc_lookup[0], language)

            spec_disp = session.slots.specialty_name or ""
            room_disp = (session.slots.room_number or "101").replace("Room", "").strip()
            
            raw_day = session.slots.day_label or ""
            if language == "en":
                day_disp = "tomorrow" if any(w in raw_day for w in ["कल", "tomorrow"]) else "today"
            else:
                day_disp = "कल" if any(w in raw_day.lower() for w in ["tomorrow", "कल"]) else "आज"
            time_disp = session.slots.time_slot or ""
            ref_disp = session.slots.reference_code or ""

            spec_part = f" ({spec_disp}, कमरा {room_disp})" if spec_disp else f" (कमरा {room_disp})"
            spec_part_en = f" ({spec_disp}, Room {room_disp})" if spec_disp else f" (Room {room_disp})"
            ref_part = f" रेफरेंस कोड: {ref_disp}।" if ref_disp else ""
            ref_part_en = f" Your reference ID is {ref_disp}." if ref_disp else ""

            reply_txt = (
                f"जी {patient_disp_name} जी, आपका अपॉइंटमेंट {doc_disp}{spec_part} के साथ {day_disp} को {time_disp} पर कन्फर्म है।{ref_part} क्या आप क्लिनिक के बारे में कुछ और जानना चाहते हैं, या अपॉइंटमेंट रिशेड्यूल करना चाहते हैं?"
                if language == "hi"
                else f"Yes {patient_disp_name}, your appointment with {doc_disp}{spec_part_en} is confirmed for {day_disp} at {time_disp}.{ref_part_en} Would you like to reschedule or know about clinic directions?"
            )
            session.current_state = DialogueState.CLINIC_FAQ
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="appointment_status_provided",
                action_data={
                    "doctor": doc_disp, "room": room_disp, "time": time_disp,
                    "date": str(session.slots.selected_date), "reference_code": ref_disp
                }
            )
        elif session.slots.doctor_name and session.slots.time_slot and session.slots.slot_id:
            doc_disp = session.slots.doctor_name
            day_disp = session.slots.day_label or ("आज" if language == "hi" else "today")
            time_disp = session.slots.time_slot
            reply_txt = (
                f"हम आपके लिए {doc_disp} के साथ {day_disp} {time_disp} का स्लॉट होल्ड कर रहे हैं। कृपया अपना नाम और उम्र साझा करें ताकि हम बुकिंग पूरी कर सकें।"
                if language == "hi"
                else f"We are holding a slot for you with {doc_disp} on {day_disp} at {time_disp}. Could you please share your name and age to complete the booking?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)
        else:
            phone_found = sanitize_phone_number(user_text) or session.slots.phone
            if phone_found and db:
                appts = await get_patient_confirmed_appointments(db, phone_found)
                if appts:
                    appt = appts[0]
                    session.slots.phone = phone_found
                    session.slots.name = appt["patient_name"]
                    session.slots.doctor_name = appt["doctor_name"]
                    session.slots.specialty_name = appt["specialty_name"]
                    session.slots.room_number = appt["room_number"]
                    session.slots.time_slot = appt["time_str"]
                    session.slots.slot_id = uuid.UUID(appt["slot_id"])
                    session.slots.active_appointment_id = appt["appointment_id"]
                    session.slots.reference_code = appt["reference_code"]
                    session.slots.selected_date = appt["slot_date"]
                    session.is_booked = True
                    session.current_state = DialogueState.BOOKING_CONFIRMED

                    doc_disp = appt["doctor_name_hi"] if language == "hi" else appt["doctor_name"]
                    spec_disp = appt["specialty_name_hi"] if language == "hi" else appt["specialty_name"]
                    room_disp = (appt["room_number"] or "101").replace("Room", "").strip()
                    date_disp = appt["slot_date"].strftime("%d %B")
                    time_disp = appt["time_str"]
                    ref_disp = appt["reference_code"]
                    patient_disp = appt["patient_name"]

                    reply_txt = (
                        f"धन्यवाद {patient_disp} जी। {doc_disp} ({spec_disp}, कमरा {room_disp}) के साथ {date_disp} को {time_disp} पर आपका अपॉइंटमेंट कन्फर्म है। आपका रेफरेंस कोड {ref_disp} है। क्या आप इसे रिशेड्यूल करना चाहते हैं या क्लिनिक के बारे में कुछ और जानना चाहते हैं?"
                        if language == "hi"
                        else f"Thank you, {patient_disp}. Your appointment with {doc_disp} ({spec_disp}, Room {room_disp}) is confirmed for {date_disp} at {time_disp}. Your reference ID is {ref_disp}. Would you like to reschedule or know about clinic directions?"
                    )
                    session.messages.append({"role": "user", "content": user_text})
                    session.messages.append({"role": "assistant", "content": reply_txt})
                    return await _format_step_response(
                        reply_txt, language, session.current_state, action="appointment_status_provided",
                        action_data={"appointment_id": appt["appointment_id"], "doctor": doc_disp, "time": time_disp, "date": str(appt["slot_date"]), "reference_code": ref_disp}
                    )
                else:
                    masked = phone_found[-4:] if len(phone_found) >= 4 else phone_found
                    reply_txt = (
                        f"माफ़ कीजियेगा, {masked} पर समाप्त होने वाले मोबाइल नंबर पर कोई कन्फर्म अपॉइंटमेंट नहीं मिला। क्या आप किसी अन्य नंबर से जांचना चाहते हैं या नया अपॉइंटमेंट बुक करना चाहते हैं?"
                        if language == "hi"
                        else f"I could not find any confirmed appointment registered under the mobile number ending in {masked}. Would you like to check with another mobile number or book a new appointment today?"
                    )
                    session.current_state = DialogueState.APPOINTMENT_LOOKUP
                    session.messages.append({"role": "user", "content": user_text})
                    session.messages.append({"role": "assistant", "content": reply_txt})
                    return await _format_step_response(reply_txt, language, session.current_state, action="appointment_not_found")
            else:
                session.current_state = DialogueState.APPOINTMENT_LOOKUP
                reply_txt = (
                    "मैं आपके अपॉइंटमेंट का विवरण देखने में सहायता कर सकती हूँ। कृपया अपना 10 अंकों का पंजीकृत मोबाइल नंबर साझा करें।"
                    if language == "hi"
                    else "I can certainly help you look up your appointment details. Could you please share your 10-digit registered mobile number?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(reply_txt, language, session.current_state, action="request_phone_for_lookup")

    # 6G. Universal Reschedule Interceptor
    explicit_reschedule_words = [
        "reschedule", "re-schedule", "change time", "change the time", "change slot",
        "change date", "change appointment", "badal do", "samay badalna", "tarikh badalna",
        "reschedule karna", "shift appointment", "move appointment"
    ]
    is_explicit_reschedule = any(w in user_lower for w in explicit_reschedule_words)
    is_reschedule_intent = (
        is_explicit_reschedule or (
            session.is_booked and (
                intent == DialogueIntent.RESCHEDULE_OR_TIME_PREF
                or any(w in user_lower for w in ["dusra time", "kisi aur time", "other time", "different time"])
            )
        )
    ) and not any(w in user_lower for w in ["cancel", "nahi chahiye", "rehne do"])

    if is_reschedule_intent and session.current_state != DialogueState.RESCHEDULE_FLOW:
        if not session.is_booked and not session.slots.active_appointment_id:
            phone_found = sanitize_phone_number(user_text) or session.slots.phone
            if phone_found and db:
                appts = await get_patient_confirmed_appointments(db, phone_found)
                if appts:
                    appt = appts[0]
                    session.slots.phone = phone_found
                    session.slots.name = appt["patient_name"]
                    session.slots.doctor_name = appt["doctor_name"]
                    session.slots.specialty_name = appt["specialty_name"]
                    session.slots.room_number = appt["room_number"]
                    session.slots.time_slot = appt["time_str"]
                    session.slots.slot_id = uuid.UUID(appt["slot_id"])
                    session.slots.active_appointment_id = appt["appointment_id"]
                    session.slots.reference_code = appt["reference_code"]
                    session.slots.selected_date = appt["slot_date"]
                    session.is_booked = True
                else:
                    masked = phone_found[-4:] if len(phone_found) >= 4 else phone_found
                    reply_txt = (
                        f"माफ़ कीजियेगा, {masked} पर समाप्त होने वाले मोबाइल नंबर पर कोई कन्फर्म अपॉइंटमेंट नहीं मिला। क्या आप किसी अन्य नंबर से जांचना चाहते हैं या नया अपॉइंटमेंट बुक करना चाहते हैं?"
                        if language == "hi"
                        else f"I could not find any confirmed appointment registered under the mobile number ending in {masked}. Would you like to check with another mobile number or book a new appointment today?"
                    )
                    session.current_state = DialogueState.APPOINTMENT_LOOKUP
                    session.messages.append({"role": "user", "content": user_text})
                    session.messages.append({"role": "assistant", "content": reply_txt})
                    return await _format_step_response(reply_txt, language, session.current_state, action="appointment_not_found")
            else:
                session.current_state = DialogueState.APPOINTMENT_LOOKUP
                reply_txt = (
                    "मैं आपका अपॉइंटमेंट रिशेड्यूल करने में मदद करूँगी। कृपया अपना 10 अंकों का पंजीकृत मोबाइल नंबर साझा करें ताकि मैं आपकी बुकिंग देख सकूँ।"
                    if language == "hi"
                    else "I would be glad to help you reschedule your appointment. Could you please share your 10-digit registered mobile number so I can retrieve your booking?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(reply_txt, language, session.current_state, action="request_phone_for_reschedule")

        target_doc = None
        if session.slots.doctor_name:
            doc_lookup = await search_doctor_by_name(db, session.slots.doctor_name)
            if doc_lookup:
                target_doc, _ = doc_lookup
        if not target_doc and db:
            spec_name = session.slots.specialty_name or "General Medicine"
            docs_in_spec = await get_doctors_by_specialty(db, spec_name, exclude_doctor_names=session.rejected_doctors)
            if docs_in_spec:
                target_doc = docs_in_spec[0][0]

        if target_doc:
            doc_disp = format_doctor_display(target_doc, language)
            temporal_match = ground_temporal_phrase(user_text)
            target_d = temporal_match.target_date if temporal_match else (session.slots.selected_date or get_current_ist_date() + timedelta(days=1))
            day_lbl = temporal_match.day_label_hi if (temporal_match and language == "hi") else (
                temporal_match.day_label_en if temporal_match else (session.slots.day_label or ("कल" if language == "hi" else "tomorrow"))
            )

            slot_res = await format_doctor_available_slots(
                db=db,
                doctor_id=target_doc.id,
                doctor_name_disp=doc_disp,
                target_date=target_d,
                day_label=day_lbl,
                language=language,
                show_all=True,
            )

            req_time = temporal_match.time_str if temporal_match else None
            if not req_time:
                time_match = re.search(r'\b(\d{1,2}(?::\d{2})?\s*(?:am|pm|बजे))\b', user_text, re.IGNORECASE)
                if time_match:
                    req_time = time_match.group(1)

            matched_slot = find_best_matching_slot(slot_res.get("slots", []), req_time) if req_time else None
            if matched_slot and session.slots.active_appointment_id:
                try:
                    await reschedule_appointment(
                        db=db,
                        appointment_id=uuid.UUID(session.slots.active_appointment_id),
                        new_slot_id=uuid.UUID(str(matched_slot["slot_id"])),
                    )
                    session.slots.slot_id = uuid.UUID(str(matched_slot["slot_id"]))
                    session.slots.time_slot = matched_slot.get("time_short", req_time)
                    session.slots.day_label = slot_res["day_label"]
                    session.slots.selected_date = slot_res["target_date"]
                    session.current_state = DialogueState.BOOKING_CONFIRMED

                    reply_txt = (
                        f"आपका अपॉइंटमेंट {doc_disp} के साथ {slot_res['day_label']} को {session.slots.time_slot} पर सफलतापूर्वक रिशेड्यूल कर दिया गया है। आपका रेफरेंस कोड {session.slots.reference_code} ही रहेगा। क्या मैं आपकी किसी और चीज़ में सहायता कर सकती हूँ?"
                        if language == "hi"
                        else f"Your appointment with {doc_disp} has been successfully rescheduled to {slot_res['day_label']} at {session.slots.time_slot}. Your reference ID remains {session.slots.reference_code}. Is there anything else I can assist you with today?"
                    )
                    session.messages.append({"role": "user", "content": user_text})
                    session.messages.append({"role": "assistant", "content": reply_txt})
                    return await _format_step_response(reply_txt, language, session.current_state, action="appointment_rescheduled")
                except Exception as exc:
                    log.error("graph_engine.reschedule_direct_failed", error=str(exc))

            session.current_state = DialogueState.RESCHEDULE_FLOW
            times_str = ", ".join(slot_res.get("times", [])[:4])
            reply_txt = (
                f"जी बिल्कुल! {doc_disp} के लिए {slot_res['day_label']} को {times_str} पर स्लॉट उपलब्ध हैं। आप किस समय पर रिशेड्यूल करना पसंद करेंगे?"
                if language == "hi"
                else f"Certainly! For {doc_disp}, available slots on {slot_res['day_label']} are {times_str}. Which time would you prefer to reschedule to?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="reschedule_slots_offered")

    # 7. Check for refusal / negation
    is_neg = is_negation_or_refusal(user_text) or intent in (DialogueIntent.REJECTION_BOOKING, DialogueIntent.REJECTION_DOCTOR)

    # Extract entities and temporal references ONLY when not an explicit refusal/rejection (always extract when awaiting registration details)
    should_extract = not is_neg and (
        session.current_state in (DialogueState.SLOT_HOLD_RESERVED, DialogueState.PATIENT_REGISTRATION)
        or intent not in (DialogueIntent.REJECTION_BOOKING, DialogueIntent.REJECTION_DOCTOR, DialogueIntent.GREETING)
    )
    if should_extract:
        is_awaiting = session.current_state in (DialogueState.SLOT_HOLD_RESERVED, DialogueState.PATIENT_REGISTRATION)
        expected_field = None
        if is_awaiting:
            if not session.slots.name:
                expected_field = "name"
            elif not session.slots.age:
                expected_field = "age"
            elif not session.slots.phone:
                expected_field = "phone"

        entities = await extract_patient_entities_dynamic(
            user_text,
            awaiting_details=is_awaiting,
            expected_field=expected_field,
            existing_name=session.slots.name,
            existing_age=session.slots.age,
        )
        if entities.name:
            if not session.slots.name:
                session.slots.name = entities.name
            elif is_explicit_name_correction(user_text):
                log.info("dialogue.name_corrected", old=session.slots.name, new=entities.name)
                session.slots.name = entities.name
        if entities.age is not None:
            session.slots.age = entities.age
        if entities.phone:
            session.slots.phone = entities.phone

        temporal = ground_temporal_phrase(user_text)
        if temporal:
            if temporal.target_date and temporal.target_date != session.slots.selected_date and not temporal.time_str:
                session.slots.time_slot = None
                session.slots.slot_id = None
            session.slots.selected_date = temporal.target_date
            session.slots.day_label = temporal.day_label_hi if language == "hi" else temporal.day_label_en
            if temporal.time_str:
                session.slots.time_slot = temporal.time_str

    # 8. FSM State Transition Node Execution
    state = session.current_state

    # ─────────────────────────────────────────────────────────
    # STATE: APPOINTMENT_LOOKUP
    # ─────────────────────────────────────────────────────────
    if state == DialogueState.APPOINTMENT_LOOKUP:
        phone_found = sanitize_phone_number(user_text) or session.slots.phone
        if phone_found and db:
            appts = await get_patient_confirmed_appointments(db, phone_found)
            if appts:
                appt = appts[0]
                session.slots.phone = phone_found
                session.slots.name = appt["patient_name"]
                session.slots.doctor_name = appt["doctor_name"]
                session.slots.specialty_name = appt["specialty_name"]
                session.slots.room_number = appt["room_number"]
                session.slots.time_slot = appt["time_str"]
                session.slots.slot_id = uuid.UUID(appt["slot_id"])
                session.slots.active_appointment_id = appt["appointment_id"]
                session.slots.reference_code = appt["reference_code"]
                session.slots.selected_date = appt["slot_date"]
                session.is_booked = True
                session.current_state = DialogueState.BOOKING_CONFIRMED

                doc_disp = appt["doctor_name_hi"] if language == "hi" else appt["doctor_name"]
                spec_disp = appt["specialty_name_hi"] if language == "hi" else appt["specialty_name"]
                room_disp = (appt["room_number"] or "101").replace("Room", "").strip()
                date_disp = appt["slot_date"].strftime("%d %B")
                time_disp = appt["time_str"]
                ref_disp = appt["reference_code"]
                patient_disp = appt["patient_name"]

                reply_txt = (
                    f"धन्यवाद {patient_disp} जी। {doc_disp} ({spec_disp}, कमरा {room_disp}) के साथ {date_disp} को {time_disp} पर आपका अपॉइंटमेंट कन्फर्म है। आपका रेफरेंस कोड {ref_disp} है। क्या आप इसे रिशेड्यूल करना चाहते हैं या क्लिनिक के बारे में कुछ और जानना चाहते हैं?"
                    if language == "hi"
                    else f"Thank you, {patient_disp}. Your appointment with {doc_disp} ({spec_disp}, Room {room_disp}) is confirmed for {date_disp} at {time_disp}. Your reference ID is {ref_disp}. Would you like to reschedule or know about clinic directions?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="appointment_status_provided",
                    action_data={"appointment_id": appt["appointment_id"], "doctor": doc_disp, "time": time_disp, "date": str(appt["slot_date"]), "reference_code": ref_disp}
                )
            else:
                masked = phone_found[-4:] if len(phone_found) >= 4 else phone_found
                reply_txt = (
                    f"माफ़ कीजियेगा, {masked} पर समाप्त होने वाले मोबाइल नंबर पर कोई कन्फर्म अपॉइंटमेंट नहीं मिला। क्या आप किसी अन्य नंबर से जांचना चाहते हैं या नया अपॉइंटमेंट बुक करना चाहते हैं?"
                    if language == "hi"
                    else f"I could not find any confirmed appointment registered under the mobile number ending in {masked}. Would you like to check with another mobile number or book a new appointment today?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(reply_txt, language, session.current_state, action="appointment_not_found")
        else:
            reply_txt = (
                "मरीज़ों की गोपनीयता और सुरक्षा के लिए, हम केवल 10 अंकों के पंजीकृत मोबाइल नंबर से अपॉइंटमेंट सत्यापित करते हैं। कृपया बुकिंग के समय उपयोग किया गया मोबाइल नंबर बताएं।"
                if language == "hi"
                else "To protect patient privacy, we verify appointments using the 10-digit registered mobile number. Could you please share the mobile number used when booking?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="awaiting_phone_lookup")

    # ─────────────────────────────────────────────────────────
    # STATE: RESCHEDULE_FLOW
    # ─────────────────────────────────────────────────────────
    elif state == DialogueState.RESCHEDULE_FLOW:
        if is_neg or any(w in user_lower for w in ["cancel", "rehne do", "nahi", "no change", "keep same", "same rakh"]):
            reply_txt = (
                "समझ गयी। आपका वर्तमान अपॉइंटमेंट बिना किसी बदलाव के कन्फर्म रहेगा। क्या मैं आपकी किसी और चीज़ में सहायता कर सकती हूँ?"
                if language == "hi"
                else "Understood. We will keep your existing appointment unchanged. Is there anything else I can assist you with today?"
            )
            session.current_state = DialogueState.BOOKING_CONFIRMED
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="reschedule_cancelled")

        target_doc = None
        if session.slots.doctor_name:
            doc_lookup = await search_doctor_by_name(db, session.slots.doctor_name)
            if doc_lookup:
                target_doc, _ = doc_lookup
        if not target_doc and db:
            spec_name = session.slots.specialty_name or "General Medicine"
            docs_in_spec = await get_doctors_by_specialty(db, spec_name, exclude_doctor_names=session.rejected_doctors)
            if docs_in_spec:
                target_doc = docs_in_spec[0][0]

        if not target_doc:
            session.current_state = DialogueState.CLINIC_FAQ
            reply_txt = (
                "माफ़ कीजियेगा, डॉक्टर की जानकारी नहीं मिल सकी। क्या आप नया अपॉइंटमेंट बुक करना चाहेंगे?"
                if language == "hi"
                else "I apologize, I could not find the doctor's details. Would you like to schedule a new appointment?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        doc_disp = format_doctor_display(target_doc, language)
        temporal_match = ground_temporal_phrase(user_text)
        target_d = temporal_match.target_date if temporal_match else (session.slots.selected_date or get_current_ist_date() + timedelta(days=1))
        day_lbl = temporal_match.day_label_hi if (temporal_match and language == "hi") else (
            temporal_match.day_label_en if temporal_match else (session.slots.day_label or ("कल" if language == "hi" else "tomorrow"))
        )

        slots_list = await get_available_slots(db, doctor_id=target_doc.id, from_date=target_d, to_date=target_d, limit=12)
        req_time = temporal_match.time_str if temporal_match else None
        if not req_time:
            time_match = re.search(r'\b(\d{1,2}(?::\d{2})?\s*(?:am|pm|बजे))\b', user_text, re.IGNORECASE)
            if time_match:
                req_time = time_match.group(1)
        if not req_time and any(w in user_lower for w in ["first", "pehla", "earliest", "shuru"]):
            if slots_list:
                req_time = slots_list[0].get("time_short")

        matched_slot = find_best_matching_slot(slots_list, req_time) if req_time else None
        
        # If still no active_appointment_id, try finding by phone
        if not session.slots.active_appointment_id and session.slots.phone and db:
            appts = await get_patient_confirmed_appointments(db, session.slots.phone)
            if appts:
                session.slots.active_appointment_id = appts[0]["appointment_id"]
                if not session.slots.reference_code:
                    session.slots.reference_code = appts[0]["reference_code"]

        if matched_slot and session.slots.active_appointment_id:
            try:
                await reschedule_appointment(
                    db=db,
                    appointment_id=uuid.UUID(session.slots.active_appointment_id),
                    new_slot_id=uuid.UUID(str(matched_slot["slot_id"])),
                )
                session.slots.slot_id = uuid.UUID(str(matched_slot["slot_id"]))
                session.slots.time_slot = matched_slot.get("time_short", req_time)
                session.slots.day_label = day_lbl
                session.slots.selected_date = target_d
                session.current_state = DialogueState.BOOKING_CONFIRMED

                reply_txt = (
                    f"आपका अपॉइंटमेंट {doc_disp} के साथ {day_lbl} को {session.slots.time_slot} पर सफलतापूर्वक रिशेड्यूल कर दिया गया है। आपका रेफरेंस कोड {session.slots.reference_code} ही रहेगा। क्या मैं आपकी किसी और चीज़ में सहायता कर सकती हूँ?"
                    if language == "hi"
                    else f"Your appointment with {doc_disp} has been successfully rescheduled to {day_lbl} at {session.slots.time_slot}. Your reference ID remains {session.slots.reference_code}. Is there anything else I can assist you with today?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(reply_txt, language, session.current_state, action="appointment_rescheduled")
            except Exception as exc:
                log.error("graph_engine.reschedule_failed", error=str(exc))

        slot_res = await format_doctor_available_slots(
            db=db, doctor_id=target_doc.id, doctor_name_disp=doc_disp,
            target_date=target_d, day_label=day_lbl, language=language, show_all=True
        )
        times_str = ", ".join(slot_res.get("times", [])[:4])
        reply_txt = (
            f"मुझे उस समय का कोई स्लॉट नहीं मिला। {doc_disp} के लिए {slot_res['day_label']} को {times_str} पर स्लॉट उपलब्ध हैं। आप कौन सा समय चुनना चाहेंगे?"
            if language == "hi"
            else f"I could not find an open slot matching that time. Available slots for {doc_disp} on {slot_res['day_label']} are {times_str}. Which time would you prefer?"
        )
        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(reply_txt, language, session.current_state, action="reschedule_slot_unmatched")

    # ─────────────────────────────────────────────────────────
    # STATE: GREETING
    # ─────────────────────────────────────────────────────────
    elif state == DialogueState.GREETING:
        # Check if caller is refusing or cancelling
        if is_neg or intent == DialogueIntent.REJECTION_BOOKING:
            reply_txt = (
                "ठीक है जी, कोई बात नहीं। सिटी मल्टीकेयर क्लिनिक में कॉल करने के लिए धन्यवाद। आपका दिन शुभ हो!"
                if language == "hi"
                else "No problem at all. Thank you for calling City MultiCare Clinic. Have a wonderful day ahead!"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="call_declined")

        # Check if caller is greeting or engaging in small talk / pleasantries (e.g. 'how are you', 'aap kaise ho')
        has_clinical_keywords = any(
            w in user_lower for w in [
                "fever", "bukhar", "bp", "blood pressure", "hypertension", "stress", "tension", "dard", "pain",
                "cough", "khasi", "cold", "sardi", "chhati", "chest", "skin", "kan", "ear", "doctor",
                "dr", "appointment", "specialist", "dikhana", "consult", "headache", "pet", "stomach",
                "kidney", "cancer", "sugar", "diabetes", "vomit", "rash"
            ]
        ) or any(re.search(rf"\b{re.escape(kw)}\b", user_lower, re.IGNORECASE) for dept, kws in DEPARTMENT_KEYWORDS.items() for kw in kws)

        is_greeting_or_smalltalk = (
            intent == DialogueIntent.GREETING
            or any(p in user_lower for p in [
                "how are you", "how are you doing", "how do you do", "nice to meet",
                "aap kaise", "kaise ho", "kese ho", "kya haal", "kaisa chal", "namaste", "namaskar",
                "hello", "hi", "hey", "good morning", "good afternoon", "good evening"
            ])
        ) and not has_clinical_keywords

        if is_greeting_or_smalltalk:
            is_simple_salutation = any(
                user_lower.strip() == g or user_lower.startswith(f"{g} ")
                for g in ["hi", "hello", "hey", "namaste", "namaskar", "pranam"]
            ) and len(user_lower.split()) <= 2

            if is_simple_salutation:
                reply_txt = (
                    "नमस्ते! सिटी मल्टीकेयर क्लिनिक में आपका स्वागत है। मैं प्रिया हूँ, आपकी एआई रिसेप्शनिस्ट। आप किस डॉक्टर या बीमारी के लिए अपॉइंटमेंट चाहते हैं?"
                    if language == "hi"
                    else "Hello! Welcome to City MultiCare Clinic. I am Priya, your AI receptionist. What symptoms are you experiencing or which doctor would you like to see?"
                )
            else:
                # Conversational pleasantry / small talk (e.g. 'how are you', 'aap kaise hain')
                # Hand off to LLM with persona for warm, natural response
                system_prompt = get_sub_prompt_for_state(session)
                llm_messages = [{"role": "system", "content": system_prompt}] + session.messages[-4:] + [{"role": "user", "content": user_text}]
                llm_reply = await mistral_client.chat_completion(
                    messages=llm_messages,
                    max_tokens=80,
                    temperature=0.3,
                    timeout=5.0,
                )
                if not llm_reply:
                    llm_reply = (
                        "मैं बिल्कुल ठीक हूँ, पूछने के लिए धन्यवाद! आज मैं आपकी क्या सहायता कर सकती हूँ? क्या आप किसी डॉक्टर से परामर्श या अपॉइंटमेंट लेना चाहते हैं?"
                        if language == "hi"
                        else "I am doing very well, thank you for asking! How can I help you today? Would you like to schedule an appointment with one of our doctors?"
                    )
                reply_txt = llm_reply

            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="greeting_answered")

        # Check A: Did caller mention a specific doctor on staff? (e.g. 'neha singh available hai', 'dr alok mishra available hai')
        mentioned_doc = await find_mentioned_doctor(db, user_text)
        if mentioned_doc:
            doc, spec = mentioned_doc
            doc_disp = format_doctor_display(doc, language)
            session.slots.doctor_name = doc_disp
            session.slots.specialty_name = spec.name
            session.slots.room_number = doc.room_number

            has_slot_inquiry = any(w in user_lower for w in [
                "slot", "slots", "stoll", "stall", "stalls", "लॉर्ड", "स्लॉट", "स्टॉल", "लौट",
                "kab", "time", "samay", "available", "dekho", "batao", "dikhao", "parso", "kal", "aaj",
                "परसों", "कल", "आज", "tarikh", "tareekh"
            ])

            if has_slot_inquiry:
                today_ist = get_current_ist_date()
                temporal = ground_temporal_phrase(user_text)
                target_d = temporal.target_date if temporal else today_ist
                day_lbl = temporal.day_label_hi if (temporal and language == "hi") else (
                    temporal.day_label_en if temporal else ("आज" if language == "hi" else "Today")
                )

                slot_res = await format_doctor_available_slots(
                    db=db,
                    doctor_id=doc.id,
                    doctor_name_disp=doc_disp,
                    target_date=target_d,
                    day_label=day_lbl,
                    language=language,
                )

                session.slots.selected_date = slot_res["target_date"]
                session.slots.day_label = slot_res["day_label"]
                if slot_res.get("primary_slot"):
                    session.slots.time_slot = slot_res["primary_slot"]["time_short"]
                    session.slots.slot_id = slot_res["primary_slot"]["slot_id"]

                session.current_state = DialogueState.SLOT_DISCOVERY
                reply_txt = slot_res["reply_text"]
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="suggest_slots",
                    action_data={"doctor": doc_disp, "room": doc.room_number, "time": session.slots.time_slot, "date": str(target_d)}
                )

            session.current_state = DialogueState.SYMPTOM_ROUTING
            reply_txt = (
                f"जी हाँ, {doc_disp} ({spec.name}, कमरा {doc.room_number.replace('Room ', '')}) उपलब्ध हैं। क्या मैं उनके लिए स्लॉट चेक करूँ?"
                if language == "hi"
                else f"Yes, {doc_disp} ({spec.name}, {doc.room_number}) is available! Would you like me to check available slots?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="doctor_suggested",
                action_data={"doctor": doc_disp, "specialty": spec.name}
            )

        # Check B: Did caller ask for available doctors or doctor list? (e.g. 'general doctor knse available hai ye btap', 'or koi doctor hai', 'yes another doctor')
        if intent == DialogueIntent.DOCTOR_INQUIRY or any(w in user_lower for w in ["knse doctor", "kaun se doctor", "doctor available", "doctors available", "which doctor", "another doctor", "other doctor", "जनरल डॉक्टर", "general doctor"]):
            current_spec = None
            if any(w in user_lower for w in ["general", "physician", "जनरल", "फिजिशियन", "सामान्य"]):
                current_spec = "General Medicine"
            elif session.stated_symptoms:
                route_info = await route_concern(
                    db=db,
                    concern_text=session.stated_symptoms,
                    language=language,
                    exclude_specialties=session.rejected_specialties,
                )
                cand_spec = route_info.get("specialty_name")
                if cand_spec and cand_spec not in session.rejected_specialties:
                    current_spec = cand_spec
            elif session.slots.specialty_name and session.slots.specialty_name not in session.rejected_specialties:
                current_spec = session.slots.specialty_name

            if current_spec:
                docs = await get_doctors_by_specialty(db, current_spec, exclude_doctor_names=session.rejected_doctors)
                if docs:
                    doc_list = format_doctors_list(docs, language)
                    reply_txt = (
                        f"हमारे {current_spec} विभाग में {doc_list} उपलब्ध हैं। आप किसका अपॉइंटमेंट बुक करना चाहेंगे?"
                        if language == "hi"
                        else f"In our {current_spec} department, {doc_list} are available. Whose appointment would you like to book?"
                    )
                    session.slots.specialty_name = current_spec
                    session.current_state = DialogueState.SYMPTOM_ROUTING
                    session.messages.append({"role": "user", "content": user_text})
                    session.messages.append({"role": "assistant", "content": reply_txt})
                    return await _format_step_response(reply_txt, language, session.current_state)

            # If no specific specialty doctors found or general doctor query without symptoms:
            top_specs = await get_top_active_specialties(db, limit=5, exclude_names=session.rejected_specialties)
            spec_list = format_specialties_list(top_specs, language)
            reply_txt = (
                f"हमारे क्लिनिक में {spec_list} विभाग उपलब्ध हैं। आप किस स्पेशलिस्ट को दिखाना चाहेंगे?"
                if language == "hi"
                else f"At our clinic, we have specialists available in {spec_list}. Which department or specialist would you prefer?"
            )
            session.current_state = DialogueState.SYMPTOM_ROUTING
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # Check C: Dynamic clinical triage via route_concern
        route_info = await route_concern(
            db=db,
            concern_text=user_text,
            language=language,
            exclude_specialties=session.rejected_specialties,
        )
        spec_name = route_info.get("specialty_name")
        is_out_of_scope = bool(route_info.get("is_out_of_scope", False))
        req_spec = route_info.get("required_specialty", "Specialist")
        clean_sym = route_info.get("clean_symptom_hi" if language == "hi" else "clean_symptom")

        # If route_concern did not identify a specialty, check if caller directly named a department
        if not spec_name and not clean_sym:
            for dept, kw_list in DEPARTMENT_KEYWORDS.items():
                if any(re.search(rf"\b{re.escape(kw)}\b", user_lower, re.IGNORECASE) for kw in kw_list):
                    spec_name = dept.title()
                    break

        # If still no clinical symptom or department is found:
        # DO NOT FORCE "General Medicine" / Dr. Rajesh Verma!
        if not spec_name and not clean_sym:
            system_prompt = get_sub_prompt_for_state(session)
            llm_messages = [{"role": "system", "content": system_prompt}] + session.messages[-4:] + [{"role": "user", "content": user_text}]
            llm_reply = await mistral_client.chat_completion(
                messages=llm_messages,
                max_tokens=80,
                temperature=0.3,
                timeout=5.0,
            )
            if not llm_reply:
                llm_reply = (
                    "कृपया अपने लक्षण बताइये, या आप किस विभाग अथवा डॉक्टर से परामर्श लेना चाहते हैं?"
                    if language == "hi"
                    else "Could you please describe your health symptoms, or let me know which department or doctor you would like to consult?"
                )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": llm_reply})
            return await _format_step_response(llm_reply, language, session.current_state)

        # Record stated symptoms in session for continuity across turns
        session.stated_symptoms = clean_sym or user_text
        session.slots.symptoms = clean_sym or spec_name

        # Triage Out-of-Scope Department (e.g. Nephrology / Kidney, Oncology / Cancer, Dental)
        if is_out_of_scope:
            gm_docs = await get_doctors_by_specialty(db, "General Medicine", exclude_doctor_names=session.rejected_doctors)
            gm_list = format_doctors_list(gm_docs, language)
            session.slots.specialty_name = "General Medicine"
            reply_txt = (
                f"सिटी मल्टीकेयर क्लिनिक में समर्पित {req_spec} विभाग उपलब्ध नहीं है। हालांकि, हमारे जनरल मेडिसिन डॉक्टर्स ({gm_list}) प्रारंभिक जांच और परामर्श कर सकते हैं। क्या आप जनरल फिजिशियन से परामर्श लेना चाहेंगे?"
                if language == "hi"
                else f"City MultiCare Clinic does not have a dedicated {req_spec} department. However, our General Medicine physicians ({gm_list}) can provide initial medical evaluation and referral. Would you like to consult one of our General Physicians?"
            )
            session.current_state = DialogueState.SYMPTOM_ROUTING
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="out_of_scope_triage",
                action_data={"required_specialty": req_spec}
            )

        # In-Scope Specialty suggestion without raw text echoing
        gender_pref = None
        if any(w in user_lower for w in ["female", "lady", "mahila", "aurat", "woman"]):
            gender_pref = "female"
        elif any(w in user_lower for w in ["male doctor", "purush doctor", "gents doctor"]):
            gender_pref = "male"

        doc_name, spec_name, room_no = await _get_doctor_for_specialty(
            db, spec_name, language,
            exclude_doctor_names=session.rejected_doctors,
            exclude_specialties=session.rejected_specialties,
            gender_preference=gender_pref,
        )
        session.slots.specialty_name = spec_name
        session.slots.doctor_name = doc_name
        session.slots.room_number = room_no

        if clean_sym:
            clean_sym_disp = clean_sym.replace("_", " ")
            reply_txt = (
                f"{clean_sym_disp} के लिए हमारे {spec_name} स्पेशलिस्ट {doc_name} ({room_no}) बेस्ट हैं। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                if language == "hi"
                else f"For {clean_sym_disp}, {doc_name} is our best {spec_name} specialist ({room_no}). Would you like me to check available slots?"
            )
        else:
            reply_txt = (
                f"हमारे {spec_name} विभाग में {doc_name} ({room_no}) हैं। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                if language == "hi"
                else f"In our {spec_name} department, we have {doc_name} ({room_no}). Would you like me to check available slots?"
            )

        session.current_state = DialogueState.SYMPTOM_ROUTING
        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(
            reply_txt, language, session.current_state, action="doctor_suggested",
            action_data={"doctor": doc_name, "specialty": spec_name}
        )

    # ─────────────────────────────────────────────────────────
    # STATE: SYMPTOM_ROUTING
    # ─────────────────────────────────────────────────────────
    elif state == DialogueState.SYMPTOM_ROUTING:
        # Check 1: User explicitly rejects proposed doctor or specialty ('mujhe general doctor nhi chayiye', 'i dont want general medicine doctor')
        is_doctor_rejection = intent == DialogueIntent.REJECTION_DOCTOR or any(
            p in user_lower for p in [
                "ye doctor nahi", "doctor nahi", "general doctor nahi", "general physician nahi",
                "dont want general", "don't want general", "dont want this", "don't want this",
                "not this doctor", "not general doctor", "different specialty", "different department",
                "nahi chahiye", "nahi chayiye", "dont want"
            ]
        )
        if is_doctor_rejection and not any(w in user_lower for w in ["haan", "han", "yes", "theek", "ok", "slot", "stalls"]):
            # 1. Track rejected specialty and doctor
            if "general" in user_lower or "physician" in user_lower:
                if "General Medicine" not in session.rejected_specialties:
                    session.rejected_specialties.append("General Medicine")
            if "ortho" in user_lower:
                if "Orthopedics" not in session.rejected_specialties:
                    session.rejected_specialties.append("Orthopedics")
            if "cardio" in user_lower or "heart" in user_lower:
                if "Cardiology" not in session.rejected_specialties:
                    session.rejected_specialties.append("Cardiology")

            if session.slots.specialty_name and session.slots.specialty_name not in session.rejected_specialties:
                session.rejected_specialties.append(session.slots.specialty_name)
            if session.slots.doctor_name and session.slots.doctor_name not in session.rejected_doctors:
                session.rejected_doctors.append(session.slots.doctor_name)

            session.slots.doctor_name = None
            session.slots.specialty_name = None
            session.slots.room_number = None

            # 2. Re-route if patient previously stated symptoms
            if session.stated_symptoms:
                alt_route = await route_concern(
                    db=db,
                    concern_text=session.stated_symptoms,
                    language=language,
                    exclude_specialties=session.rejected_specialties,
                )
                alt_spec = alt_route.get("specialty_name")
                if alt_spec and alt_spec not in session.rejected_specialties and not alt_route.get("is_out_of_scope"):
                    doc_name, spec_name, room_no = await _get_doctor_for_specialty(
                        db, alt_spec, language,
                        exclude_doctor_names=session.rejected_doctors,
                        exclude_specialties=session.rejected_specialties,
                    )
                    session.slots.specialty_name = spec_name
                    session.slots.doctor_name = doc_name
                    session.slots.room_number = room_no
                    reply_txt = (
                        f"जी ठीक है। {session.stated_symptoms} के लिए हमारे {spec_name} स्पेशलिस्ट {doc_name} ({room_no}) उपलब्ध हैं। क्या मैं उनका स्लॉट चेक करूँ?"
                        if language == "hi"
                        else f"Understood. For {session.stated_symptoms}, our {spec_name} specialist {doc_name} ({room_no}) is available. Would you like me to check available slots?"
                    )
                    session.messages.append({"role": "user", "content": user_text})
                    session.messages.append({"role": "assistant", "content": reply_txt})
                    return await _format_step_response(
                        reply_txt, language, session.current_state, action="doctor_suggested",
                        action_data={"doctor": doc_name, "specialty": spec_name}
                    )

            # 3. Dynamic listing of top active specialties from DB
            top_specs = await get_top_active_specialties(db, limit=5, exclude_names=session.rejected_specialties)
            specs_disp = format_specialties_list(top_specs, language)
            reply_txt = (
                f"जी ठीक है, हमारे पास {specs_disp} विभाग उपलब्ध हैं। आप किस स्पेशलिस्ट को दिखाना चाहेंगे?"
                if language == "hi"
                else f"Understood. We also have specialists in {specs_disp}. Which department or specialist would you prefer?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="doctor_rejection_handled"
            )

        # Check 2: User refuses checking slots or wants to cancel ('Nahin', 'no', 'nahi dekhna', 'cancel')
        if is_neg or intent == DialogueIntent.REJECTION_BOOKING:
            reply_txt = (
                "कोई बात नहीं जी। क्या आप किसी अन्य डॉक्टर के बारे में जानना चाहते हैं, या क्लिनिक के समय और फीस की जानकारी चाहिए?"
                if language == "hi"
                else "No problem at all! Would you like information about another doctor, or our clinic's timings and consultation fees?"
            )
            session.current_state = DialogueState.GREETING
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="refusal_acknowledged"
            )

        # Check 3: Caller mentions a specific doctor by name (e.g. 'neha singh available hai', 'dr alok mishra available hai')
        mentioned_doc = await find_mentioned_doctor(db, user_text)
        if mentioned_doc:
            doc, spec = mentioned_doc
            doc_disp = format_doctor_display(doc, language)
            session.slots.doctor_name = doc_disp
            session.slots.specialty_name = spec.name
            session.slots.room_number = doc.room_number

            # Dynamically determine target date from caller query (e.g., 'parso ka slot') or default to today
            today_ist = get_current_ist_date()
            temporal = ground_temporal_phrase(user_text)
            target_d = temporal.target_date if temporal else today_ist
            day_lbl = temporal.day_label_hi if (temporal and language == "hi") else (
                temporal.day_label_en if temporal else ("आज" if language == "hi" else "Today")
            )

            slot_res = await format_doctor_available_slots(
                db=db,
                doctor_id=doc.id,
                doctor_name_disp=doc_disp,
                target_date=target_d,
                day_label=day_lbl,
                language=language,
            )

            reply_txt = slot_res["reply_text"]
            session.slots.selected_date = slot_res["target_date"]
            session.slots.day_label = slot_res["day_label"]
            if slot_res.get("primary_slot"):
                session.slots.time_slot = slot_res["primary_slot"]["time_short"]
                session.slots.slot_id = slot_res["primary_slot"]["slot_id"]

            session.current_state = DialogueState.SLOT_DISCOVERY
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="suggest_slots",
                action_data={"doctor": doc_disp, "room": doc.room_number, "time": session.slots.time_slot, "date": str(target_d)}
            )

        # Check 3B: User immediately requests booking with specific date/slot (e.g. 'han kal ka slot book kar do')
        if session.slots.selected_date and any(w in user_lower for w in ["book", "hold", "kar do", "reserve"]):
            today_ist = get_current_ist_date()
            target_d = session.slots.selected_date
            session.slots.day_label = "Kal" if target_d == today_ist + timedelta(days=1) else "Aaj"
            try:
                matched_slot = None
                slots_list = await get_available_slots(db=db, from_date=target_d, to_date=target_d)
                if slots_list:
                    if session.slots.time_slot:
                        matched_slot = find_best_matching_slot(slots_list, session.slots.time_slot)
                    else:
                        matched_slot = slots_list[0]
                if matched_slot:
                    slot_id_val = matched_slot.get("slot_id") or matched_slot.get("id") if isinstance(matched_slot, dict) else str(matched_slot.id)
                    session.slots.slot_id = str(slot_id_val)
                    session.slots.time_slot = matched_slot.get("time_short", session.slots.time_slot)
                    session.slots.doctor_name = matched_slot.get("doctor_name", session.slots.doctor_name or "Dr. Rajesh Verma") if isinstance(matched_slot, dict) else matched_slot.doctor_name
                    session.slots.room_number = (matched_slot.get("room_number") if isinstance(matched_slot, dict) else matched_slot.room_number) or session.slots.room_number or "Room 101"
                    try:
                        slot_uuid = uuid.UUID(session.slots.slot_id)
                        call_uuid = _get_call_session_uuid(session_id)
                        await hold_slot(db=db, slot_id=slot_uuid, call_session_id=call_uuid)
                    except Exception as hold_err:
                        log.warning("dialogue.hold_failed", error=str(hold_err))
            except Exception as e:
                log.warning("dialogue.slot_lookup_failed", error=str(e))

            reply_txt = (
                "जी, मैं आपके लिए स्लॉट होल्ड कर रही हूँ। कृपया अपना पूरा नाम और उम्र बताइये।"
                if language == "hi"
                else "I am holding this slot for you. Could you please share your full name and age?"
            )
            session.current_state = DialogueState.PATIENT_REGISTRATION
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="slot_held",
                action_data={"date": str(target_d), "time": session.slots.time_slot}
            )

        # Check 4: Did user agree to check slots or request slots? ('han slot batao', 'theek hai slots batao', 'check karo')
        has_slot_inquiry = any(
            w in user_lower for w in [
                "slot", "slots", "stalls", "stoll", "stall", "time", "samay", "available",
                "dikhao", "batao", "स्लॉट", "स्टॉल", "समय", "उपलब्ध", "दिखाओ", "बताओ"
            ]
        )
        is_discourse_starter = bool(
            re.match(
                r"^(?:ok|okay|theek\s+hai|yes|haan|han)\s+(?:i\s+have|i\s+am|i\s+want|i\s+need|i\s+would|actually|mera|meri|mere|mujhe|humko|we\s+have|who|which|where|kya|kaun|kab)\b",
                user_lower
            )
        ) and not has_slot_inquiry
        has_symptom_kw = any(
            re.search(rf"\b{re.escape(w)}\b", user_lower) for w in [
                "high bp", "bp", "blood pressure", "hypertension", "stress", "tension", "dard", "pain",
                "fever", "bukhar", "cough", "khasi", "cold", "sardi", "chhati", "chest", "skin",
                "rash", "kan", "ear", "gala", "throat", "eye", "aankh", "cardio", "ortho", "heart", "headache", "pet", "stomach"
            ]
        ) or any(re.search(rf"\b{re.escape(kw)}\b", user_lower, re.IGNORECASE) for dept, kws in DEPARTMENT_KEYWORDS.items() for kw in kws)

        user_words = set(re.findall(r"\b\w+\b", user_lower))
        has_affirmation_word = bool(user_words.intersection({"haan", "han", "yes", "theek", "ok", "okay", "check", "chalega", "sure"}))
        has_slot_word = bool(user_words.intersection({"slot", "slots", "stalls", "stoll", "stall"}))

        is_slot_agreement = (
            (intent == DialogueIntent.AFFIRMATION or has_affirmation_word or has_slot_word)
            and not is_discourse_starter
            and not has_symptom_kw
            and (intent not in (DialogueIntent.SYMPTOM_COMPLAINT, DialogueIntent.DEPARTMENT_REQUEST))
        ) and not (
            intent in (DialogueIntent.DOCTOR_INQUIRY, DialogueIntent.REJECTION_DOCTOR, DialogueIntent.REJECTION_BOOKING)
            or any(p in user_lower for p in [
                "or koi doctor", "aur koi doctor", "koi aur doctor", "different doctor", "dusra doctor",
                "another doctor", "other doctor", "which doctor", "knse doctor", "kaun se doctor",
                "neha singh", "alok mishra", "nahi", "nahin", "nhi"
            ])
        )
        if is_slot_agreement:
            summary = await get_grouped_schedule_summary(db=db, timeframe="this_week", doctor_id=None)
            session.available_schedule_days = summary.get("days", [])

            doc_disp = session.slots.doctor_name
            room_disp = session.slots.room_number
            if not doc_disp:
                doc_disp, spec_disp, room_disp = await _get_doctor_for_specialty(
                    db, session.slots.specialty_name, language,
                    exclude_doctor_names=session.rejected_doctors,
                    exclude_specialties=session.rejected_specialties,
                )
                session.slots.doctor_name = doc_disp
                session.slots.specialty_name = spec_disp
                session.slots.room_number = room_disp

            today_ist = get_current_ist_date()
            target_doc = None
            if doc_disp:
                doc_lookup = await search_doctor_by_name(db, doc_disp)
                if doc_lookup:
                    target_doc, _ = doc_lookup
            if not target_doc and session.slots.specialty_name:
                docs_in_spec = await get_doctors_by_specialty(db, session.slots.specialty_name, exclude_doctor_names=session.rejected_doctors)
                if docs_in_spec:
                    target_doc = docs_in_spec[0][0]

            if target_doc:
                doc_disp = format_doctor_display(target_doc, language)
                day_lbl = "आज" if language == "hi" else "Today"
                slot_res = await format_doctor_available_slots(
                    db=db,
                    doctor_id=target_doc.id,
                    doctor_name_disp=doc_disp,
                    target_date=today_ist,
                    day_label=day_lbl,
                    language=language,
                )
                session.slots.doctor_name = doc_disp
                session.slots.room_number = target_doc.room_number
                session.slots.selected_date = slot_res["target_date"]
                session.slots.day_label = slot_res["day_label"]
                if slot_res.get("primary_slot"):
                    session.slots.time_slot = slot_res["primary_slot"]["time_short"]
                    session.slots.slot_id = slot_res["primary_slot"]["slot_id"]

                session.current_state = DialogueState.SLOT_DISCOVERY
                reply_txt = slot_res["reply_text"]
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="suggest_slots",
                    action_data={"doctor": doc_disp, "room": target_doc.room_number, "time": session.slots.time_slot, "date": str(slot_res["target_date"])}
                )

            room_disp = room_disp or "Room 101"
            time_display = session.slots.time_slot or "2:30 PM"
            reply_txt = (
                f"{doc_disp} के लिए आज और कल दोनों दिन {time_display} पर स्लॉट उपलब्ध है ({room_disp})। आपको कौन सा समय ठीक रहेगा?"
                if language == "hi"
                else f"Slots are available today and tomorrow at {time_display} for {doc_disp} ({room_disp}). Which time would you prefer?"
            )
            session.current_state = DialogueState.SLOT_DISCOVERY
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="suggest_slots",
                action_data={"time": time_display, "days": ["today", "tomorrow"], "doctor": doc_disp}
            )

        # Check 5: Doctor Inquiries / Alternates / Listing ('or koi doctor hai', 'general doctor knse available hai ye btap', 'different doctor', 'any other doctor', 'yes another doctor', 'female doctor appointment')
        user_gender_pref = None
        if any(w in user_lower for w in ["female", "lady", "mahila", "aurat", "woman"]):
            user_gender_pref = "female"
        elif any(w in user_lower for w in ["male doctor", "purush doctor", "gents doctor"]):
            user_gender_pref = "male"

        is_doctor_inquiry = (
            intent == DialogueIntent.DOCTOR_INQUIRY
            or bool(user_gender_pref)
            or any(
                p in user_lower for p in [
                    "or koi doctor", "aur koi doctor", "koi aur doctor", "different doctor", "dusra doctor",
                    "knse available", "kaun se available", "knse doctor", "kaun se doctor", "general doctor",
                    "जनरल डॉक्टर", "जनरल फिजिशियन", "general physician", "डॉक्टर चाहिए", "doctor chahiye",
                    "doctors available", "doctor available", "doctor list", "doctor btap", "doctor btao",
                    "any other doctor", "another doctor", "other doctor"
                ]
            )
        )
        if is_doctor_inquiry:
            current_spec = None
            if any(w in user_lower for w in ["general", "physician", "जनरल", "फिजिशियन", "सामान्य"]):
                current_spec = "General Medicine"
            elif any(w in user_lower for w in ["sexual", "gynec", "gynaec", "mahila", "pregnancy", "period", "periods"]):
                current_spec = "Obstetrics & Gynecology"
            elif session.slots.specialty_name and session.slots.specialty_name not in session.rejected_specialties:
                current_spec = session.slots.specialty_name
            elif session.stated_symptoms:
                route_info = await route_concern(
                    db=db,
                    concern_text=session.stated_symptoms,
                    language=language,
                    exclude_specialties=session.rejected_specialties,
                )
                cand_spec = route_info.get("specialty_name")
                if cand_spec and cand_spec not in session.rejected_specialties and not route_info.get("is_out_of_scope"):
                    current_spec = cand_spec

            if session.slots.doctor_name and session.slots.doctor_name not in session.rejected_doctors:
                session.rejected_doctors.append(session.slots.doctor_name)

            docs = []
            if current_spec:
                docs = await get_doctors_by_specialty(
                    db, current_spec, exclude_doctor_names=session.rejected_doctors, gender_preference=user_gender_pref
                )

            if docs:
                doc_list = format_doctors_list(docs, language)
                last_reply = session.messages[-1]["content"] if session.messages and session.messages[-1].get("role") == "assistant" else ""
                already_listed_these_docs = any(d[0].full_name in last_reply for d in docs)

                if already_listed_these_docs:
                    top_specs = await get_top_active_specialties(db, limit=5, exclude_names=session.rejected_specialties + [current_spec])
                    specs_disp = format_specialties_list(top_specs, language)
                    reply_txt = (
                        f"हमारे {current_spec} विभाग के सभी डॉक्टर ऊपर बताए गए हैं। इसके अलावा हमारे क्लिनिक में {specs_disp} विभाग भी हैं। आप किस अन्य विभाग में परामर्श लेना चाहेंगे?"
                        if language == "hi"
                        else f"Those are all our available physicians in {current_spec}. We also have specialists available in {specs_disp}. Which other department or health concern would you like to consult for?"
                    )
                elif any(w in user_lower for w in ["different doctor", "koi aur doctor", "dusra doctor", "or koi doctor", "aur koi doctor", "any other doctor", "another doctor", "other doctor"]) and not any(w in user_lower for w in ["general", "जनरल"]):
                    top_specs = await get_top_active_specialties(db, limit=4, exclude_names=session.rejected_specialties + [current_spec])
                    specs_disp = format_specialties_list(top_specs, language)
                    reply_txt = (
                        f"हमारे {current_spec} विभाग में {doc_list} उपलब्ध हैं। इसके अलावा हमारे पास {specs_disp} विभाग भी हैं। आप किसका अपॉइंटमेंट बुक करना चाहेंगे?"
                        if language == "hi"
                        else f"In our {current_spec} department, {doc_list} are available. We also have specialists in {specs_disp}. Whose appointment would you like to book?"
                    )
                else:
                    reply_txt = (
                        f"हमारे {current_spec} विभाग में {doc_list} उपलब्ध हैं। आप किसका अपॉइंटमेंट बुक करना चाहेंगे?"
                        if language == "hi"
                        else f"In our {current_spec} department, {doc_list} are available. Whose appointment would you like to book?"
                    )
                session.slots.specialty_name = current_spec
            else:
                # No specific specialty or no remaining doctors in that specialty
                if current_spec and current_spec not in session.rejected_specialties:
                    session.rejected_specialties.append(current_spec)
                top_specs = await get_top_active_specialties(db, limit=5, exclude_names=session.rejected_specialties)
                specs_disp = format_specialties_list(top_specs, language)
                if current_spec:
                    reply_txt = (
                        f"हमारे पास {current_spec} में अन्य डॉक्टर उपलब्ध नहीं हैं। हमारे पास {specs_disp} विभाग उपलब्ध हैं। आप किस स्पेशलिस्ट को दिखाना चाहेंगे?"
                        if language == "hi"
                        else f"We do not have other doctors available in {current_spec} today. We have specialists in {specs_disp}. Which department or specialist would you prefer?"
                    )
                else:
                    reply_txt = (
                        f"हमारे क्लिनिक में {specs_disp} विभाग उपलब्ध हैं। आप किस स्पेशलिस्ट को दिखाना चाहेंगे?"
                        if language == "hi"
                        else f"At our clinic, we have specialists available in {specs_disp}. Which department or specialist would you prefer?"
                    )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # Check 6: Caller asked for a specific named doctor that is NOT on staff (e.g. 'kya dr ramesh gupta available hai')
        NON_NAME_WORDS = {
            "chahiye", "चाहिए", "chaiye", "chayiye", "dikhana", "दिखाना", "dekhna", "देखना", "dikhao",
            "milna", "मिलना", "milenge", "मिलेंगे", "available", "hai", "hain", "hoga", "hogi",
            "batao", "बताओ", "bataiye", "बताइए", "kaun", "कौन", "kaunse", "कौनसे", "which",
            "general", "जनरल", "physician", "फिजिशियन", "specialist", "स्पेशलिस्ट", "bhi", "bhai", "भाई",
            "wala", "wali", "wale", "karo", "karna", "krna", "nahi", "nahin", "nhi", "change", "dusra", "दूसरा",
            "appointment", "अपॉइंटमेंट", "booking", "बुकिंग", "consultation", "परामर्श", "visit", "checkup",
            "fees", "फीस", "timing", "timings", "samay", "समय", "slot", "slots", "स्लॉट", "chamber", "room",
            "madam", "मैडम", "sahab", "साहब", "sir", "सर", "please", "kripya", "female", "male", "lady", "mahila"
        }
        doctor_name_match = re.search(r"\b(?:dr\.?|doctor|डॉ\.?|डॉक्टर)\s+([a-z\u0900-\u097F]+)", user_lower)
        followed_word = doctor_name_match.group(1).lower() if doctor_name_match else ""
        is_unknown_doctor = (
            bool(doctor_name_match)
            and (followed_word not in NON_NAME_WORDS)
            and (len(followed_word) >= 3)
            and not mentioned_doc
            and not any(w in user_lower for w in ["general", "जनरल", "physician", "specialist", "विभाग", "department", "female", "lady", "mahila", "appointment", "booking"])
        )
        if is_unknown_doctor:
            top_specs = await get_top_active_specialties(db, limit=4, exclude_names=session.rejected_specialties)
            specs_disp = format_specialties_list(top_specs, language)
            reply_txt = (
                f"क्षमा करें, यह डॉक्टर हमारे क्लिनिक में नहीं हैं। हमारे पास {specs_disp} आदि विभाग उपलब्ध हैं। आप किस स्पेशलिस्ट को दिखाना चाहते हैं?"
                if language == "hi"
                else f"I apologize, that doctor is not on staff at City MultiCare Clinic. We have specialists in {specs_disp}, and other departments. Whom would you like to see?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # Check 7: Dynamic specialty/department inquiry or out-of-scope triage (e.g. 'kidney specialist', 'cancer specialist', 'heart specialist')
        # Evaluated dynamically via route_concern using PostgreSQL active specialties + LLM triage
        is_spec_or_dept_query = (
            intent == DialogueIntent.DEPARTMENT_REQUEST
            or any(w in user_lower for w in ["specialist", "department", "विभाग", "स्पेशलिस्ट"])
        )
        if is_spec_or_dept_query:
            route_info = await route_concern(
                db=db,
                concern_text=user_text,
                language=language,
                exclude_specialties=session.rejected_specialties,
            )
            if route_info.get("is_out_of_scope"):
                req_name = route_info.get("required_specialty", "Specialist")
                gm_docs = await get_doctors_by_specialty(db, "General Medicine", exclude_doctor_names=session.rejected_doctors)
                gm_list = format_doctors_list(gm_docs, language)
                reply_txt = (
                    f"सिटी मल्टीकेयर क्लिनिक में समर्पित {req_name} विभाग उपलब्ध नहीं है। हालांकि, हमारे जनरल मेडिसिन डॉक्टर्स ({gm_list}) प्राथमिक जांच और परामर्श कर सकते हैं। क्या आप जनरल फिजिशियन से परामर्श लेना चाहेंगे?"
                    if language == "hi"
                    else f"City MultiCare Clinic does not have a dedicated {req_name} department. However, our General Medicine physicians ({gm_list}) can provide initial medical evaluation and referral. Would you like to consult one of our General Physicians?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="out_of_scope_triage",
                    action_data={"required_specialty": req_name}
                )
            elif route_info.get("specialty_name"):
                new_spec = route_info["specialty_name"]
                doc_name, spec_name, room_no = await _get_doctor_for_specialty(
                    db, new_spec, language,
                    exclude_doctor_names=session.rejected_doctors,
                    exclude_specialties=session.rejected_specialties,
                )
                session.slots.specialty_name = spec_name
                session.slots.doctor_name = doc_name
                session.slots.room_number = room_no
                reply_txt = (
                    f"हमारे {spec_name} विभाग में {doc_name} ({room_no}) हैं। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                    if language == "hi"
                    else f"In our {spec_name} department, we have {doc_name} ({room_no}). Would you like me to check available slots?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="doctor_suggested",
                    action_data={"doctor": doc_name, "specialty": spec_name}
                )

        # Check 8: Clarification question about doctor ('kiska slot koi doctor to btao', 'doctor kaun hai')
        is_doctor_question = intent == DialogueIntent.DOCTOR_CLARIFICATION or any(
            p in user_lower for p in [
                "kiska slot", "koi doctor to btao", "doctor to batao", "doctor kaun", "kaun sa doctor",
                "kaun se doctor", "which doctor", "whose slot", "who is the doctor", "doctor name", "doctor ka naam"
            ]
        )
        if is_doctor_question:
            doc_disp = session.slots.doctor_name
            spec_disp = session.slots.specialty_name
            room_disp = session.slots.room_number
            if not doc_disp:
                doc_disp, spec_disp, room_disp = await _get_doctor_for_specialty(
                    db, spec_disp, language,
                    exclude_doctor_names=session.rejected_doctors,
                    exclude_specialties=session.rejected_specialties,
                )
                session.slots.doctor_name = doc_disp
                session.slots.specialty_name = spec_disp
                session.slots.room_number = room_disp
            reply_txt = (
                f"यह हमारे {spec_disp} स्पेशलिस्ट {doc_disp} ({room_disp}) हैं। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                if language == "hi"
                else f"This is our {spec_disp} specialist {doc_disp} in {room_disp}. Would you like me to check available slots?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # Check 9: Did user provide a NEW or SWITCHED symptom/department? (e.g. 'mujhe high bp h', 'sir me dard hai')
        has_new_symptom = (intent in (DialogueIntent.SYMPTOM_COMPLAINT, DialogueIntent.DEPARTMENT_REQUEST)) or (
            has_symptom_kw
            and not (
                is_explicit_confirmation
                or (intent == DialogueIntent.AFFIRMATION and len(user_words) <= 2)
            )
        )

        if has_new_symptom:
            route_info = await route_concern(
                db=db,
                concern_text=user_text,
                language=language,
                exclude_specialties=session.rejected_specialties,
            )
            spec_name = route_info.get("specialty_name")
            clean_sym = route_info.get("clean_symptom_hi" if language == "hi" else "clean_symptom")

            if spec_name:
                doc_name, spec_name, room_no = await _get_doctor_for_specialty(
                    db, spec_name, language,
                    exclude_doctor_names=session.rejected_doctors,
                    exclude_specialties=session.rejected_specialties,
                )
                session.stated_symptoms = clean_sym or user_text
                session.slots.symptoms = clean_sym or spec_name
                session.slots.specialty_name = spec_name
                session.slots.doctor_name = doc_name
                session.slots.room_number = room_no

                if clean_sym:
                    clean_sym_disp = clean_sym.replace("_", " ")
                    reply_txt = (
                        f"{clean_sym_disp} के लिए हमारे {spec_name} स्पेशलिस्ट {doc_name} बेस्ट हैं ({room_no})। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                        if language == "hi"
                        else f"For {clean_sym_disp}, {doc_name} is our best {spec_name} specialist ({room_no}). Would you like me to check available slots?"
                    )
                else:
                    reply_txt = (
                        f"हमारे {spec_name} विभाग में {doc_name} ({room_no}) हैं। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                        if language == "hi"
                        else f"In our {spec_name} department, we have {doc_name} ({room_no}). Would you like me to check available slots?"
                    )

                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="doctor_suggested",
                    action_data={"doctor": doc_name, "specialty": spec_name}
                )


        # Check 11: Fallback clarification
        if is_discourse_starter:
            reply_txt = (
                "कृपया बताइये, आप किस समस्या या लक्षण के लिए डॉक्टर को दिखाना चाहते हैं?"
                if language == "hi"
                else "Please go ahead, what symptoms or health concern are you experiencing?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        doc_disp = session.slots.doctor_name
        spec_disp = session.slots.specialty_name
        if not doc_disp:
            doc_disp, spec_disp, room_disp = await _get_doctor_for_specialty(
                db, spec_disp, language,
                exclude_doctor_names=session.rejected_doctors,
                exclude_specialties=session.rejected_specialties,
            )
            session.slots.doctor_name = doc_disp
            session.slots.specialty_name = spec_disp
            session.slots.room_number = room_disp

        if is_interrogative_question(user_text):
            system_prompt = get_sub_prompt_for_state(session)
            llm_history = session.messages[-10:]
            llm_messages = [{"role": "system", "content": system_prompt}] + llm_history + [{"role": "user", "content": user_text}]
            llm_reply = await mistral_client.chat_completion(
                messages=llm_messages,
                max_tokens=150,
                temperature=0.2,
            )
            if not llm_reply:
                llm_reply = _build_state_reanchor(session, language)
            llm_reply = re.sub(r'\bchahengi\b', 'chahenge', llm_reply, flags=re.IGNORECASE)
            llm_reply = re.sub(r'\bsakti hain\b', 'sakte hain', llm_reply, flags=re.IGNORECASE)
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": llm_reply})
            return await _format_step_response(llm_reply, language, session.current_state)

        reply_txt = (
            f"क्या आप {doc_disp} के लिए उपलब्ध स्लॉट देखना चाहेंगे, या किसी अन्य विभाग के बारे में जानना चाहते हैं?"
            if language == "hi"
            else f"Would you like to check available slots for {doc_disp}, or would you prefer a different department?"
        )
        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(reply_txt, language, session.current_state)

    # ─────────────────────────────────────────────────────────
    # STATE: SLOT_DISCOVERY
    # ─────────────────────────────────────────────────────────
    elif state == DialogueState.SLOT_DISCOVERY:
        # Check A: Caller asks about another specific doctor (e.g. 'dr alok mishra available hai')
        mentioned_doc = await find_mentioned_doctor(db, user_text)
        if mentioned_doc and intent != DialogueIntent.OUT_OF_SCOPE_MODALITY:
            doc, spec = mentioned_doc
            doc_disp = format_doctor_display(doc, language)
            session.slots.doctor_name = doc_disp
            session.slots.specialty_name = spec.name
            session.slots.room_number = doc.room_number

            today_ist = get_current_ist_date()
            temporal = ground_temporal_phrase(user_text)
            target_d = temporal.target_date if temporal else (session.slots.selected_date or today_ist)
            day_lbl = temporal.day_label_hi if (temporal and language == "hi") else (
                temporal.day_label_en if temporal else (session.slots.day_label or ("आज" if language == "hi" else "Today"))
            )

            slot_res = await format_doctor_available_slots(
                db=db,
                doctor_id=doc.id,
                doctor_name_disp=doc_disp,
                target_date=target_d,
                day_label=day_lbl,
                language=language,
            )

            reply_txt = slot_res["reply_text"]
            session.slots.selected_date = slot_res["target_date"]
            session.slots.day_label = slot_res["day_label"]
            if slot_res.get("primary_slot"):
                session.slots.time_slot = slot_res["primary_slot"]["time_short"]
                session.slots.slot_id = slot_res["primary_slot"]["slot_id"]

            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="suggest_slots",
                action_data={"doctor": doc_disp, "room": doc.room_number, "time": session.slots.time_slot, "date": str(target_d)}
            )

        # Check B: Caller asks for other doctors in department ('or koi doctor', 'different doctor', 'any other doctor')
        if intent == DialogueIntent.DOCTOR_INQUIRY or any(
            p in user_lower for p in ["or koi doctor", "aur koi doctor", "different doctor", "dusra doctor", "knse doctor", "kaun se doctor", "any other doctor", "another doctor", "other doctor"]
        ):
            current_spec = session.slots.specialty_name or "General Medicine"
            if session.slots.doctor_name and session.slots.doctor_name not in session.rejected_doctors:
                session.rejected_doctors.append(session.slots.doctor_name)

            docs = await get_doctors_by_specialty(db, current_spec, exclude_doctor_names=session.rejected_doctors)
            if docs:
                doc_list = format_doctors_list(docs, language)
                reply_txt = (
                    f"हमारे पास {current_spec} में {doc_list} उपलब्ध हैं। आप किसका स्लॉट देखना चाहेंगे?"
                    if language == "hi"
                    else f"In {current_spec} we have {doc_list}. Whose slots would you like to see?"
                )
            else:
                top_specs = await get_top_active_specialties(db, limit=4, exclude_names=session.rejected_specialties + [current_spec])
                specs_disp = format_specialties_list(top_specs, language)
                reply_txt = (
                    f"हमारे पास {current_spec} में अन्य डॉक्टर उपलब्ध नहीं हैं। हमारे पास {specs_disp} विभाग उपलब्ध हैं। आप किस स्पेशलिस्ट को दिखाना चाहेंगे?"
                    if language == "hi"
                    else f"We do not have other doctors available in {current_spec} today. We have specialists in {specs_disp}. Which department or specialist would you prefer?"
                )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # Check 1: User rejects doctor ('mujhe ye doctor nhi chayiye')
        if intent == DialogueIntent.REJECTION_DOCTOR or any(
            p in user_lower for p in ["ye doctor nahi", "doctor nahi", "general doctor nahi", "dusra doctor", "koi aur doctor", "not this doctor", "dont want"]
        ):
            if session.slots.doctor_name and session.slots.doctor_name not in session.rejected_doctors:
                session.rejected_doctors.append(session.slots.doctor_name)
            if ("general" in user_lower or "physician" in user_lower) and "General Medicine" not in session.rejected_specialties:
                session.rejected_specialties.append("General Medicine")
            top_specs = await get_top_active_specialties(db, limit=4, exclude_names=session.rejected_specialties)
            specs_disp = format_specialties_list(top_specs, language)
            reply_txt = (
                f"जी कोई बात नहीं! क्या आप किसी अन्य डॉक्टर या स्पेशलिस्ट (जैसे {specs_disp}) से परामर्श करना चाहेंगे?"
                if language == "hi"
                else f"No problem at all! Would you prefer a different doctor or another specialty such as {specs_disp}?"
            )
            session.current_state = DialogueState.SYMPTOM_ROUTING
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="doctor_rejection_handled"
            )

        # Check 1B: User refused/canceled booking ('mujhe nahin karna', 'nahi chahiye', 'cancel', 'mujhe nhi dikana')
        if is_neg or intent == DialogueIntent.REJECTION_BOOKING:
            reply_txt = (
                "ठीक है, हमने कोई स्लॉट बुक नहीं किया है। क्या मैं आपकी किसी अन्य चीज़ में सहायता कर सकती हूँ?"
                if language == "hi"
                else "Understood, I will not book an appointment. How else may I assist you today?"
            )
            session.current_state = DialogueState.GREETING
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="booking_declined"
            )

        # Check 2: Clarification question about doctor (e.g. 'kiska slot koi doctor to btao', 'kaun sa doctor')
        is_doctor_question = intent == DialogueIntent.DOCTOR_CLARIFICATION or any(
            p in user_lower for p in [
                "kiska slot", "koi doctor to btao", "doctor to batao", "doctor kaun", "kaun sa doctor",
                "kaun se doctor", "which doctor", "whose slot", "who is the doctor", "doctor name", "doctor ka naam"
            ]
        )
        if is_doctor_question:
            doc_disp = session.slots.doctor_name or ("डॉ. राजेश वर्मा" if language == "hi" else "Dr. Rajesh Verma")
            spec_disp = session.slots.specialty_name or "General Medicine"
            room_disp = session.slots.room_number or "Room 101"
            time_disp = session.slots.time_slot or ("उपलब्ध समय" if language == "hi" else "an available time")
            day_disp = session.slots.day_label or ("आज" if language == "hi" else "Today")
            reply_txt = (
                f"यह स्लॉट हमारे {spec_disp} स्पेशलिस्ट {doc_disp} ({room_disp}) के लिए है। {day_disp} {time_disp} पर स्लॉट उपलब्ध है। क्या मैं आपके लिए यह समय बुक करूँ?"
                if language == "hi"
                else f"This slot is for our {spec_disp} specialist {doc_disp} in {room_disp}. The slot is available {day_disp} at {time_disp}. Would you like me to hold this slot for you?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # Check 3: Check for general FAQ topic via Semantic Cache (e.g. fees, timings)
        faq_topic = semantic_cache.match_faq_topic(user_text)
        if faq_topic and not any(w in user_lower for w in ["book", "hold", "reserve", "yahi kar"]):
            faq_ans = await semantic_cache.get_cached_response(faq_topic, language)
            if faq_ans:
                reanchor = _build_state_reanchor(session, language)
                reply_txt = f"{faq_ans} {reanchor}"
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(reply_txt, language, session.current_state)

        # Check 3C: Dynamic Slot Exploration (Caller asks for other slots, all slots, different dates like 'parso', or time options)
        temporal_match = ground_temporal_phrase(user_text)
        has_specific_time = bool(temporal_match and temporal_match.time_str)
        is_asking_all_or_other_slots = any(
            p in user_lower for p in [
                "aur koi", "or koi", "aur kuch", "dusra", "doosra", "saare", "sare", "sab", "all slot", "other slot",
                "different slot", "morning", "evening", "subah", "sham", "dopahar", "dikhao", "batao",
                "stoll", "stall", "laut", "lout", "stalls", "slots", "time", "samay", "kya time", "kitne baje",
                "or kuch", "koi or", "koi aur", "any slot", "available hai", "kab mil", "kab baithte",
                "और कोई", "और कुछ", "दूसरा", "सारे", "सभी", "अन्य", "दिखाओ", "बताओ", "सुबह", "शाम", "दोपहर", "कितने बजे", "कब", "समय", "स्टॉल", "स्लॉट", "लौट", "लॉर्ड"
            ]
        )
        is_asking_all = any(
            p in user_lower for p in ["saare", "sare", "all", "sab", "सारे", "सभी", "sabhi"]
        )
        is_explicit_confirmation = any(
            p in user_lower for p in [
                "kar do", "kardo", "book", "hold", "reserve", "confirm", "chalega", "yahi theek", "yahi kar do",
                "book kar do", "haan book", "yes book"
            ]
        )
        is_selecting_specific_slot = has_specific_time and not any(
            p in user_lower for p in ["dikhao", "batao", "show", "available", "list", "all", "sab", "sare", "tell", "kya"]
        )

        if (temporal_match or is_asking_all_or_other_slots) and not is_explicit_confirmation and not is_selecting_specific_slot:
            today_ist = get_current_ist_date()
            target_d = temporal_match.target_date if temporal_match else (session.slots.selected_date or today_ist)
            day_lbl = temporal_match.day_label_hi if (temporal_match and language == "hi") else (
                temporal_match.day_label_en if temporal_match else (session.slots.day_label or ("आज" if language == "hi" else "Today"))
            )

            # Find active doctor
            target_doc = None
            if session.slots.doctor_name:
                doc_lookup = await search_doctor_by_name(db, session.slots.doctor_name)
                if doc_lookup:
                    target_doc, _ = doc_lookup
            if not target_doc:
                spec_name = session.slots.specialty_name or "General Medicine"
                docs_in_spec = await get_doctors_by_specialty(db, spec_name, exclude_doctor_names=session.rejected_doctors)
                if docs_in_spec:
                    target_doc = docs_in_spec[0][0]

            if target_doc:
                doc_disp = format_doctor_display(target_doc, language)
                slot_res = await format_doctor_available_slots(
                    db=db,
                    doctor_id=target_doc.id,
                    doctor_name_disp=doc_disp,
                    target_date=target_d,
                    day_label=day_lbl,
                    language=language,
                    show_all=is_asking_all,
                )
                session.slots.doctor_name = doc_disp
                session.slots.room_number = target_doc.room_number
                session.slots.selected_date = slot_res["target_date"]
                session.slots.day_label = slot_res["day_label"]
                if slot_res.get("primary_slot"):
                    session.slots.time_slot = slot_res["primary_slot"]["time_short"]
                    session.slots.slot_id = slot_res["primary_slot"]["slot_id"]

                reply_txt = slot_res["reply_text"]
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="suggest_slots",
                    action_data={"doctor": doc_disp, "room": target_doc.room_number, "time": session.slots.time_slot, "date": str(target_d)}
                )

        # Check 3D: Caller states a new symptom or requests a different department
        has_symptom_in_slots = (
            intent in (DialogueIntent.SYMPTOM_COMPLAINT, DialogueIntent.DEPARTMENT_REQUEST)
            or any(
                re.search(rf"\b{re.escape(w)}\b", user_lower) for w in [
                    "cold", "sardi", "cough", "khasi", "fever", "bukhar", "high bp", "bp", "blood pressure",
                    "hypertension", "dard", "pain", "chhati", "chest", "skin", "rash", "kan", "ear",
                    "gala", "throat", "eye", "aankh", "cardio", "ortho", "heart", "headache", "pet", "stomach"
                ]
            )
            or any(re.search(rf"\b{re.escape(kw)}\b", user_lower, re.IGNORECASE) for dept, kws in DEPARTMENT_KEYWORDS.items() for kw in kws)
        ) and not (
            is_explicit_confirmation
            or (intent == DialogueIntent.AFFIRMATION and len(user_lower.split()) <= 2)
        )
        if has_symptom_in_slots:
            route_info = await route_concern(
                db=db,
                concern_text=user_text,
                language=language,
                exclude_specialties=session.rejected_specialties,
            )
            spec_name = route_info.get("specialty_name") or "General Medicine"
            clean_sym = route_info.get("clean_symptom_hi" if language == "hi" else "clean_symptom")
            doc_name, spec_name, room_no = await _get_doctor_for_specialty(
                db, spec_name, language,
                exclude_doctor_names=session.rejected_doctors,
                exclude_specialties=session.rejected_specialties,
            )
            session.stated_symptoms = clean_sym or user_text
            session.slots.symptoms = clean_sym or spec_name
            session.slots.specialty_name = spec_name
            session.slots.doctor_name = doc_name
            session.slots.room_number = room_no
            session.slots.slot_id = None
            session.slots.time_slot = None
            session.current_state = DialogueState.SYMPTOM_ROUTING

            if clean_sym:
                clean_sym_disp = clean_sym.replace("_", " ")
                reply_txt = (
                    f"{clean_sym_disp} के लिए हमारे {spec_name} स्पेशलिस्ट {doc_name} ({room_no}) उपलब्ध हैं। क्या मैं आपके लिए स्लॉट चेक करूँ?"
                    if language == "hi"
                    else f"For {clean_sym_disp}, {doc_name} is our best {spec_name} specialist ({room_no}). Would you like me to check available slots?"
                )
            else:
                reply_txt = (
                    f"हमारे {spec_name} विभाग में {doc_name} ({room_no}) हैं। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                    if language == "hi"
                    else f"In our {spec_name} department, we have {doc_name} ({room_no}). Would you like me to check available slots?"
                )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="doctor_suggested",
                action_data={"doctor": doc_name, "specialty": spec_name}
            )

        # Check 4: User selects a slot or affirms booking
        has_slot_inquiry = any(
            w in user_lower for w in [
                "slot", "slots", "stalls", "stoll", "stall", "time", "samay", "available",
                "dikhao", "batao", "स्लॉट", "स्टॉल", "समय", "उपलब्ध", "दिखाओ", "बताओ", "book", "hold", "reserve"
            ]
        )
        is_discourse_starter = bool(
            re.match(
                r"^(?:ok|okay|theek\s+hai|yes|haan|han)\s+(?:i\s+have|i\s+am|i\s+want|i\s+need|i\s+would|actually|mera|meri|mere|mujhe|humko|we\s+have|who|which|where|kya|kaun|kab)\b",
                user_lower
            )
        ) and not has_slot_inquiry
        user_words = set(re.findall(r"\b\w+\b", user_lower))
        has_affirmation_word = bool(user_words.intersection({"haan", "han", "yes", "theek", "ok", "okay", "chalega", "sure", "done", "perfect"}))
        has_offered_doctor = bool(session.slots.doctor_name)

        is_slot_selection = (
            (
                (intent == DialogueIntent.AFFIRMATION or is_explicit_confirmation or has_affirmation_word)
                and not is_discourse_starter
            )
            or bool(temporal_match and temporal_match.time_str)
        ) and has_offered_doctor

        if not is_slot_selection:
            if is_discourse_starter:
                reply_txt = (
                    "कृपया बताइये, आप किस समस्या या लक्षण के लिए डॉक्टर को दिखाना चाहते हैं?"
                    if language == "hi"
                    else "Please go ahead, what symptoms or health concern are you experiencing?"
                )
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(reply_txt, language, session.current_state)

            if is_interrogative_question(user_text):
                system_prompt = get_sub_prompt_for_state(session)
                llm_history = session.messages[-10:]
                llm_messages = [{"role": "system", "content": system_prompt}] + llm_history + [{"role": "user", "content": user_text}]
                llm_reply = await mistral_client.chat_completion(
                    messages=llm_messages,
                    max_tokens=150,
                    temperature=0.2,
                )
                if not llm_reply:
                    llm_reply = _build_state_reanchor(session, language)
                llm_reply = re.sub(r'\bchahengi\b', 'chahenge', llm_reply, flags=re.IGNORECASE)
                llm_reply = re.sub(r'\bsakti hain\b', 'sakte hain', llm_reply, flags=re.IGNORECASE)
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": llm_reply})
                return await _format_step_response(llm_reply, language, session.current_state)

            session.reprompt_count += 1
            if session.reprompt_count >= 3:
                reply_txt = (
                    "यदि आपको समय चुनने में कोई असुविधा हो रही है, तो क्या मैं आपकी कॉल रिसेप्शन डेस्क को ट्रांसफर कर दूँ?"
                    if language == "hi"
                    else "If you are having any difficulty selecting a slot, would you like me to connect you directly with our front desk reception staff?"
                )
                session.reprompt_count = 0
            else:
                time_disp = session.slots.time_slot or ("उपलब्ध समय" if language == "hi" else "an available time")
                day_disp = session.slots.day_label or ("आज या कल" if language == "hi" else "today or tomorrow")
                reply_txt = (
                    f"कृपया बताइये, क्या आप {day_disp} {time_disp} का स्लॉट बुक करना चाहते हैं, या कोई अन्य दिन अथवा समय देखना चाहेंगे?"
                    if language == "hi"
                    else f"Please let me know if you would like to book the slot on {day_disp} at {time_disp}, or if you would prefer another day or time."
                )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        session.reprompt_count = 0

        today_ist = get_current_ist_date()
        if temporal_match:
            if temporal_match.target_date:
                if temporal_match.target_date != session.slots.selected_date and not temporal_match.time_str:
                    session.slots.time_slot = None
                session.slots.selected_date = temporal_match.target_date
            if temporal_match.time_str:
                session.slots.time_slot = temporal_match.time_str
            if language == "hi" and temporal_match.day_label_hi:
                session.slots.day_label = temporal_match.day_label_hi
            elif language == "en" and temporal_match.day_label_en:
                session.slots.day_label = temporal_match.day_label_en

        target_d = session.slots.selected_date or (today_ist + timedelta(days=1))
        session.slots.selected_date = target_d
        if not session.slots.day_label:
            session.slots.day_label = "Kal" if target_d == today_ist + timedelta(days=1) else "Aaj"

        # Find or create a matching slot hold in database for the active doctor
        try:
            target_doc_id = None
            if session.slots.doctor_name:
                doc_lookup = await search_doctor_by_name(db, session.slots.doctor_name)
                if doc_lookup:
                    target_doc_id = doc_lookup[0].id

            if not target_doc_id:
                spec_name = session.slots.specialty_name or "General Medicine"
                docs_in_spec = await get_doctors_by_specialty(db, spec_name, exclude_doctor_names=session.rejected_doctors)
                if docs_in_spec:
                    target_doc_id = docs_in_spec[0][0].id
                    if not session.slots.doctor_name:
                        session.slots.doctor_name = docs_in_spec[0][0].full_name

            matched_slot = None
            slots_list = await get_available_slots(db=db, doctor_id=target_doc_id, from_date=target_d, to_date=target_d, limit=60)
            if slots_list:
                if session.slots.time_slot:
                    matched_slot = find_best_matching_slot(slots_list, session.slots.time_slot)
                else:
                    matched_slot = slots_list[0]

            if matched_slot:
                slot_id_val = matched_slot.get("slot_id") or matched_slot.get("id") if isinstance(matched_slot, dict) else str(matched_slot.id)
                session.slots.slot_id = str(slot_id_val)
                session.slots.time_slot = matched_slot.get("time_short", session.slots.time_slot)
                session.slots.doctor_name = matched_slot.get("doctor_name", session.slots.doctor_name or "Dr. Rajesh Verma") if isinstance(matched_slot, dict) else matched_slot.doctor_name
                session.slots.room_number = (matched_slot.get("room_number") if isinstance(matched_slot, dict) else matched_slot.room_number) or session.slots.room_number or "Room 101"
                try:
                    slot_uuid = uuid.UUID(session.slots.slot_id)
                    call_uuid = _get_call_session_uuid(session_id)
                    await hold_slot(db=db, slot_id=slot_uuid, call_session_id=call_uuid)
                except Exception as hold_err:
                    log.warning("dialogue.hold_failed", error=str(hold_err))

                reply_txt = (
                    "जी, मैं आपके लिए स्लॉट होल्ड कर रही हूँ। कृपया अपना पूरा नाम और उम्र बताइये।"
                    if language == "hi"
                    else "I am holding this slot for you. Could you please share your full name and age?"
                )
                session.current_state = DialogueState.PATIENT_REGISTRATION
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(
                    reply_txt, language, session.current_state, action="slot_held",
                    action_data={"date": str(target_d), "time": session.slots.time_slot}
                )
            else:
                # Requested time is NOT available. Do NOT silently fall back to random slot.
                doc_disp = session.slots.doctor_name or "the doctor"
                day_disp = session.slots.day_label or ("आज" if language == "hi" else "Today")
                requested_disp = session.slots.time_slot or "that time"
                avail_disp = ", ".join(s.get("time_short", "") for s in (slots_list or [])[:3])
                if avail_disp:
                    reply_txt = (
                        f"{doc_disp} के पास {day_disp} {requested_disp} पर स्लॉट उपलब्ध नहीं है। उपलब्ध समय {avail_disp} हैं। आप कौन सा समय पसंद करेंगे?"
                        if language == "hi"
                        else f"{doc_disp} does not have a slot available at {requested_disp} on {day_disp}. Available slots are at {avail_disp}. Which time would you prefer?"
                    )
                else:
                    reply_txt = (
                        f"क्षमा कीजिये, {doc_disp} के पास {day_disp} कोई अन्य स्लॉट उपलब्ध नहीं है। क्या आप कल या किसी अन्य दिन देखना चाहेंगे?"
                        if language == "hi"
                        else f"I apologize, no other slots are available with {doc_disp} on {day_disp}. Would you like to check tomorrow or another day?"
                    )
                session.slots.time_slot = None
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": reply_txt})
                return await _format_step_response(reply_txt, language, session.current_state)
        except Exception as e:
            log.warning("dialogue.slot_lookup_failed", error=str(e))

        reply_txt = (
            "जी, मैं आपके लिए स्लॉट होल्ड कर रही हूँ। कृपया अपना पूरा नाम और उम्र बताइये।"
            if language == "hi"
            else "I am holding this slot for you. Could you please share your full name and age?"
        )
        session.current_state = DialogueState.PATIENT_REGISTRATION
        session.messages.append({"role": "user", "content": user_text})
        session.messages.append({"role": "assistant", "content": reply_txt})
        return await _format_step_response(
            reply_txt, language, session.current_state, action="slot_held",
            action_data={"date": str(target_d), "time": session.slots.time_slot}
        )

    # ─────────────────────────────────────────────────────────
    # STATE: PATIENT_REGISTRATION & SLOT_HOLD_RESERVED
    # ─────────────────────────────────────────────────────────
    elif state in (DialogueState.SLOT_HOLD_RESERVED, DialogueState.PATIENT_REGISTRATION):
        # Check if caller refuses or cancels details (e.g. 'hi Nahin', 'nahi karna', 'cancel', 'nahi', "no I don't want to")
        if is_neg:
            if session.slots.slot_id and db:
                try:
                    await release_hold(db=db, slot_id=uuid.UUID(session.slots.slot_id))
                except Exception as rel_err:
                    log.warning("dialogue.release_hold_failed", error=str(rel_err))
            session.slots.slot_id = None
            session.slots.name = None
            session.slots.age = None
            session.slots.time_slot = None
            session.slots.selected_date = None
            session.slots.day_label = None
            session.current_state = DialogueState.GREETING
            reply_txt = (
                "कोई बात नहीं जी, स्लॉट कैंसिल कर दिया गया है। क्या मैं आपकी किसी अन्य चीज़ में मदद कर सकती हूँ?"
                if language == "hi"
                else "No problem at all, the slot has been released. How else may I assist you today?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="hold_released"
            )

        # Check if caller disputes the held slot ('per maine to confirmation diya hi nahi', 'wrong slot', 'apne aap se kaise')
        is_slot_dispute = (
            intent == DialogueIntent.SLOT_DISPUTE
            or any(re.search(pat, user_lower, re.IGNORECASE) for pat in SLOT_DISPUTE_PATTERNS)
            or any(
                w in user_lower for w in [
                    "confirmation diya hi nahin", "confirmation nahi diya",
                    "apne aap se kaise", "maine ye slot nahi", "maine 12:30 nahi",
                    "wrong slot", "wrong time", "didn't confirm", "did not confirm",
                    "didn't choose", "did not choose", "maine kab bola"
                ]
            )
        )
        if is_slot_dispute:
            if session.slots.slot_id and db:
                try:
                    await release_hold(db=db, slot_id=uuid.UUID(session.slots.slot_id))
                except Exception as rel_err:
                    log.warning("dialogue.release_hold_failed", error=str(rel_err))
            session.slots.slot_id = None
            session.slots.time_slot = None
            session.slots.name = None
            session.slots.age = None
            session.current_state = DialogueState.SLOT_DISCOVERY

            # Check if caller also stated a preferred time in this dispute turn
            disp_temporal = ground_temporal_phrase(user_text)
            if disp_temporal and disp_temporal.time_str:
                session.slots.time_slot = disp_temporal.time_str
                if disp_temporal.target_date:
                    session.slots.selected_date = disp_temporal.target_date

            reply_txt = (
                "माफ़ कीजियेगा, मैंने गलत स्लॉट समझ लिया था। मैंने वह स्लॉट हटा दिया है। आप किस समय पर अपॉइंटमेंट लेना पसंद करेंगे?"
                if language == "hi"
                else "I apologize for the misunderstanding, I have released that slot. Which time would you prefer for your appointment?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="slot_disputed_hold_released"
            )

        # Check if caller is stating or changing symptoms instead of providing patient details
        has_symptom_in_reg = (
            (intent in (DialogueIntent.SYMPTOM_COMPLAINT, DialogueIntent.DEPARTMENT_REQUEST))
            or any(
                re.search(rf"\b{re.escape(w)}\b", user_lower) for w in [
                    "cold", "sardi", "cough", "khasi", "fever", "bukhar", "high bp", "bp", "blood pressure",
                    "hypertension", "stress", "tension", "dard", "pain", "chhati", "chest", "skin", "rash", "kan", "ear",
                    "gala", "throat", "eye", "aankh", "cardio", "ortho", "heart", "headache", "pet", "stomach"
                ]
            )
            or any(re.search(rf"\b{re.escape(kw)}\b", user_lower, re.IGNORECASE) for dept, kws in DEPARTMENT_KEYWORDS.items() for kw in kws)
        ) and not (session.slots.name and session.slots.age)

        if has_symptom_in_reg:
            if session.slots.slot_id and db:
                try:
                    await release_hold(db=db, slot_id=uuid.UUID(session.slots.slot_id))
                except Exception as rel_err:
                    log.warning("dialogue.release_hold_failed", error=str(rel_err))
            session.slots.slot_id = None
            session.slots.time_slot = None
            session.slots.name = None
            session.slots.age = None

            route_info = await route_concern(
                db=db,
                concern_text=user_text,
                language=language,
                exclude_specialties=session.rejected_specialties,
            )
            spec_name = route_info.get("specialty_name") or "General Medicine"
            clean_sym = route_info.get("clean_symptom_hi" if language == "hi" else "clean_symptom")
            doc_name, spec_name, room_no = await _get_doctor_for_specialty(
                db, spec_name, language,
                exclude_doctor_names=session.rejected_doctors,
                exclude_specialties=session.rejected_specialties,
            )
            session.stated_symptoms = clean_sym or user_text
            session.slots.symptoms = clean_sym or spec_name
            session.slots.specialty_name = spec_name
            session.slots.doctor_name = doc_name
            session.slots.room_number = room_no
            session.current_state = DialogueState.SYMPTOM_ROUTING

            if clean_sym:
                clean_sym_disp = clean_sym.replace("_", " ")
                reply_txt = (
                    f"{clean_sym_disp} के लिए हमारे {spec_name} स्पेशलिस्ट {doc_name} ({room_no}) उपलब्ध हैं। क्या मैं आपके लिए स्लॉट चेक करूँ?"
                    if language == "hi"
                    else f"For {clean_sym_disp}, {doc_name} is our best {spec_name} specialist ({room_no}). Would you like me to check available slots?"
                )
            else:
                reply_txt = (
                    f"हमारे {spec_name} विभाग में {doc_name} ({room_no}) उपलब्ध हैं। क्या मैं आपके लिए स्लॉट चेक करूँ?"
                    if language == "hi"
                    else f"In our {spec_name} department, {doc_name} ({room_no}) is available. Would you like me to check available slots?"
                )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="doctor_suggested",
                action_data={"doctor": doc_name, "specialty": spec_name}
            )

        # Guard Check: Dynamic Contract Verification for Registration (Name, Age, Phone)
        has_name = bool(session.slots.name)
        has_age = bool(session.slots.age is not None and session.slots.age > 0)
        has_phone = bool(session.slots.phone)

        # Check if caller asked an interrogative side-question before all details are complete
        if is_interrogative_question(user_text) and not is_alphabet_recital_or_noise(user_text) and not (has_name and has_age and has_phone):
            system_prompt = get_sub_prompt_for_state(session)
            llm_history = session.messages[-10:]
            llm_messages = [{"role": "system", "content": system_prompt}] + llm_history + [{"role": "user", "content": user_text}]
            llm_reply = await mistral_client.chat_completion(
                messages=llm_messages,
                max_tokens=150,
                temperature=0.2,
            )
            if not llm_reply:
                llm_reply = _build_state_reanchor(session, language)
            llm_reply = re.sub(r'\bchahengi\b', 'chahenge', llm_reply, flags=re.IGNORECASE)
            llm_reply = re.sub(r'\bsakti hain\b', 'sakte hain', llm_reply, flags=re.IGNORECASE)
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": llm_reply})
            return await _format_step_response(llm_reply, language, session.current_state)

        # 1. Name is known, but Age is missing
        if has_name and not has_age:
            patient_disp_name = session.slots.name
            # If user said noise or alphabet letters when asked for age
            if is_alphabet_recital_or_noise(user_text) or (user_text and not any(p in user_text.lower() for p in ["and", "aur", "और", "naam", "name"])):
                reply_txt = (
                    f"{patient_disp_name} जी, कृपया अपनी उम्र (सालों में) बताइये ताकि हम आगे बढ़ सकें।"
                    if language == "hi"
                    else f"Thank you {patient_disp_name}! Could you please state your age in years?"
                )
            else:
                reply_txt = (
                    f"धन्यवाद {patient_disp_name} जी! कृपया अपनी उम्र भी बताइये।"
                    if language == "hi"
                    else f"Thank you {patient_disp_name}! Could you also please share your age?"
                )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # 2. Age is known, but Name is missing
        elif not has_name and has_age:
            reply_txt = (
                "धन्यवाद! कृपया अपना पूरा नाम बताइये ताकि मैं स्लॉट बुक कर सकूँ।"
                if language == "hi"
                else "Thank you! Could you please share your full name so I can book the slot for you?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # 3. Name and Age are both known, but Phone Number is missing
        elif has_name and has_age and not has_phone:
            patient_disp_name = session.slots.name
            # If caller just spoke non-digit text or noise when phone was expected
            if is_alphabet_recital_or_noise(user_text) or (user_text and not any(c.isdigit() for c in user_text) and not any(p in user_text.lower() for p in ["and", "aur", "age", "sal", "साल"])):
                reply_txt = (
                    f"मुझे मान्य 10 डिजिट मोबाइल नंबर नहीं मिला। {patient_disp_name} जी, कृपया अपना 10 डिजिट मोबाइल नंबर बताइये।"
                    if language == "hi"
                    else f"I didn't catch a valid 10-digit mobile number. {patient_disp_name}, could you please share your 10-digit mobile number?"
                )
            else:
                reply_txt = (
                    f"धन्यवाद {patient_disp_name} जी! क्या आप अपना 10 डिजिट मोबाइल नंबर बता सकते हैं?"
                    if language == "hi"
                    else f"Thank you {patient_disp_name}! Could you please share your 10-digit mobile number?"
                )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # 4. Name, Age, and Phone Number are ALL present -> Complete Real DB Booking
        elif has_name and has_age and has_phone:
            patient_disp_name = session.slots.name
            patient_phone = session.slots.phone
            p_age = session.slots.age

            ref_code = f"APT-{get_current_ist_date().strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"

            # Real database booking confirmation
            try:
                # Get or create patient record
                patient, _ = await get_or_create_patient(
                    db=db,
                    full_name=patient_disp_name,
                    phone=patient_phone,
                    preferred_lang=language,
                )
                if session.slots.slot_id:
                    from app.models.slot import AppointmentSlot
                    from app.models.doctor import Doctor

                    slot_uuid = uuid.UUID(session.slots.slot_id)
                    slot_obj = await db.get(AppointmentSlot, slot_uuid)
                    doc_uuid = slot_obj.doctor_id if slot_obj else uuid.UUID("11111111-1111-1111-1111-111111111101")
                    loc_uuid = slot_obj.location_id if slot_obj else uuid.UUID("33333333-3333-3333-3333-333333333301")
                    doc_obj = await db.get(Doctor, doc_uuid) if slot_obj else None
                    spec_uuid = doc_obj.specialty_id if doc_obj else None
                    call_uuid = _get_call_session_uuid(session_id)

                    appt = await confirm_booking(
                        db=db,
                        slot_id=slot_uuid,
                        patient_id=patient.id,
                        doctor_id=doc_uuid,
                        location_id=loc_uuid,
                        specialty_id=spec_uuid,
                        call_session_id=call_uuid,
                        stated_concern=f"Age: {p_age}" if p_age else "Voice booking",
                        idempotency_key=f"call_{session_id}_{session.slots.slot_id}",
                    )
                    if appt and appt.reference_code:
                        ref_code = appt.reference_code
            except Exception as book_err:
                log.warning("dialogue.booking_db_failed", error=str(book_err))

            session.slots.reference_code = ref_code
            session.is_booked = True
            session.current_state = DialogueState.BOOKING_CONFIRMED

            session.confirmed_appointments.append({
                "reference_code": ref_code,
                "doctor_name": session.slots.doctor_name,
                "specialty_name": session.slots.specialty_name,
                "room_number": session.slots.room_number,
                "time_slot": session.slots.time_slot,
                "selected_date": str(session.slots.selected_date),
                "patient_name": patient_disp_name,
                "patient_phone": patient_phone,
            })

            reply_txt = (
                f"{patient_disp_name} जी, आपका अपॉइंटमेंट कन्फर्म हो गया है। क्या आप क्लिनिक के फीस या टाइमिंग्स के बारे में जानना चाहेंगे?"
                if language == "hi"
                else f"{patient_disp_name}, your appointment is confirmed. Would you like to know about our clinic fees or timings?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="booking_confirmed",
                action_data={
                    "reference_code": ref_code,
                    "doctor": session.slots.doctor_name,
                    "patient_name": patient_disp_name,
                    "time": session.slots.time_slot,
                    "date": str(session.slots.selected_date),
                }
            )

        # 5. Neither Name nor Age is known yet
        else:
            reply_txt = (
                "कृपया अपना पूरा नाम और उम्र बताइये ताकि मैं स्लॉट बुक कर सकूँ।"
                if language == "hi"
                else "Could you please share your full name and age so I can book the slot for you?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

    # ─────────────────────────────────────────────────────────
    # STATE: BOOKING_CONFIRMED
    # ─────────────────────────────────────────────────────────
    elif state == DialogueState.BOOKING_CONFIRMED:
        # Check 0: Did caller decline to hear clinic info? ('Nahin', 'no', 'nahi chahiye', 'no thanks')
        if is_neg:
            session.current_state = DialogueState.CALL_CLOSING
            reply_txt = (
                "ठीक है जी। सिटी मल्टीकेयर क्लिनिक में कॉल करने के लिए धन्यवाद। आपका दिन शुभ हो!"
                if language == "hi"
                else "Thank you for calling City MultiCare Clinic. Have a wonderful day ahead!"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="end_call")

        # Check 1: Did user ask or agree to hear clinic info? ('han mujhe bataiye', 'fees kya hai', 'timing kya hai')
        wants_info = any(
            p in user_lower for p in [
                "han mujhe bataiye", "bataiye", "batao", "fees", "timing", "timings", "paisa", "rupaye",
                "fee", "charge", "yes tell me", "tell me", "sure"
            ]
        )
        if wants_info:
            cached_faq = await semantic_cache.get_cached_response("fees_and_timings", language)
            reply_txt = cached_faq or (
                "क्लिनिक सोमवार से शनिवार सुबह 8 बजे से रात 8 बजे तक खुला है। जनरल कंसल्टेशन की फीस 500 रुपये है।"
                if language == "hi"
                else "The clinic is open Monday to Saturday from 8 AM to 8 PM. General consultation fee is ₹500."
            )
            session.asked_clinic_info = True
            session.current_state = DialogueState.CLINIC_FAQ
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="clinic_info_shared")

        # Check 2: Did user ask about appointment status or confirmation? ('mera appointment book hai kya', 'kab aana hai')
        is_asking_status = any(
            p in user_lower for p in [
                "appointment", "book hai", "mera appointment", "kab ka hai", "kab aana",
                "timing kya", "status", "confirm hai", "doctor"
            ]
        )
        if is_asking_status:
            p_n = session.slots.name or "Patient"
            day_l = session.slots.day_label or "Kal"
            tm = session.slots.time_slot or "2:30 PM"
            doc = session.slots.doctor_name or "डॉ. राजेश वर्मा"
            rm = session.slots.room_number or "Room 101"
            reply_txt = (
                f"जी {p_n} जी, आपका अपॉइंटमेंट {day_l} को {tm} पर {doc} के साथ कमरा {rm} में कन्फर्म है।"
                if language == "hi"
                else f"Yes {p_n}, your appointment is confirmed for {day_l} at {tm} with {doc} in {rm}."
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        # Check 3: Check for general FAQ topic via Semantic Cache
        faq_topic = semantic_cache.match_faq_topic(user_text)
        if faq_topic:
            faq_ans = await semantic_cache.get_cached_response(faq_topic, language)
            if faq_ans:
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": faq_ans})
                return await _format_step_response(faq_ans, language, session.current_state)

        # Check 4: Wrap-up / Gratitude
        is_closing = any(
            w in user_lower for w in ["dhanyawad", "thank you", "thanks", "theek hai", "ok", "okay", "alvida", "bye"]
        )
        if is_closing:
            session.current_state = DialogueState.CALL_CLOSING
            reply_txt = (
                "सिटी मल्टीकेयर क्लिनिक में कॉल करने के लिए धन्यवाद। आपका दिन शुभ हो!"
                if language == "hi"
                else "Thank you for calling City MultiCare Clinic. Have a wonderful day ahead!"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="end_call")

    # ─────────────────────────────────────────────────────────
    # STATE: CLINIC_FAQ & CALL_CLOSING
    # ─────────────────────────────────────────────────────────
    elif state in (DialogueState.CLINIC_FAQ, DialogueState.CALL_CLOSING):
        # Check if caller wants to book another appointment or consult another department
        is_new_booking_request = (
            intent in (DialogueIntent.DEPARTMENT_REQUEST, DialogueIntent.SYMPTOM_COMPLAINT)
            or any(w in user_lower for w in ["another appointment", "dusra appointment", "aur appointment", "new appointment", "ek aur appointment", "need an appointment", "appointment chahiye", "appointment chahie"])
        )
        if is_new_booking_request:
            if session.is_booked and session.slots.doctor_name:
                already_archived = any(a.get("reference_code") == session.slots.reference_code for a in session.confirmed_appointments)
                if not already_archived:
                    session.confirmed_appointments.append({
                        "reference_code": session.slots.reference_code,
                        "doctor_name": session.slots.doctor_name,
                        "specialty_name": session.slots.specialty_name,
                        "room_number": session.slots.room_number,
                        "time_slot": session.slots.time_slot,
                        "selected_date": str(session.slots.selected_date),
                        "patient_name": session.slots.name,
                        "patient_phone": session.slots.phone,
                    })

            # Clear current slot draft but retain patient identity
            session.slots.doctor_name = None
            session.slots.specialty_name = None
            session.slots.room_number = None
            session.slots.time_slot = None
            session.slots.slot_id = None
            session.slots.reference_code = None
            session.slots.selected_date = None
            session.slots.day_label = None
            session.rejected_doctors = []
            session.rejected_specialties = []
            session.is_booked = False
            session.current_state = DialogueState.SYMPTOM_ROUTING

            route_info = await route_concern(db, user_text, language)
            spec_name = route_info.get("specialty_name")
            matched_dept = None
            if not spec_name:
                for dept, kw_list in DEPARTMENT_KEYWORDS.items():
                    if any(re.search(rf"\b{re.escape(kw)}\b", user_lower, re.IGNORECASE) for kw in kw_list):
                        matched_dept = dept.title()
                        break
                spec_name = matched_dept or "General Medicine"

            doc_disp, spec_disp, room_disp = await _get_doctor_for_specialty(
                db, spec_name, language,
                exclude_doctor_names=session.rejected_doctors,
                exclude_specialties=session.rejected_specialties,
            )
            session.slots.specialty_name = spec_disp
            session.slots.doctor_name = doc_disp
            session.slots.room_number = room_disp

            reply_txt = (
                f"हमारे {spec_disp} विभाग में {doc_disp} ({room_disp}) हैं। क्या मैं आपके लिए उनका स्लॉट चेक करूँ?"
                if language == "hi"
                else f"In our {spec_disp} department, we have {doc_disp} ({room_disp}). Would you like me to check available slots?"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(
                reply_txt, language, session.current_state, action="route_symptom",
                action_data={"specialty": spec_disp, "doctor": doc_disp, "room": room_disp}
            )

        # Check if caller asks about their booked appointment
        is_asking_status = any(
            p in user_lower for p in [
                "appointment", "book hai", "mera appointment", "kab ka hai", "kab aana",
                "timing kya", "status", "confirm hai", "doctor"
            ]
        )
        if session.is_booked and is_asking_status:
            p_n = session.slots.name or "Patient"
            day_l = session.slots.day_label or "Kal"
            tm = session.slots.time_slot or "2:30 PM"
            doc = session.slots.doctor_name or "डॉ. राजेश वर्मा"
            rm = session.slots.room_number or "Room 101"
            reply_txt = (
                f"जी {p_n} जी, आपका अपॉइंटमेंट {day_l} को {tm} पर {doc} के साथ कमरा {rm} में कन्फर्म है।"
                if language == "hi"
                else f"Yes {p_n}, your appointment is confirmed for {day_l} at {tm} with {doc} in {rm}."
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state)

        faq_topic = semantic_cache.match_faq_topic(user_text)
        if any(w in user_lower for w in ["fee", "fees", "charge", "charges", "cost", "paise", "kharcha", "रुपये", "फीस"]):
            faq_topic = "fees"

        if faq_topic:
            if faq_topic == "fees" and db:
                active_doc = session.slots.doctor_name
                doc_in_turn = await find_mentioned_doctor(db, user_text)
                if doc_in_turn:
                    doc, _ = doc_in_turn
                    fee_base = format_doctor_fee_info(doc, language)
                elif active_doc:
                    fee_base = await get_doctor_fee_response(db, doctor_name=active_doc, language=language)
                else:
                    fee_base = format_clinic_fee_structure(language)

                closing_prompt = (
                    " क्या मैं आज किसी और चीज़ में आपकी सहायता कर सकती हूँ?"
                    if language == "hi"
                    else " Is there anything else I can assist you with today?"
                )
                faq_ans = f"{fee_base}{closing_prompt}"
            else:
                faq_ans = await semantic_cache.get_cached_response(faq_topic, language)

            if faq_ans:
                session.messages.append({"role": "user", "content": user_text})
                session.messages.append({"role": "assistant", "content": faq_ans})
                return await _format_step_response(faq_ans, language, session.current_state)

        # Check for gratitude / closing words
        is_closing = any(
            w in user_lower for w in ["dhanyawad", "thank you", "thanks", "theek hai", "ok", "okay", "alvida", "bye"]
        )
        if is_closing or state == DialogueState.CALL_CLOSING:
            session.current_state = DialogueState.CALL_CLOSING
            reply_txt = (
                "सिटी मल्टीकेयर क्लिनिक में कॉल करने के लिए धन्यवाद। आपका दिन शुभ हो!"
                if language == "hi"
                else "Thank you for calling City MultiCare Clinic. Have a wonderful day ahead!"
            )
            session.messages.append({"role": "user", "content": user_text})
            session.messages.append({"role": "assistant", "content": reply_txt})
            return await _format_step_response(reply_txt, language, session.current_state, action="end_call")

    # Fallback to LLM with State-Isolated Sub-Prompt
    system_prompt = get_sub_prompt_for_state(session)
    llm_history = session.messages[-10:]
    llm_messages = [{"role": "system", "content": system_prompt}] + llm_history + [{"role": "user", "content": user_text}]

    llm_reply = await mistral_client.chat_completion(
        messages=llm_messages,
        max_tokens=150,
        temperature=0.2,
    )
    if not llm_reply:
        llm_reply = (
            "जी, मैं आपकी सहायता के लिए उपस्थित हूँ। बताइये मैं क्या कर सकती हूँ?"
            if language == "hi"
            else "I am here to assist you. How can I help with your appointment?"
        )

    # Post-clean honorifics
    llm_reply = re.sub(r'\bchahengi\b', 'chahenge', llm_reply, flags=re.IGNORECASE)
    llm_reply = re.sub(r'\bsakti hain\b', 'sakte hain', llm_reply, flags=re.IGNORECASE)

    session.messages.append({"role": "user", "content": user_text})
    session.messages.append({"role": "assistant", "content": llm_reply})
    return await _format_step_response(llm_reply, language, session.current_state)


async def _format_step_response(
    reply: str,
    language: str,
    state: DialogueState,
    action: Optional[str] = None,
    action_data: Optional[Dict[str, Any]] = None,
    is_urgent: bool = False,
) -> Dict[str, Any]:
    """Synthesizes speech audio using Edge-TTS Indian neural voice and formats response."""
    audio_bytes = await synthesize_speech(reply, language)
    audio_b64 = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

    return {
        "reply": reply,
        "language": language,
        "state": state.value,
        "action": action,
        "action_data": action_data,
        "is_urgent": is_urgent,
        "audio_base64": audio_b64,
    }
