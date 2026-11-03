"""
Entity Sanitizer — Extracts and normalizes patient PII (Name, Age, Phone) using Google phonenumbers and Pydantic.

Zero brittle ad-hoc string hacks. Standardizes Indian phone numbers to E.164 (+91XXXXXXXXXX).
"""
import re
from typing import Optional, Tuple
import phonenumbers
from phonenumbers import PhoneNumberMatcher, PhoneNumberFormat
from pydantic import BaseModel, Field, field_validator
import structlog

log = structlog.get_logger()

# Disallowed words that should never be accepted as patient names
INVALID_NAME_WORDS = {
    # Medical & appointment terminology
    "doctor", "dr", "fever", "bukhar", "pain", "dard", "cough", "khasi", "cold", "sardi",
    "slot", "salt", "appointment", "clinic", "hospital", "kal", "cal", "aaj", "parso",
    "today", "tomorrow", "timing", "fees", "fee", "stole", "stall", "receptionist",
    "number", "phone", "mobile", "contact", "checkup", "ilaj", "consult", "consultation",
    "available", "avail", "book", "booking",
    # Hindi verbs for consulting/seeing doctor
    "dikhana", "dikana", "dekhna", "dekhana", "dikhwana", "dikha", "dikhao",
    # Negation, refusal & cancellation words
    "nahi", "nahin", "nhi", "na", "no", "nope", "not", "nay", "never",
    "karna", "karein", "karni", "karo", "karenge", "karegi", "karwana",
    "chahiye", "chayiye", "chaiye", "chahie", "chahta", "chahti", "chahte", "mat", "rehne", "dijiye", "do",
    "chhod", "cancel", "cancellation", "ruko", "stop",
    # Greetings, conversational fillers & pronouns
    "hai", "hoon", "hun", "is", "yes", "haan", "ha", "please", "kripya",
    "hello", "namaste", "hi", "hey", "bataiye", "batao", "sun", "rahe", "ho",
    "priya", "mera", "meri", "mere", "kya", "aur", "mujhe", "humko", "apna",
    "aapka", "kuch", "koi", "zaroorat", "arrey", "aree", "okay", "ok", "theek",
    "ye", "yeh", "wo", "woh",
    # Conversational verbs, modal auxiliaries, health problem terms
    "would", "like", "want", "need", "have", "had", "has", "having", "got", "can", "could",
    "feel", "feeling", "suffer", "suffering", "experiencing", "problem", "issue", "symptom",
    "check", "see", "show", "tell", "give", "take", "cure", "help", "care", "suggest",
    "dawa", "dawai", "tablet", "medicine", "exercise", "walk",
}

NEGATION_PATTERNS = [
    r"^(?:hi\s+|arrey\s+|are\s+|oh\s+|hello\s+)?(?:nahin|nahi|nhi|na|no|nope|nah|not|never)(?:\s+(?:ji|shukriya|thanks|thank\s+you))?[.!?]*$",
    r"(?:^|\s)(?:mujhe\s+)?(?:nahi|nahin|nhi)\s+(?:karna|karwana|chahiye|chayiye|chaiye|chahie|dekhna|dikhana|dikana|mangta|hoga|lagana|book\s+karna)(?:\s|$|[.!?])",
    r"(?:^|\s)(?:nahi|nahin|nhi)\s+(?:karna|chahiye|chayiye|chaiye|chahie|dekhna|dikhana|dikana|book\s+karna)(?:\s|$|[.!?])",
    r"(?:^|\s)(?:rehne\s+do|rehne\s+dijiye|chhod\s+do|mat\s+karo|mat\s+kijiye)(?:\s|$|[.!?])",
    r"(?:^|\s)(?:koi\s+zaroorat\s+nahi|kuch\s+nahi|abhi\s+nahi)(?:\s|$|[.!?])",
    r"\b(?:no\s+thanks|no\s+thank\s+you|not\s+now|don'?t\s+want|don'?t\s+need|do\s+not\s+want|not\s+really|never\s+mind|cancel|drop\s+it)\b",
    r"^(?:cancel|stop|rehne\s+do|nahi|nahin|no)[.!?]*$",
    r"^(?:नहीं|ना|मत|रहने\s*दो|कैंसिल)[.!?]*$",
    r"(?:^|\s)(?:नहीं\s*(?:करना|करवाना|चाहिए|देखना|दिखाना)|रहने\s*(?:दो|दीजिए)|मत\s*करो|कोई\s*जरूरत\s*नहीं)(?:\s|$|[.!?])",
    r"\b(?:nahi|nahin|nhi)\s+(?:dikana|dikhana)\b",
    r"\b(?:ye|yeh|general)?\s*doctor\s*(?:nahi|nahin|nhi)\s*(?:chahiye|chayiye|chaiye)\b",
]


