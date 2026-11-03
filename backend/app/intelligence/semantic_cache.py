"""
Semantic Caching Engine — Caches static clinic knowledge and FAQs in Redis.

Delivers <5ms response times for frequent clinic queries (fees, timings, address, parking,
facilities) while reducing LLM API token consumption to zero for informational inquiries.
"""
import hashlib
import json
import re
from typing import Optional, Tuple
import redis.asyncio as aioredis
import structlog
from app.config import get_settings

log = structlog.get_logger()
settings = get_settings()

# Canonical clinic knowledge base (Ground Truth)
CLINIC_KNOWLEDGE_BASE = {
    "fees": {
        "hi": "जनरल फिजिशियन की कंसल्टेशन फीस 500 रुपये है, और स्पेशलिस्ट डॉक्टर्स की फीस 800 से 1000 रुपये है। सभी यूपीआई, कार्ड्स और कैश स्वीकार्य हैं।",
        "en": "General Physician consultation fee is ₹500, and Specialist consultations are ₹800 to ₹1000. All UPI, cards, cash, and health insurance are accepted.",
    },
    "timings": {
        "hi": "क्लिनिक ओपीडी सोमवार से शनिवार सुबह 8:00 बजे से रात 8:00 बजे तक खुली है, और रविवार को सुबह 9:00 बजे से दोपहर 1:00 बजे तक। इमरजेंसी सेवाएं 24/7 उपलब्ध हैं।",
        "en": "Clinic OPD is open Monday to Saturday from 8:00 AM to 8:00 PM, and Sunday from 9:00 AM to 1:00 PM. Emergency services are available 24/7.",
    },
    "fees_and_timings": {
        "hi": "क्लिनिक सोमवार से शनिवार सुबह 8 बजे से रात 8 बजे तक खुला है। जनरल कंसल्टेशन की फीस 500 रुपये है।",
        "en": "The clinic is open Monday to Saturday from 8 AM to 8 PM. General consultation fee is ₹500.",
    },
    "location": {
        "hi": "सिटी मल्टीकेयर क्लिनिक 123 एमजी रोड, बैंगलोर में ट्रिनिटी मेट्रो स्टेशन के बिल्कुल पास स्थित है।",
        "en": "City MultiCare Clinic is located at 123 MG Road, Bangalore, adjacent to Trinity Metro Station.",
    },
    "parking": {
        "hi": "क्लिनिक में मरीजों के लिए निःशुल्क समर्पित ऑन-साइट पार्किंग उपलब्ध है।",
        "en": "Free dedicated on-site parking is available for all clinic patients.",
    },
    "facilities": {
        "hi": "क्लिनिक में 24/7 इन-हाउस फार्मेसी, डिजिटल एक्स-रे, ईसीजी, अल्ट्रासाउंड और पैथोलॉजी लैब की सुविधा एक ही छत के नीचे उपलब्ध है।",
        "en": "The clinic features an in-house 24/7 Pharmacy, digital X-Ray, ECG, ultrasound, and a full pathology diagnostic lab.",
    },
    "reputation": {
        "hi": "सिटी मल्टीकेयर क्लिनिक 10 विभागों में 30 अनुभवी डॉक्टरों के साथ बैंगलोर का प्रमुख केंद्र है, जिसकी मरीज संतुष्टि रेटिंग 4.8/5 है।",
        "en": "City MultiCare Clinic is a premier multi-specialty center with 30 certified specialists and a 4.8/5 patient satisfaction rating.",
    },
    "ai_identity": {
        "hi": "मैं प्रिया हूँ, सिटी मल्टीकेयर क्लिनिक की एआई वॉइस रिसेप्शनिस्ट। मैं अपॉइंटमेंट और क्लिनिक की जानकारी में आपकी सहायता करती हूँ।",
        "en": "I am Priya, the AI voice receptionist at City MultiCare Clinic, here to assist with appointment scheduling and clinic information.",
    },
    "home_visit": {
        "hi": "सिटी मल्टीकेयर क्लिनिक केवल क्लिनिक में इन-पर्सन ओपीडी परामर्श प्रदान करता है। हम घर पर विज़िट (Home Visit) की सुविधा नहीं देते हैं। हमारे सभी डॉक्टर क्लिनिक में परामर्श के लिए उपलब्ध हैं।",
        "en": "City MultiCare Clinic provides in-person outpatient consultations at our clinic only. We do not offer home visits or home consultations. Our doctors are available for in-person appointments at the clinic.",
    },
    "online_mode": {
        "hi": "सिटी मल्टीकेयर क्लिनिक में केवल क्लिनिक में आकर इन-पर्सन परामर्श की सुविधा है, ऑनलाइन या वीडियो कंसल्टेशन उपलब्ध नहीं है। आप क्लिनिक आकर डॉक्टर से परामर्श ले सकते हैं।",
        "en": "City MultiCare Clinic conducts in-person physical outpatient consultations at our clinic only, and does not offer online video or teleconsultations. All consultations take place at our clinic at 123 MG Road.",
    },
    "immediate_care": {
        "hi": "इमरजेंसी या तुरंत देखभाल के लिए हमारा 24/7 इमरजेंसी विभाग खुला है। सामान्य ओपीडी के लिए आज का सबसे पहला उपलब्ध स्लॉट बुक किया जा सकता है।",
        "en": "For urgent or immediate emergency medical care, our Casualty and Emergency desk is open 24/7 at the clinic. For regular outpatient consultations, appointments are scheduled for the earliest open OPD slot today.",
    },
}

