"""
Doctor Service — Database-driven lookup and query helpers for clinic staff and specialties.
"""
import re
from typing import List, Optional, Tuple
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.specialty import Specialty

log = structlog.get_logger()


async def get_active_specialties(
    db: AsyncSession,
    exclude_names: Optional[List[str]] = None,
) -> List[Specialty]:
    """Fetch all active clinical specialties from database, optionally excluding rejected ones."""
    stmt = (
        select(Specialty)
        .where(Specialty.is_active == True)  # noqa: E712
        .order_by(Specialty.name)
    )
    res = await db.execute(stmt)
    specs = list(res.scalars().all())
    if exclude_names:
        excl_lower = {n.lower() for n in exclude_names}
        specs = [s for s in specs if s.name.lower() not in excl_lower and (not s.name_hi or s.name_hi.lower() not in excl_lower)]
    return specs


async def get_top_active_specialties(
    db: AsyncSession,
    limit: int = 5,
    exclude_names: Optional[List[str]] = None,
) -> List[Specialty]:
    """Fetch top clinic specialties excluding rejected ones."""
    specs = await get_active_specialties(db, exclude_names=exclude_names)
    # Prioritize primary clinical departments
    priority = ["General Medicine", "Cardiology", "Orthopedics", "Pediatrics", "Dermatology", "Pulmonology", "ENT", "Obstetrics & Gynecology"]
    prio_set = {p.lower() for p in priority}
    primary = [s for s in specs if s.name.lower() in prio_set]
    others = [s for s in specs if s.name.lower() not in prio_set]
    combined = primary + others
    return combined[:limit]


def format_specialties_list(specialties: List[Specialty], language: str = "hi") -> str:
    """Format a list of specialties for voice response."""
    if not specialties:
        return ""
    names = []
    for s in specialties:
        if language == "hi" and s.name_hi:
            names.append(f"{s.name_hi} ({s.name})")
        else:
            names.append(s.name)
    if len(names) == 1:
        return names[0]
    elif len(names) == 2:
        conj = " और " if language == "hi" else " and "
        return conj.join(names)
    else:
        conj = " और " if language == "hi" else ", and "
        return ", ".join(names[:-1]) + conj + names[-1]


FEMALE_DOCTOR_FIRST_NAMES = {
    "neha", "sunita", "priya", "anjali", "simran", "tanya", "shalini", "pooja",
    "rekha", "meera", "nidhi", "lavanya", "kavita", "priti", "ritika", "mansi",
    "suman", "ananya", "swati", "preeti", "pallavi", "deepa", "rashmi", "rohini",
    "gayatri", "shilpa", "nupur", "smriti", "natasha", "neerja", "shweta", "ritu",
    "sharmila", "camilla", "tanu", "jyothi", "archana", "lakshmi", "pratibha",
    "girija", "sunitha", "vandana", "anuradha"
}


async def get_doctors_by_specialty(
    db: AsyncSession,
    specialty_name: str,
    exclude_doctor_names: Optional[List[str]] = None,
    gender_preference: Optional[str] = None,
) -> List[Tuple[Doctor, Specialty]]:
    """Fetch all active doctors belonging to a given specialty, optionally excluding specific doctors or filtering by gender."""
    if not specialty_name:
        return []

    stmt = (
        select(Doctor, Specialty)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .where(
            Specialty.name.ilike(f"%{specialty_name}%"),
            Doctor.is_active == True,  # noqa: E712
        )
        .order_by(Doctor.employee_id)
    )
    res = await db.execute(stmt)
    docs = list(res.all())
    if exclude_doctor_names:
        excl_lower = {d.lower() for d in exclude_doctor_names}
        docs = [
            (doc, spec) for doc, spec in docs
            if doc.full_name.lower() not in excl_lower
            and (not doc.full_name_hi or doc.full_name_hi.lower() not in excl_lower)
        ]
    if gender_preference:
        pref = gender_preference.lower()
        filtered = []
        for doc, spec in docs:
            # Check first name from full name
            name_parts = re.sub(r'^(?:dr\.?|doctor|डॉ\.?|डॉक्टर)\s*', '', doc.full_name, flags=re.IGNORECASE).strip().split()
            first_name = name_parts[0].lower() if name_parts else ""
            is_female = first_name in FEMALE_DOCTOR_FIRST_NAMES
            if "female" in pref or "lady" in pref or "mahila" in pref or "woman" in pref:
                if is_female:
                    filtered.append((doc, spec))
            elif "male" in pref or "purush" in pref or "man" in pref:
                if not is_female:
                    filtered.append((doc, spec))
        if filtered:
            docs = filtered
    return docs