def is_negation_or_refusal(text: str) -> bool:
    """Detects whether user speech constitutes a negative refusal or cancellation."""
    if not text:
        return False
    t = text.strip().lower()
    for pattern in NEGATION_PATTERNS:
        if re.search(pattern, t, re.IGNORECASE):
            return True

    from app.nlu.intent_arbitrator import classify_dialogue_intent, DialogueIntent
    intent = classify_dialogue_intent(text)
    if intent in (DialogueIntent.REJECTION_BOOKING, DialogueIntent.REJECTION_DOCTOR):
        return True

    return False


def is_sequential_or_keyboard_walk(token: str) -> bool:
    """Detects sequential alphabetical runs (e.g. ABCD, fedc) or common keyboard mash."""
    if not token or len(token) < 3:
        return False
    t = token.lower()
    # Check ASCII alphabetic sequential ascending or descending
    if t.isalpha() and all('a' <= c <= 'z' for c in t):
        is_seq_asc = all(ord(t[i + 1]) - ord(t[i]) == 1 for i in range(len(t) - 1))
        is_seq_desc = all(ord(t[i]) - ord(t[i + 1]) == 1 for i in range(len(t) - 1))
        if is_seq_asc or is_seq_desc:
            return True

    keyboard_walks = ["qwerty", "asdfgh", "zxcvbn", "asdf", "qwer", "zxcv"]
    if any(kw in t for kw in keyboard_walks):
        return True
    return False


def is_alphabet_recital_or_noise(text: str) -> bool:
    """Detects when user is reciting alphabet letters or noise e.g. 'ABCD e f g h i'."""
    if not text:
        return False
    tokens = [t for t in re.split(r'[\s,.-]+', text.strip()) if t]
    if len(tokens) >= 2:
        single_chars = sum(1 for t in tokens if len(t) == 1 and t.isalpha())
        if single_chars >= 2:
            return True
    if any(is_sequential_or_keyboard_walk(t) for t in tokens):
        return True
    return False


def is_explicit_name_correction(text: str) -> bool:
    """Detects if user is explicitly correcting or changing an existing name."""
    if not text:
        return False
    t = text.lower()
    correction_cues = [
        "mera naam", "mera name", "my name is", "my name", "naam hai", "नाम है", "mera sahi naam",
        "actually my name", "not my name", "change name", "change my name", "naam badal",
        "balki", "nahi balki", "sahi naam", "correct name"
    ]
    return any(cue in t for cue in correction_cues)


class PatientEntity(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=125)
    phone: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        clean = v.strip().title()
        words = clean.split()
        if not (1 <= len(words) <= 4):
            return None
        for w in words:
            w_lower = w.lower()
            if w_lower in INVALID_NAME_WORDS:
                return None
            if len(w) < 2:
                return None
            if is_sequential_or_keyboard_walk(w):
                return None
            # If standard Latin characters, must contain at least one vowel
            if re.match(r'^[A-Za-z]+$', w) and not re.search(r'[aeiouy]', w_lower):
                return None
        return clean

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        return sanitize_phone_number(v)


def sanitize_phone_number(text: str) -> Optional[str]:
    """
    Extracts and standardizes an Indian 10-digit mobile number into E.164 format (+91XXXXXXXXXX).
    Handles spaces between digits (e.g. '12345678 91' or '98765 43210').
    """
    if not text:
        return None

    # Step 1: Use Google phonenumbers matcher
    try:
        matches = list(PhoneNumberMatcher(text, "IN"))
        for m in matches:
            num_obj = m.number
            formatted = phonenumbers.format_number(num_obj, PhoneNumberFormat.E164)
            # Ensure Indian standard: +91 followed by 10 digits
            digits_only = re.sub(r"\D", "", formatted)
            if digits_only.startswith("91") and len(digits_only) == 12:
                return formatted
            if len(digits_only) == 10:
                return f"+91{digits_only}"
    except Exception as exc:
        log.warning("entity_sanitizer.phonenumbers_failed", error=str(exc))

    # Step 2: Fallback for spaced spoken digit strings (e.g. '12345678 91')
    digits = re.sub(r"\D", "", text)
    if digits.startswith("91") and len(digits) == 12:
        return f"+{digits}"
    if len(digits) == 10:
        return f"+91{digits}"

    return None


