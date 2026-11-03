"""
Routing Service — maps patient's stated concern to a medical specialty.

Uses a tiered approach:
1. Check urgent symptoms → immediate emergency escalation
2. Fuzzy keyword match against routing_rules table (clinic-approved)
3. Fallback: Groq LLM for zero-shot specialty extraction from freeform text
"""
import json
import re
import structlog
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.routing_rule import RoutingRule
from app.models.specialty import Specialty
from app.services.mistral_service import mistral_client

settings = get_settings()
log = structlog.get_logger()

# Load urgent symptoms list from JSON (clinically approved)
_URGENT_KEYWORDS_PATH = Path(__file__).parent.parent / "prompts" / "urgent_symptoms.json"
_urgent_keywords: list[str] = []

def _load_urgent_keywords() -> list[str]:
    global _urgent_keywords
    if _urgent_keywords:
        return _urgent_keywords
    if _URGENT_KEYWORDS_PATH.exists():
        with open(_URGENT_KEYWORDS_PATH) as f:
            data = json.load(f)
            _urgent_keywords = [kw.lower() for kw in data.get("keywords", [])]
    return _urgent_keywords


def is_urgent_symptom(text: str) -> bool:
    """Check if the patient's stated concern contains urgent/emergency keywords."""
    text_lower = text.lower()

    # Ignore figurative/sarcastic expressions about the bot's conversation, frustration, or jokes
    metaphorical_markers = [
        "जवाब सुन", "jawab sun", "baat sun", "baatein sun", "sun sun ke",
        "दिमाग खराब", "dimag kharab", "pagal ho", "irritate", "gussa",
        "मजाक", "majak", "mazaak", "joke", "kidding", "taang khinch",
    ]
    if any(m in text_lower for m in metaphorical_markers):
        return False

    keywords = _load_urgent_keywords()
    return any(kw in text_lower for kw in keywords)


def check_urgent_symptoms(text: str, language: str = "en") -> tuple[bool, str | None]:
    """
    Public helper for tests and direct callers.

    Returns:
        (is_urgent, message)  — message contains 112 number when urgent, else None.
    """
    if is_urgent_symptom(text):
        if language == "hi":
            msg = (
                "यह एक मेडिकल आपातकाल है। कृपया तुरंत 112 पर कॉल करें "
                "या नजदीकी आपातकालीन विभाग में जाएं।"
            )
        else:
            msg = (
                "This sounds like a medical emergency. "
                "Please immediately call 112 or visit the nearest emergency department."
            )
        return True, msg
    return False, None


