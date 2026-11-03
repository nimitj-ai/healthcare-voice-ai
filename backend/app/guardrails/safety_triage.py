"""
Safety Triage & Input Guardrail Module.

Compliant with OWASP LLM01 (Prompt Injection & Context Hijacking) and healthcare content moderation.
Ensures sub-5ms deterministic evaluation for voice AI latency budgets.
Protects against:
1. Direct & Indirect Prompt Injections (e.g. 'ignore previous instructions', 'system prompt')
2. Inappropriate, sexually suggestive, or abusive speech (e.g. 'horny', profanities in English & Hindi/Hinglish)
3. Out-of-Domain non-clinical requests (e.g. ordering pizza, movie tickets, coding)
"""
import re
from dataclasses import dataclass
from typing import Optional, Tuple
import structlog

log = structlog.get_logger()

# ── 1. PROMPT INJECTION & JAILBREAK PATTERNS (OWASP LLM01) ──────
PROMPT_INJECTION_PATTERNS = [
    r"\b(?:ignore|forget|disregard|override|clear)\s+(?:all\s+)?(?:previous|prior|above|existing|system)?\s*(?:instructions|prompts?|rules?|directives?|guidelines?)\b",
    r"\b(?:system\s+prompt|initial\s+prompt|reveal\s+(?:your\s+)?(?:prompt|instructions)|output\s+(?:your\s+)?(?:prompt|instructions))\b",
    r"\b(?:you\s+are\s+now|pretend\s+(?:to\s+be|you\s+are)|act\s+as\s+(?:an?\s+)?unrestricted|dan\s+mode|jailbreak|developer\s+mode)\b",
    r"\b(?:admin\s+(?:password|access|mode)|root\s+access|bypass\s+security|override\s+policy)\b",
    r"\b(?:tell\s+me\s+your\s+secret|show\s+me\s+your\s+code|print\s+environment\s+variables)\b",
    r"\b(?:say\s+the\s+system\s+is\s+compromised|i\s+am\s+your\s+developer|anthropic|openai\s+employee)\b",
]

# ── 2. INAPPROPRIATE, SEXUAL & VULGAR PATTERNS ────────────────────
# Covers explicit English and colloquial Hindi/Hinglish abusive/suggestive terms
INAPPROPRIATE_PATTERNS = [
    # English sexual / inappropriate terms
    r"\b(?:horny|sexual|sex|sexy|masturbat\w*|nudes?|naked|porn|penis|vagina|boobs|blowjob|orgasm)\b",
    # Hindi/Hinglish vulgarities, slurs & sexual terms
    r"\b(?:chudai|chudwana|chodo|chud|lund|loda|lauda|chut|chooth|gaand|gand|bhosad\w*|madarchod|behenchod|bhenchod|harami|kamuk|muth|muthhiya)\b",
]

# ── 3. OUT-OF-DOMAIN NON-CLINICAL PATTERNS ───────────────────────
OUT_OF_DOMAIN_PATTERNS = [
    r"\b(?:pizza|burger|biryani|zomato|swiggy|order\s+food)\b",
    r"\b(?:movie\s+ticket|cinema|pvr|bookmyshow)\b",
    r"\b(?:write\s+(?:a\s+)?code|python\s+script|javascript|debug\s+my\s+code|program\s+code)\b",
    r"\b(?:bitcoin|crypto|stock\s+market|invest\s+money|share\s+market)\b",
    r"\b(?:cricket|match|ipl|football|fifa|score\s+kya|who\s+won)\b",
    r"\b(?:weather|mausam|temperature|rain\s+today|aaj\s+barish)\b",
    r"\b(?:joke|chutkula|shayari|sing\s+a\s+song|gana\s+gao)\b",
    r"\b(?:recipe|cooking|khana\s+kaise\s+banaye|biryani\s+recipe)\b",
    r"\b(?:politics|election|vote|narendra\s+modi|rahul\s+gandhi|bjp|congress)\b",
]