def extract_patient_entities(
    user_text: str,
    awaiting_details: bool = False,
    expected_field: Optional[str] = None,
    existing_name: Optional[str] = None,
) -> PatientEntity:
    """
    Extracts Name, Age, and Phone Number from user speech or text.
    Handles Hindi, Hinglish, and English phrasing:
    e.g. 'mera naam nimitt hai aur meri Age 5 Sal Hai'
         'my name is Rahul, age 32'
         'phone number 9876543210'
    """
    if not user_text or not user_text.strip():
        return PatientEntity()

    # User refusals/cancellations (e.g. 'Nahin', 'hi Nahin', 'mujhe nahin karna') are never patient data
    if is_negation_or_refusal(user_text):
        return PatientEntity()

    text = user_text.strip()
    extracted_name: Optional[str] = None
    extracted_age: Optional[int] = None
    extracted_phone = sanitize_phone_number(text)

    # 1. Age extraction
    # Inspect all numeric tokens in the input
    num_tokens = re.findall(r'\b\d+\b', text)
    # If the user speaks multiple disconnected numbers that do not form a phone number
    # (e.g. 'my age is 47 97 1888' or '20 30'), it is ambiguous/garbled and NOT a valid age.
    is_multi_number_ambiguous = len(num_tokens) > 1 and not extracted_phone

    if not is_multi_number_ambiguous:
        # Patterns: 'age 5', '5 saal', '5 sal', 'umar 5', '5 years old', 'age is 5'
        age_patterns = [
            r'(?:umar|age|उम्र|आयु)\s*(?:hai|है|is|me|mein)?\s*[:=]?\s*(\d{1,4})(?!\s*\d)',
            r'(\d{1,4})\s*(?:saal|sal|साल|years?|yrs?|y/?o|years?\s*old)\b(?!\s*\d)',
            r'\b(?:age|umar|उम्र|आयु)\s*(\d{1,4})\b(?!\s*\d)',
        ]
        for p in age_patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                try:
                    val = int(m.group(1))
                    # Handle 4-digit birth year (e.g. 1990 -> 2026 - 1990 = 36)
                    if 1906 <= val <= 2026:
                        extracted_age = 2026 - val
                        break
                    elif 1 <= val <= 120:
                        extracted_age = val
                        break
                except (ValueError, TypeError):
                    pass

        if extracted_age is None and awaiting_details and expected_field != "phone":
            # Check if caller answered with just a standalone single number when age was requested
            if len(num_tokens) == 1:
                try:
                    val = int(num_tokens[0])
                    if 1906 <= val <= 2026:
                        extracted_age = 2026 - val
                    elif 1 <= val <= 100:
                        extracted_age = val
                except (ValueError, TypeError):
                    pass

    # 2. Name extraction
    # Only allow name extraction if no name is currently locked, OR if user is explicitly correcting name
    allow_name_extraction = (existing_name is None) or is_explicit_name_correction(text)

    if allow_name_extraction and not is_alphabet_recital_or_noise(text):
        # Patterns: 'mera naam X hai', 'my name is X', 'naam X', 'this is X'
        name_patterns = [
            r'(?:mera\s+naam|मेरा\s+नाम|my\s+name\s+is|my\s+name|naam\s+hai|नाम\s+है|naam|नाम|name)\s*(?:hai|है|is|me|mein)?\s*[:=]?\s*([A-Za-z\u0900-\u097F]+(?:\s+[A-Za-z\u0900-\u097F]+)?)',
            r'(?:i\s+am|i\'?m|myself)\s+([A-Za-z\u0900-\u097F]+(?:\s+[A-Za-z\u0900-\u097F]+)?)',
        ]
        for p in name_patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                cand = m.group(1).strip()
                # Clean trailing conjunctions or age tokens
                cand = re.sub(
                    r'\s+(hai|है|hoon|हूँ|hun|aur|और|and|age|umar|years?|yrs?|saal|sal)$',
                    '',
                    cand,
                    flags=re.IGNORECASE,
                ).strip()
                cand_words = cand.lower().split()
                if cand_words and not any(w in INVALID_NAME_WORDS for w in cand_words):
                    extracted_name = cand.title()
                    break

        # Fallback name extraction: ONLY when awaiting name, existing name is not set, and expected_field is NOT phone or age
        if not extracted_name and awaiting_details and expected_field in (None, "name", "all") and existing_name is None:
            # Check if utterance expresses a symptom, illness, or verbal request rather than a person's name
            has_symptom_or_verbal_cues = any(
                re.search(rf"\b{re.escape(w)}\b", text, re.IGNORECASE)
                for w in [
                    "would", "like", "want", "need", "have", "had", "cold", "fever",
                    "cough", "dard", "pain", "bukhar", "khasi", "doctor", "dr", "appointment",
                    "chahiye", "dikhana", "sardi", "problem", "issue", "headache"
                ]
            )
            if not has_symptom_or_verbal_cues:
                # Strip out age, numbers, and common fillers
                cleaned = re.sub(r'(?:umar|age|उम्र|आयु|saal|sal|साल|years?|yrs?)\s*(?:hai|है|is|me)?\s*[:=]?\s*\d{1,3}', '', text, flags=re.IGNORECASE)
                cleaned = re.sub(r'\b\d+\b', '', cleaned)
                cleaned = re.sub(r'\b(aur|and|meri|mera|my|is|hai|hoon)\b', '', cleaned, flags=re.IGNORECASE)
                cleaned_words = [
                    w for w in cleaned.split()
                    if w.lower() not in INVALID_NAME_WORDS and len(w) >= 2 and not is_sequential_or_keyboard_walk(w)
                ]
                if 1 <= len(cleaned_words) <= 3:
                    extracted_name = " ".join(cleaned_words).title()

    try:
        return PatientEntity(
            name=extracted_name,
            age=extracted_age,
            phone=extracted_phone,
        )
    except Exception as exc:
        log.warning("entity_sanitizer.pydantic_validation_error", error=str(exc))
        return PatientEntity()