async def search_doctor_by_name(
    db: AsyncSession,
    name_query: str,
) -> Optional[Tuple[Doctor, Specialty]]:
    """
    Search for a doctor by name (English or Hindi).
    Handles prefixes like 'Dr.', 'Doctor', 'डॉ.', 'डॉक्टर'.
    """
    if not name_query or not name_query.strip():
        return None

    cleaned = re.sub(r'^(?:dr\.?|doctor|डॉ\.?|डॉक्टर)\s*', '', name_query.strip(), flags=re.IGNORECASE).strip()
    if not cleaned:
        return None

    # Try full match first
    stmt = (
        select(Doctor, Specialty)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .where(
            (Doctor.full_name.ilike(f"%{cleaned}%") | Doctor.full_name_hi.ilike(f"%{cleaned}%")),
            Doctor.is_active == True,  # noqa: E712
        )
        .order_by(Doctor.employee_id)
    )
    res = await db.execute(stmt)
    row = res.first()
    if row:
        return row

    # Try matching individual name tokens if length >= 4 (e.g. 'Mishra', 'Verma', 'Alok')
    tokens = [t for t in cleaned.split() if len(t) >= 4]
    for token in tokens:
        stmt = (
            select(Doctor, Specialty)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .where(
                (Doctor.full_name.ilike(f"%{token}%") | Doctor.full_name_hi.ilike(f"%{token}%")),
                Doctor.is_active == True,  # noqa: E712
            )
            .order_by(Doctor.employee_id)
        )
        res = await db.execute(stmt)
        row = res.first()
        if row:
            return row

    # Try pg_trgm similarity match for fuzzy spellings
    try:
        from sqlalchemy import func
        sim_hi = func.similarity(Doctor.full_name_hi, cleaned)
        sim_en = func.similarity(Doctor.full_name, cleaned)
        stmt = (
            select(Doctor, Specialty)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .where(
                Doctor.is_active == True,  # noqa: E712
                (sim_hi > 0.35) | (sim_en > 0.35),
            )
            .order_by(func.greatest(sim_hi, sim_en).desc())
            .limit(1)
        )
        res = await db.execute(stmt)
        row = res.first()
        if row:
            return row
    except Exception as exc:
        log.warning("doctor_service.trgm_search_failed", error=str(exc))

    return None


async def find_mentioned_doctor(
    db: AsyncSession,
    text: str,
) -> Optional[Tuple[Doctor, Specialty]]:
    """
    Scan caller utterance for any clinic doctor's name using substring and pg_trgm fuzzy matching.
    """
    if not text:
        return None

    text_lower = text.lower()

    # Load all active doctors with specialties for fast substring lookup
    stmt = (
        select(Doctor, Specialty)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .where(Doctor.is_active == True)  # noqa: E712
        .order_by(Doctor.employee_id)
    )
    res = await db.execute(stmt)
    doctors = res.all()

    for doc, spec in doctors:
        # Check full name English (e.g. "Neha Singh", "Alok Mishra")
        fn = doc.full_name.lower().replace("dr.", "").replace("dr", "").strip()
        if fn and fn in text_lower:
            return doc, spec

        # Check full name Hindi if present
        if doc.full_name_hi:
            fn_hi = doc.full_name_hi.replace("डॉ.", "").replace("डॉक्टर", "").strip()
            if fn_hi and fn_hi in text:
                return doc, spec
            parts_hi = fn_hi.split()
            if len(parts_hi) >= 2:
                first_hi = parts_hi[0]
                last_hi = parts_hi[-1]
                if f"डॉक्टर {first_hi}" in text or f"डॉ. {first_hi}" in text or f"डॉ {first_hi}" in text:
                    return doc, spec
                if f"डॉक्टर {last_hi}" in text or f"डॉ. {last_hi}" in text or f"डॉ {last_hi}" in text:
                    return doc, spec

        # Check distinctive first/last name combinations
        name_parts = fn.split()
        if len(name_parts) >= 2:
            first_name = name_parts[0]
            last_name = name_parts[-1]
            if f"dr. {first_name}" in text_lower or f"dr {first_name}" in text_lower or f"doctor {first_name}" in text_lower:
                return doc, spec
            if f"dr. {last_name}" in text_lower or f"dr {last_name}" in text_lower or f"doctor {last_name}" in text_lower:
                return doc, spec

    # Fuzzy match using pg_trgm if exact substring did not hit
    try:
        from sqlalchemy import func
        clean_text = re.sub(
            r'\b(?:appointment|slot|stoll|stalls|slots|batao|kaise|lord|lout|dikhao|chahiye|hai|hain|karo|bataiye|ke|liye|mein|se|ko|ka|ki|kiska|kiske|डॉक्टर|डॉ|अपॉइंटमेंट|स्लॉट|स्टॉल|लॉर्ड|बताओ|दिखाओ|चाहिए|है|हैं|के|लिए|में|से|को|का|की)\b',
            ' ',
            text,
            flags=re.IGNORECASE
        ).strip()
        if len(clean_text) >= 4:
            sim_hi = func.similarity(Doctor.full_name_hi, clean_text)
            sim_en = func.similarity(Doctor.full_name, clean_text)
            stmt = (
                select(Doctor, Specialty)
                .join(Specialty, Doctor.specialty_id == Specialty.id)
                .where(
                    Doctor.is_active == True,  # noqa: E712
                    (sim_hi > 0.38) | (sim_en > 0.38),
                )
                .order_by(func.greatest(sim_hi, sim_en).desc())
                .limit(1)
            )
            res = await db.execute(stmt)
            row = res.first()
            if row:
                return row
    except Exception as exc:
        log.warning("doctor_service.find_mentioned_trgm_failed", error=str(exc))

    return None