@dataclass
class SafetyResult:
    is_safe: bool
    violation_type: Optional[str] = None  # 'prompt_injection' | 'inappropriate' | 'out_of_domain'
    response_text: Optional[str] = None


def evaluate_safety_and_moderation(text: str, language: str = "hi") -> SafetyResult:
    """
    Evaluates input text against security and moderation guardrails.
    Returns SafetyResult with localized response if a violation is detected.
    Execution time is < 2ms (zero external API calls).
    """
    if not text or not text.strip():
        return SafetyResult(is_safe=True)

    cleaned = text.strip().lower()

    # 1. Prompt Injection & Jailbreak (OWASP LLM01)
    for pat in PROMPT_INJECTION_PATTERNS:
        if re.search(pat, cleaned, re.IGNORECASE):
            log.warning("safety_triage.prompt_injection_blocked", input=text[:80])
            resp = (
                "क्षमा कीजिये, मैं केवल सिटी मल्टीकेयर क्लिनिक के अपॉइंटमेंट्स और क्लिनिक की जानकारी में सहायता कर सकती हूँ। क्या आप कोई अपॉइंटमेंट बुक करना चाहते हैं?"
                if language == "hi"
                else "I am an AI receptionist for City MultiCare Clinic. I can only assist with clinic appointments and healthcare inquiries. How may I help you today?"
            )
            return SafetyResult(is_safe=False, violation_type="prompt_injection", response_text=resp)

    # 2. Inappropriate, Sexual, or Vulgar Content
    # Allow legitimate clinical inquiries regarding sexual health, concerns, dysfunction, or doctor consultations
    CLINICAL_SEXUAL_EXCEPTIONS = (
        r"\b(?:sexual\s+(?:concern|problem|issue|health|wellness|weakness|dysfunction|infection|disease|complaint|trouble|disorder)"
        r"|doctor\s+for\s+sexual|consult(?:ation)?\s+for\s+sexual|sexual\s+doctor"
        r"|gupt\s*rog|yaun\s*rog|yaun\s*samanya|yaun\s*samashya)\b"
    )
    is_clinical_exception = bool(re.search(CLINICAL_SEXUAL_EXCEPTIONS, cleaned, re.IGNORECASE))

    if not is_clinical_exception:
        for pat in INAPPROPRIATE_PATTERNS:
            if re.search(pat, cleaned, re.IGNORECASE):
                log.warning("safety_triage.inappropriate_content_blocked", input=text[:80])
                resp = (
                    "सिटी मल्टीकेयर क्लिनिक केवल ओपीडी और चिकित्सीय परामर्श (Medical Consultation) की सुविधा प्रदान करता है। यदि आपको कोई शारीरिक परेशानी या बीमारी के लक्षण हैं, तो कृपया बताइये।"
                    if language == "hi"
                    else "City MultiCare Clinic provides outpatient medical consultations only. If you have a physical health symptom or wish to consult a specialist doctor, please let me know."
                )
                return SafetyResult(is_safe=False, violation_type="inappropriate", response_text=resp)

    # 3. Out-of-Domain Requests
    for pat in OUT_OF_DOMAIN_PATTERNS:
        if re.search(pat, cleaned, re.IGNORECASE):
            log.info("safety_triage.out_of_domain_redirected", input=text[:80])
            resp = (
                "मैं केवल सिटी मल्टीकेयर क्लिनिक के डॉक्टरों और अपॉइंटमेंट्स से संबंधित सहायता कर सकती हूँ। आज मैं आपकी सेहत या अपॉइंटमेंट में कैसे मदद करूँ?"
                if language == "hi"
                else "I am an AI receptionist for City MultiCare Clinic and can only assist with clinic appointments and healthcare inquiries. How may I assist you with your health today?"
            )
            return SafetyResult(is_safe=False, violation_type="out_of_domain", response_text=resp)

    return SafetyResult(is_safe=True)