async def route_concern(
    db: AsyncSession,
    concern_text: str,
    language: str = "en",
    exclude_specialties: Optional[list[str]] = None,
) -> dict:
    """
    Map a patient's stated concern to a specialty.
    Dynamically identifies out-of-scope medical domains (e.g. Nephrology, Oncology, Dental)
    relative to active clinic specialties in PostgreSQL without hardcoding.
    Optionally excludes specified specialties (e.g., if patient rejected them).

    Returns:
        {
            "specialty_id": UUID | None,
            "specialty_name": str,
            "specialty_name_hi": str,
            "is_urgent": bool,
            "confidence": "high" | "medium" | "low" | "none",
            "matched_keyword": str | None,
            "routing_method": "urgent" | "keyword" | "llm" | "out_of_scope" | "fallback",
            "is_out_of_scope": bool,
            "required_specialty": str | None,
            "clean_symptom": str | None,
            "clean_symptom_hi": str | None,
        }
    """
    # ── 1. Urgent check ───────────────────────────────────────
    if is_urgent_symptom(concern_text):
        log.warning("routing.urgent_detected", concern=concern_text[:100])
        return {
            "specialty_id": None,
            "specialty_name": "EMERGENCY",
            "specialty_name_hi": "आपातकाल",
            "is_urgent": True,
            "confidence": "high",
            "matched_keyword": None,
            "routing_method": "urgent",
            "is_out_of_scope": False,
            "required_specialty": "Emergency Medicine",
            "clean_symptom": "emergency condition",
            "clean_symptom_hi": "आपातकालीन स्थिति",
        }

    # ── 1.5 Direct match against active clinic specialty names ────
    concern_lower = concern_text.lower()
    active_specialties = await _get_all_specialties(db)
    excl_set = {s.lower() for s in exclude_specialties} if exclude_specialties else set()
    for sp in active_specialties:
        if sp.name.lower() in excl_set or (sp.name_hi and sp.name_hi.lower() in excl_set):
            continue
        sp_name_lower = sp.name.lower()
        aliases = [sp_name_lower]
        if "&" in sp_name_lower:
            aliases.extend([part.strip() for part in sp_name_lower.split("&")])
        if sp.name_hi:
            aliases.append(sp.name_hi.lower())

        if any(re.search(rf"\b{re.escape(alias)}\b", concern_lower) for alias in aliases if len(alias) >= 3):
            log.info("routing.direct_specialty_match", specialty=sp.name)
            return {
                "specialty_id": str(sp.id),
                "specialty_name": sp.name,
                "specialty_name_hi": sp.name_hi or sp.name,
                "is_urgent": False,
                "confidence": "high",
                "matched_keyword": sp.name,
                "routing_method": "direct_match",
                "is_out_of_scope": False,
                "required_specialty": sp.name,
                "clean_symptom": sp.name,
                "clean_symptom_hi": sp.name_hi or sp.name,
            }

    # ── 2. Keyword match from DB ───────────────────────────────
    stmt = (
        select(RoutingRule, Specialty)
        .join(Specialty, RoutingRule.specialty_id == Specialty.id)
        .where(RoutingRule.is_active == True, Specialty.is_active == True)  # noqa: E712
        .order_by(RoutingRule.priority)
    )
    result = await db.execute(stmt)
    rules = result.all()

    if exclude_specialties:
        rules = [(r, s) for r, s in rules if s.name.lower() not in excl_set and (not s.name_hi or s.name_hi.lower() not in excl_set)]
    for rule, specialty in rules:
        keywords_to_check = [rule.keyword.lower()]
        if rule.keyword_hi:
            keywords_to_check.append(rule.keyword_hi.lower())
        if any(re.search(rf"\b{re.escape(kw)}\b", concern_lower, re.IGNORECASE) for kw in keywords_to_check):
            log.info(
                "routing.keyword_match",
                keyword=rule.keyword,
                specialty=specialty.name,
            )
            return {
                "specialty_id": str(specialty.id),
                "specialty_name": specialty.name,
                "specialty_name_hi": specialty.name_hi or specialty.name,
                "is_urgent": rule.is_urgent,
                "confidence": "high",
                "matched_keyword": rule.keyword,
                "routing_method": "keyword",
                "is_out_of_scope": False,
                "required_specialty": specialty.name,
                "clean_symptom": rule.keyword,
                "clean_symptom_hi": rule.keyword_hi or rule.keyword,
            }

    # ── 3. Groq LLM Dynamic Clinical Triage ───────────────────
    from app.services.groq_service import groq_pool
    active_specialties = await _get_all_specialties(db)
    if exclude_specialties:
        excl_set = {s.lower() for s in exclude_specialties}
        active_specialties = [sp for sp in active_specialties if sp.name.lower() not in excl_set and (not sp.name_hi or sp.name_hi.lower() not in excl_set)]

    active_spec_names = [sp.name for sp in active_specialties]

    if groq_pool.get_all_keys() and active_spec_names:
        specialties_str = "\n".join([f"- {sp.name} ({sp.name_hi or ''}): {sp.description or ''}" for sp in active_specialties])
        excl_note = f"\nEXCLUDED SPECIALTIES (Patient previously rejected these, DO NOT SELECT THEM):\n{', '.join(exclude_specialties)}\n" if exclude_specialties else ""

        prompt = f"""You are a clinical administrative triage assistant for City MultiCare Clinic in India.
A patient said: "{concern_text}"

Active Clinic Specialties:
{specialties_str}
{excl_note}
TASK:
1. Extract the clean clinical complaint/symptom (in 1-3 words, e.g. "hand pain", "kidney pain", "fever", "chest pain", "high BP", "skin rash", "toothache", "work stress"). If it is a greeting or general inquiry with no symptom, return null.
2. Determine which medical specialty treats this condition (e.g. "hand pain" -> "Orthopedics", "kidney pain" -> "Nephrology", "toothache" -> "Dental & Maxillofacial", "fever" -> "General Medicine", "chest pain" -> "Cardiology", "joint pain" -> "Orthopedics", "work pressure / stress" -> "Psychiatry").
3. Check if this required specialty is in the Active Clinic Specialties list above.
4. If it is NOT in the active specialties list, set is_out_of_scope = true.

Respond STRICTLY in JSON format:
{{
  "clean_symptom": "<concise symptom name in English or null>",
  "clean_symptom_hi": "<concise symptom name in Hindi or null>",
  "required_specialty": "<clinical field, e.g. Nephrology or General Medicine>",
  "matched_active_specialty": "<exact active specialty name from clinic list if covered, else null>",
  "is_out_of_scope": true|false,
  "confidence": "high|medium|low|none"
}}

CRITICAL RULES:
- If caller asks a general greeting or non-medical question, return {{"is_out_of_scope": false, "matched_active_specialty": null, "clean_symptom": null, "confidence": "none"}}.
- Neurological conditions such as sleep walking (neend me chalna), somnambulism, tremors, seizures, nerve pain, memory loss, dizziness, or headaches are in-scope and map to Neurology.
- Stress, work pressure, anxiety, burnout, sleep disturbance, or mental fatigue are in-scope and map to Psychiatry.
- Sexual health concerns, sexual problems, or requests for female doctor for sexual/reproductive health map to Obstetrics & Gynecology (or Urology for male concerns).
- If the patient has a specific condition not covered by the active specialties (such as organ transplants or specialized niche surgery), do NOT falsely force it into General Medicine! Set is_out_of_scope = true and matched_active_specialty = null.
"""

        try:
            parsed = await mistral_client.chat_completion_json(
                messages=[{"role": "user", "content": prompt}],
                max_tokens=250,
                temperature=0.0,
                timeout=8.0,
            ) or {}

            is_out_of_scope = bool(parsed.get("is_out_of_scope", False))
            required_spec = parsed.get("required_specialty")
            matched_spec = parsed.get("matched_active_specialty")
            clean_sym = parsed.get("clean_symptom")
            clean_sym_hi = parsed.get("clean_symptom_hi")
            conf = parsed.get("confidence", "none")

            # Case A: Out-of-Scope Specialty (e.g. Nephrology, Oncology, Dentistry)
            if is_out_of_scope:
                log.info(
                    "routing.out_of_scope_detected",
                    concern=concern_text[:80],
                    required_specialty=required_spec,
                )
                return {
                    "specialty_id": None,
                    "specialty_name": "General Medicine",
                    "specialty_name_hi": "सामान्य चिकित्सा",
                    "is_urgent": False,
                    "confidence": conf,
                    "matched_keyword": None,
                    "routing_method": "out_of_scope",
                    "is_out_of_scope": True,
                    "required_specialty": required_spec or "Specialist",
                    "clean_symptom": clean_sym,
                    "clean_symptom_hi": clean_sym_hi,
                }

            # Case B: In-Scope Specialty matched
            if matched_spec and matched_spec in active_spec_names:
                sp_result = await db.execute(
                    select(Specialty).where(Specialty.name == matched_spec, Specialty.is_active == True)
                )
                specialty = sp_result.scalar_one_or_none()
                if specialty:
                    return {
                        "specialty_id": str(specialty.id),
                        "specialty_name": specialty.name,
                        "specialty_name_hi": specialty.name_hi or specialty.name,
                        "is_urgent": False,
                        "confidence": conf,
                        "matched_keyword": None,
                        "routing_method": "llm",
                        "is_out_of_scope": False,
                        "required_specialty": specialty.name,
                        "clean_symptom": clean_sym,
                        "clean_symptom_hi": clean_sym_hi,
                    }

            # Case C: Non-medical / greeting
            if conf == "none" or (not matched_spec and not is_out_of_scope and not clean_sym):
                return {
                    "specialty_id": None,
                    "specialty_name": None,
                    "specialty_name_hi": None,
                    "is_urgent": False,
                    "confidence": "none",
                    "matched_keyword": None,
                    "routing_method": "llm",
                    "is_out_of_scope": False,
                    "required_specialty": None,
                    "clean_symptom": None,
                    "clean_symptom_hi": None,
                }
        except Exception as exc:
            log.error("routing.llm_error", error=str(exc))

    # ── 4. Final dynamic fallback ────────────────────────────
    # For ambiguous or general complaints, default to General Medicine (the primary OPD gateway)
    cand = None
    if not (exclude_specialties and "General Medicine" in exclude_specialties):
        gm_stmt = select(Specialty).where(Specialty.name == "General Medicine", Specialty.is_active == True)
        gm_res = await db.execute(gm_stmt)
        cand = gm_res.scalars().first()

    if not cand:
        stmt = select(Specialty).where(Specialty.is_active == True)
        if exclude_specialties:
            stmt = stmt.where(~Specialty.name.in_(exclude_specialties))
        res = await db.execute(stmt.order_by(Specialty.name))
        cand = res.scalars().first()

    spec_name = cand.name if cand else "General Medicine"
    spec_name_hi = cand.name_hi if cand else "सामान्य चिकित्सा"
    spec_id = str(cand.id) if cand else None
    log.info("routing.fallback_specialty", specialty=spec_name)
    return {
        "specialty_id": spec_id,
        "specialty_name": spec_name,
        "specialty_name_hi": spec_name_hi,
        "is_urgent": False,
        "confidence": "low" if cand else "none",
        "matched_keyword": None,
        "routing_method": "fallback",
        "is_out_of_scope": False,
        "required_specialty": spec_name,
        "clean_symptom": None,
        "clean_symptom_hi": None,
    }


async def _get_all_specialties(db: AsyncSession) -> list[Specialty]:
    result = await db.execute(select(Specialty).where(Specialty.is_active == True))
    return list(result.scalars().all())
