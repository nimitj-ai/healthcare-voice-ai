"""
Speech Biasing & Phonetic Normalizer.

Biases Whisper ASR towards clinic domain terminology and resolves
phonetic transcription confusions in Indian English and Hinglish accents.
"""
import re

# Context prompt passed to Whisper ASR to bias vocabulary
WHISPER_PROMPT_BIAS = (
    "City MultiCare Clinic, Bangalore. Dr. Rajesh Verma, Dr. Priya Sharma, Dr. Alok Mishra, "
    "Dr. Sunita Rao, Dr. Vikram Mehta. General Medicine, Cardiology, Orthopedics, Pediatrics, "
    "Dermatology. Appointment booking, slot, hold slot, kal, aaj, parso, OPD timings, consultation fees."
)

# Common phonetic mishearings in Indian English/Hinglish speech
PHONETIC_CONFUSIONS = [
    (r"\b(cal)\b", "kal"),
    (r"\b(salts|stalls|stoles|slats)\b", "slots"),
    (r"\b(salt|stall|stole|slat)\b", "slot"),
    (r"\b(bok)\b", "book"),
    (r"\b(daktar|dakter)\b", "doctor"),
    (r"\b(apointment|apintment)\b", "appointment"),
    (r"\b(saksena)\b", "saxena"),
    (r"\b(गोल्ड|gold)\s*(aur|and|or|waala)?\s*(fevr|fever|bukhar|cough|khasi|sardi)\b", "cold \\2 \\3"),
    (r"\b(गोल्ड)\b", "कोल्ड"),
    (r"\b(a\s+)?lot\s+(of|at|for)\s+(\d{1,2}|time|today|tomorrow|kal|aaj)\b", "slot \\2 \\3"),
    (r"\b(p\.m\.|p\.m|pm\.)\b", "pm"),
    (r"\b(a\.m\.|a\.m|am\.)\b", "am"),
]


def normalize_speech_phonetics(raw_transcript: str) -> str:
    """
    Applies phonetic normalization to speech transcripts to eliminate common
    acoustic confusion without breaking natural language flow.
    e.g. 'cal ka salt book kar do' -> 'kal ka slot book kar do'
         'han mere ko batao kaun se stalls available hai' -> 'han mere ko batao kaun se slots available hai'
    """
    if not raw_transcript or not raw_transcript.strip():
        return ""

    text = raw_transcript.strip()
    for pattern, replacement in PHONETIC_CONFUSIONS:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    return text