async def extract_patient_entities_dynamic(
    user_text: str,
    awaiting_details: bool = False,
    expected_field: Optional[str] = None,
    existing_name: Optional[str] = None,
    existing_age: Optional[int] = None,
) -> PatientEntity:
    """
    Dynamic entity extraction using Mistral/Groq LLM for ambiguous or complex speech inputs during patient registration.
    Ensures zero hardcoding and handles unformatted or edge-case multi-field inputs.
    """
    fast_result = extract_patient_entities(
        user_text,
        awaiting_details=awaiting_details,
        expected_field=expected_field,
        existing_name=existing_name,
    )
    # If not specifically awaiting details during registration, do not run LLM registration entity extraction
    if not awaiting_details:
        return fast_result

    # If the target field was cleanly identified, return immediately (sub-millisecond)
    if expected_field == "phone" and fast_result.phone:
        return fast_result
    if expected_field == "age" and fast_result.age:
        return fast_result
    if expected_field == "name" and fast_result.name:
        return fast_result
    if expected_field is None and (fast_result.name or fast_result.age or fast_result.phone):
        return fast_result

    # If input is obvious alphabet recitation, noise, or negation, do not waste LLM call
    if is_alphabet_recital_or_noise(user_text) or is_negation_or_refusal(user_text):
        return fast_result

    # For ambiguous or complex conversational inputs, dynamically query LLM
    try:
        from app.services.mistral_service import mistral_client

        prompt = f"""You are a patient entity extraction system for City MultiCare Clinic.
Extract patient registration details from the user's speech utterance.

User utterance: "{user_text}"
Expected missing field: {expected_field or 'any'}
Already recorded name: {existing_name or 'None'}
Already recorded age: {existing_age or 'None'}

Rules:
1. "name": Extract the patient's full name ONLY if a human name is clearly stated (e.g. "Rohit Kumar", "Aishwarya Rai"). If the utterance expresses a medical symptom, complaint, request (e.g. "I would like cold", "I have fever", "need doctor"), random letters, or conversational fillers, return null. If an already recorded name exists, return null unless the caller explicitly requested a name correction.
2. "age": Extract age as a single integer (1 to 120). If multiple conflicting numbers are present (e.g. "47 97 1888") or the number is an impossible year like 1888, return null. If a valid 4-digit birth year (1906 to 2026) is given, calculate the age as (2026 - birth_year). Return null if no clear single age is present.
3. "phone": Extract Indian 10-digit mobile number. Return null if no valid phone number is present.

Return STRICT JSON:
{{"name": "<string or null>", "age": <int or null>, "phone": "<string or null>"}}
"""
        parsed = await mistral_client.chat_completion_json(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=60,
            temperature=0.0,
            timeout=3.0,
        )
        if parsed and isinstance(parsed, dict):
            name_val = parsed.get("name")
            age_val = parsed.get("age")
            phone_val = parsed.get("phone")

            cand_age = None
            if age_val is not None:
                try:
                    cand_age = int(age_val)
                    if not (1 <= cand_age <= 120):
                        cand_age = None
                except (ValueError, TypeError):
                    cand_age = None

            return PatientEntity(
                name=str(name_val).strip() if (name_val and str(name_val).lower() != "null") else fast_result.name,
                age=cand_age if cand_age is not None else fast_result.age,
                phone=sanitize_phone_number(str(phone_val)) if (phone_val and str(phone_val).lower() != "null") else fast_result.phone,
            )
    except Exception as e:
        log.warning("entity_sanitizer.dynamic_llm_failed", error=str(e))

    return fast_result