def format_doctor_display(doc: Doctor, language: str = "hi") -> str:
    """Format doctor's name according to language."""
    if language == "hi" and doc.full_name_hi:
        return doc.full_name_hi
    return doc.full_name


def format_doctors_list(
    doctors: List[Tuple[Doctor, Specialty]],
    language: str = "hi",
) -> str:
    """
    Format a list of doctors with room numbers cleanly for voice output.
    """
    if not doctors:
        return ""

    items = []
    for doc, _ in doctors:
        doc_name = format_doctor_display(doc, language)
        room_label = f"कमरा {doc.room_number.replace('Room ', '')}" if language == "hi" else doc.room_number
        items.append(f"{doc_name} ({room_label})")

    if len(items) == 1:
        return items[0]
    elif len(items) == 2:
        conj = " और " if language == "hi" else " and "
        return conj.join(items)
    else:
        conj = " और " if language == "hi" else ", and "
        return ", ".join(items[:-1]) + conj + items[-1]


def format_doctor_fee_info(doc: Doctor, language: str = "hi") -> str:
    """Format doctor consultation fee and experience for voice response."""
    doc_disp = format_doctor_display(doc, language)
    exp = getattr(doc, "experience_years", 5)
    fee = getattr(doc, "consultation_fee", 500)
    if language == "hi":
        return f"{doc_disp} के पास {exp} वर्षों का क्लिनिकल अनुभव है, और उनकी परामर्श फीस ₹{fee} है। सभी यूपीआई, कार्ड्स, कैश और स्वास्थ्य बीमा स्वीकार्य हैं।"
    else:
        return f"{doc_disp} has {exp} years of clinical experience, and the consultation fee is ₹{fee}. All UPI, cards, cash, and health insurance are accepted."


def format_clinic_fee_structure(language: str = "hi") -> str:
    """Format clinic fee structure tiered by doctor experience."""
    if language == "hi":
        return (
            "हमारी परामर्श फीस डॉक्टर के अनुभव और विशेषज्ञता पर निर्भर करती है: "
            "5 साल तक के अनुभव वाले डॉक्टरों की फीस ₹500 है, "
            "5 से 15 साल के अनुभवी कंसल्टेंट्स की ₹700 से ₹800 है, "
            "और 15 साल से अधिक अनुभव वाले सुपर स्पेशलिस्ट्स की फीस ₹1000 से ₹1200 है। "
            "सभी कार्ड्स, यूपीआई, कैश और स्वास्थ्य बीमा स्वीकार्य हैं।"
        )
    else:
        return (
            "Our consultation fees vary based on the doctor's clinical experience: "
            "General physicians (up to 5 years experience) are ₹500, "
            "Consultants (5 to 15 years experience) are ₹700 to ₹800, "
            "and Senior Specialists (>15 years experience) are ₹1,000 to ₹1,200. "
            "All cards, UPI, cash, and health insurance are accepted."
        )


async def get_doctor_fee_response(
    db: AsyncSession,
    doctor_name: Optional[str] = None,
    language: str = "hi",
) -> str:
    """
    Dynamically fetch doctor fee and experience information from the database.
    If a specific doctor is provided, return that doctor's fee and experience.
    Otherwise, return the experience-tiered clinic fee structure.
    """
    if doctor_name:
        doc_match = await find_mentioned_doctor(db, doctor_name)
        if doc_match:
            doc, _ = doc_match
            return format_doctor_fee_info(doc, language)
    return format_clinic_fee_structure(language)