FAQ_INTENT_PATTERNS = [
    (
        "home_visit",
        r"(?:\b(?:home\s+visit|come\s+to\s+(?:my\s+)?home|ghar\s+(?:pe|par|aake|aana|aane|aaya|aao|aa\s+sakta|a\s+sakta|bhejo|checkup)|home\s+consultation|home\s+checkup|home\s+care|aane\s+ki\s+halat\s+mein\s+nahi|clinic\s+nahi\s+aa\s+sakta|bedridden)\b|घर\s+पर|घर\s+आकर|घर\s+आ\s+सकते|आने\s+की\s+हालत)",
    ),
    (
        "online_mode",
        r"(?:\b(?:online\s+mode|online\s+consultation|video\s+call|teleconsultation|telemedicine|phone\s+consultation|video\s+consultation)\b|ऑनलाइन|वीडियो\s+कॉल)",
    ),
    (
        "immediate_care",
        r"(?:\b(?:now\s+right\s+now|right\s+now|immediately|urgent|urgently|abhi\s+ke\s+abhi|turant)\b|तुरंत|अभी\s+के\s+अभी)",
    ),
    (
        "fees_and_timings",
        r"(?:fees?\s*(?:aur|and|or|ya)\s*timings?|timings?\s*(?:aur|and|or|ya)\s*fees?|फीस\s*और\s*समय)",
    ),
    (
        "fees",
        r"(?:\b(?:fees?|charges?|consultation\s+fee|consultation\s+charge|cost|rate)\b|फीस|फिस|शुल्क|चार्ज|खर्च|खर्चा|पैसे|रुपये|kitne\s+paise|kitna\s+charge|how\s+much\s+fee|doctor\s+ki\s+fees|dr\s+ki\s+fees)",
    ),
    (
        "timings",
        r"(?:\b(?:timing|timings|working\s+hours|opening\s+time|closing\s+time)\b|kab\s+khulta|kab\s+band|sunday\s+ko|sunday\s+open|समय|टाइम|टाइमिंग|कब\s+खुलता|कब\s+बंद)",
    ),
    (
        "location",
        r"(?:\b(?:address|location|landmark|directions?)\b|kahan\s+hai|kahan\s+aana|kaha\s+hai|where\s+is|metro\s+station|पता|एड्रेस|रास्ता|लोकेशन|स्थान|कहाँ\s+आना)",
    ),
    (
        "parking",
        r"(?:\b(?:parking|car\s+parking|vehicle)\b|parking\s+hai|gadi\s+khadi|पार्किंग)",
    ),
    (
        "facilities",
        r"(?:\b(?:pharmacy|medical\s+store|xray|x\s*ray|ecg|ultrasound|blood\s+test|lab\s+test|pathology|facilities)\b|दवा|दवाई|मेडिकल|जांच|टेस्ट)",
    ),
    (
        "reputation",
        r"(?:\b(?:reviews?|ratings?|reputation|experienced|trusted)\b|acha\s+hai|kaisa\s+clinic|कैसा\s+क्लिनिक|अच्छा\s+क्लिनिक|भरोसेमंद)",
    ),
    (
        "ai_identity",
        r"(?:\b(?:who\s+are\s+you|are\s+you\s+ai|are\s+you\s+robot|real\s+person)\b|aap\s+kaun\s+ho|tum\s+kaun\s+ho|आप\s+कौन\s+हो|रोबोट|इंसान)",
    ),
]


class SemanticCache:
    """
    Redis-backed semantic FAQ cache for City MultiCare Clinic.
    """
    def __init__(self, redis_url: str | None = None):
        self.redis_url = redis_url or settings.redis_url
        self._redis_client: Optional[aioredis.Redis] = None

    async def _get_redis(self) -> Optional[aioredis.Redis]:
        if self._redis_client is None:
            try:
                self._redis_client = aioredis.from_url(
                    self.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                    socket_connect_timeout=2.0,
                )
            except Exception as exc:
                log.warning("semantic_cache.redis_connection_failed", error=str(exc))
                return None
        return self._redis_client

    def match_faq_topic(self, user_text: str) -> Optional[str]:
        """Matches a user message to a known clinic FAQ topic."""
        if not user_text:
            return None
        t_clean = user_text.lower().strip()
        for topic, pattern in FAQ_INTENT_PATTERNS:
            if re.search(pattern, t_clean, re.IGNORECASE):
                return topic
        return None

    async def get_cached_response(self, topic: str, language: str = "hi") -> Optional[str]:
        """
        Retrieves cached FAQ answer from Redis with fallback to in-memory knowledge base.
        """
        lang = "hi" if language == "hi" else "en"
        cache_key = f"faq_cache:{topic}:{lang}"

        # 1. Attempt Redis read
        try:
            r = await self._get_redis()
            if r:
                cached = await r.get(cache_key)
                if cached:
                    return cached
        except Exception as exc:
            log.warning("semantic_cache.read_error", error=str(exc))

        # 2. In-memory lookup & populate Redis
        knowledge = CLINIC_KNOWLEDGE_BASE.get(topic, {})
        answer = knowledge.get(lang) or knowledge.get("en")
        if answer:
            try:
                r = await self._get_redis()
                if r:
                    await r.set(cache_key, answer, ex=86400)  # 24-hr TTL
            except Exception:
                pass
            return answer

        return None


# Global semantic cache instance
semantic_cache = SemanticCache()
