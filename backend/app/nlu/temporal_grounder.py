"""
Temporal Grounder — Anchors natural language date and time references to exact IST calendar dates.

Uses dateparser with Asia/Kolkata timezone context and Hinglish colloquial vocabulary mapping.
Eliminates brittle regexes for date extraction.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple
import pytz
import structlog
from dateparser.search import search_dates

log = structlog.get_logger()

IST_TZ = pytz.timezone("Asia/Kolkata")

WEEKDAY_HI_MAP = {
    0: ("Somwar", "सोमवार", "Monday"),
    1: ("Mangalwar", "मंगलवार", "Tuesday"),
    2: ("Budhwar", "बुधवार", "Wednesday"),
    3: ("Guruwar", "गुरुवार", "Thursday"),
    4: ("Shukrawar", "शुक्रवार", "Friday"),
    5: ("Shaniwar", "शनिवार", "Saturday"),
    6: ("Ravivar", "रविवार", "Sunday"),
}

# Hinglish & Devanagari phonetic and slang mappings for dateparser
HINGLISH_TEMPORAL_MAP = {
    "cal": "tomorrow",
    "kal": "tomorrow",
    "कल": "tomorrow",
    "parso": "in 2 days",
    "parson": "in 2 days",
    "परसों": "in 2 days",
    "परसो": "in 2 days",
    "tarso": "in 3 days",
    "तरसों": "in 3 days",
    "aaj": "today",
    "आज": "today",
    "agle din": "tomorrow",
    "agle hafte": "next week",
    "somwar": "monday",
    "somvaar": "monday",
    "सोमवार": "monday",
    "mangalwar": "tuesday",
    "mangalvaar": "tuesday",
    "मंगलवार": "tuesday",
    "budhwar": "wednesday",
    "budhvaar": "wednesday",
    "बुधवार": "wednesday",
    "guruwar": "thursday",
    "guruvaar": "thursday",
    "गुरुवार": "thursday",
    "veervar": "thursday",
    "वीरवार": "thursday",
    "shukrawar": "friday",
    "shukravaar": "friday",
    "शुक्रवार": "friday",
    "shaniwar": "saturday",
    "shanivar": "saturday",
    "शनिवार": "saturday",
    "ravivar": "sunday",
    "रविवार": "sunday",
    "itwar": "sunday",
    "इतवार": "sunday",
    "tarikh": "th",
    "tareekh": "th",
    "tariq": "th",
    "तारीख": "th",
    "तारीख़": "th",
}


@dataclass
class TemporalGrounding:
    target_date: date
    day_label_hi: str
    day_label_en: str
    is_today: bool
    is_tomorrow: bool
    time_str: Optional[str] = None
    raw_match: Optional[str] = None


def get_current_ist_now() -> datetime:
    """Returns current datetime in IST."""
    return datetime.now(IST_TZ)


def get_current_ist_date() -> date:
    """Returns current date in IST."""
    return get_current_ist_now().date()


def ground_temporal_phrase(user_text: str) -> Optional[TemporalGrounding]:
    """
    Parses natural language date and time references in English, Hindi (Devanagari),
    or Hinglish (Latin script) and grounds them strictly to an exact IST date.
    """
    if not user_text or not user_text.strip():
        return None

    now_ist = get_current_ist_now()
    today_ist = now_ist.date()
    text_lower = user_text.lower().strip()

    # Pre-normalize dotted time markers and common ASR slot confusions
    text_lower = re.sub(r"\bp\.?\s*m\.?\b", "pm", text_lower, flags=re.IGNORECASE)
    text_lower = re.sub(r"\ba\.?\s*m\.?\b", "am", text_lower, flags=re.IGNORECASE)
    text_lower = re.sub(r"\b(a\s+)?lot\s+(of|at|for)\b", "slot \\2", text_lower, flags=re.IGNORECASE)

    # Fast-path for explicit relative day words (instant and 100% reliable)
    fast_target_d = None
    fast_raw = None
    if any(k in text_lower for k in ["parso", "parson", "परसों", "परसो", "day after tomorrow", "day after"]):
        fast_target_d = today_ist + timedelta(days=2)
        fast_raw = "parso"
    elif any(k in text_lower for k in ["tarso", "tarson", "तरसों", "तरसो"]):
        fast_target_d = today_ist + timedelta(days=3)
        fast_raw = "tarso"
    elif any(k in text_lower for k in ["kal", "cal", "कल", "tomorrow", "agle din"]):
        fast_target_d = today_ist + timedelta(days=1)
        fast_raw = "kal"
    elif any(k in text_lower for k in ["aaj", "आज", "today", "abhi", "current day"]):
        fast_target_d = today_ist
        fast_raw = "aaj"

    if fast_target_d:
        is_today = (fast_target_d == today_ist)
        is_tomorrow = (fast_target_d == today_ist + timedelta(days=1))
        is_day_after = (fast_target_d == today_ist + timedelta(days=2))
        weekday_idx = fast_target_d.weekday()
        wk_hi_translit, wk_hi_dev, wk_en = WEEKDAY_HI_MAP.get(
            weekday_idx, ("Somwar", "सोमवार", "Monday")
        )
        if is_today:
            label_hi = f"आज ({wk_hi_dev})"
            label_en = f"Today ({wk_en})"
        elif is_tomorrow:
            label_hi = f"कल ({wk_hi_dev})"
            label_en = f"Tomorrow ({wk_en})"
        elif is_day_after:
            label_hi = f"परसों ({wk_hi_dev})"
            label_en = f"Day After Tomorrow ({wk_en})"
        else:
            formatted_date_en = fast_target_d.strftime("%d %B")
            label_hi = f"{wk_hi_dev}, {formatted_date_en}"
            label_en = f"{wk_en}, {formatted_date_en}"

        time_str = None
        has_time_hint = any(
            t in text_lower for t in ["baje", "बजे", "pm", "am", ":", "o'clock", "noon", "morning", "evening", "subah", "sham", "dopahar", "सुबह", "शाम", "दोपहर"]
        )
        if has_time_hint:
            m = re.search(r'(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)', text_lower, flags=re.IGNORECASE)
            if m:
                raw_t = m.group(1).strip()
                for fmt in ["%I:%M %p", "%I:%M%p", "%I %p", "%I%p", "%H:%M", "%I"]:
                    try:
                        parsed_t = datetime.strptime(raw_t.upper(), fmt)
                        time_str = parsed_t.strftime("%I:%M %p")
                        break
                    except ValueError:
                        pass
                if not time_str:
                    time_str = raw_t

        return TemporalGrounding(
            target_date=fast_target_d,
            day_label_hi=label_hi,
            day_label_en=label_en,
            is_today=is_today,
            is_tomorrow=is_tomorrow,
            time_str=time_str,
            raw_match=fast_raw,
        )

    # Pre-normalize Hinglish/Hindi tokens to standard tokens for dateparser
    normalized_words = []
    for word in text_lower.split():
        clean_w = word.strip(".,?!:;\"'")
        mapped = HINGLISH_TEMPORAL_MAP.get(clean_w, clean_w)
        normalized_words.append(mapped)

    normalized_text = " ".join(normalized_words)

    # Dateparser search with future preference anchored to IST
    settings = {
        "RELATIVE_BASE": now_ist.replace(tzinfo=None),
        "PREFER_DATES_FROM": "future",
        "TIMEZONE": "Asia/Kolkata",
        "RETURN_AS_TIMEZONE_AWARE": False,
    }

    try:
        matches = search_dates(
            normalized_text,
            settings=settings,
            languages=["en", "hi"],
        )
    except Exception as exc:
        log.warning("temporal_grounder.search_failed", error=str(exc))
        matches = None

    if not matches:
        return None

    # Filter out spurious matches (like standalone small numbers that aren't dates)
    for raw_match_str, parsed_dt in matches:
        target_d = parsed_dt.date()

        # Check if caller explicitly mentioned a date or day of week
        has_explicit_date_hint = any(
            w in text_lower for w in [
                "kal", "cal", "कल", "tomorrow", "parso", "parson", "परसों", "परसो", "tarso", "तरसों",
                "next week", "agle hafte", "somwar", "mangalwar", "budhwar", "guruwar", "shukrawar", "shaniwar", "ravivar",
                "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
                "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
                "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "oct", "nov", "dec"
            ]
        )
        if not has_explicit_date_hint:
            # Caller only specified a time of day (e.g. '2:00 pm', 'schedule for 2 pm').
            # If this time on today_ist has already passed, advance to tomorrow.
            # If this time is still in the future today, target is today!
            time_part = parsed_dt.time()
            candidate_dt = datetime.combine(today_ist, time_part).replace(tzinfo=IST_TZ)
            if candidate_dt < now_ist:
                target_d = today_ist + timedelta(days=1)
            else:
                target_d = today_ist

        # If parsed date is in the past by more than 1 day, advance to future
        elif target_d < today_ist:
            if target_d.weekday() < today_ist.weekday():
                target_d = target_d + timedelta(days=7)
            elif (today_ist - target_d).days > 30:
                try:
                    target_d = date(today_ist.year + 1, target_d.month, target_d.day)
                except ValueError:
                    continue

        is_today = (target_d == today_ist)
        is_tomorrow = (target_d == today_ist + timedelta(days=1))
        is_day_after = (target_d == today_ist + timedelta(days=2))

        weekday_idx = target_d.weekday()
        wk_hi_translit, wk_hi_dev, wk_en = WEEKDAY_HI_MAP.get(
            weekday_idx, ("Somwar", "सोमवार", "Monday")
        )

        if is_today:
            label_hi = f"Aaj ({wk_hi_translit})"
            label_en = f"Today ({wk_en})"
        elif is_tomorrow:
            label_hi = f"Kal ({wk_hi_translit})"
            label_en = f"Tomorrow ({wk_en})"
        elif is_day_after:
            label_hi = f"Parso ({wk_hi_translit})"
            label_en = f"Day After Tomorrow ({wk_en})"
        else:
            formatted_date_en = target_d.strftime("%d %B")
            label_hi = f"{wk_hi_translit}, {formatted_date_en}"
            label_en = f"{wk_en}, {formatted_date_en}"

        time_str = None
        # Check if time was explicitly in user text (e.g. 2:30, 3 pm, 4 baje)
        has_time_hint = any(
            t in text_lower for t in ["baje", "pm", "am", ":", "o'clock", "noon", "morning", "evening", "subah", "sham", "dopahar"]
        )
        if has_time_hint:
            # In daytime clinic context (8:00 AM to 8:00 PM), hours 1 to 7 without explicit 'am' are PM
            p_hour = parsed_dt.hour
            if 1 <= p_hour <= 7 and not any(w in text_lower for w in ["am", "subah", "सुबह"]):
                parsed_dt = parsed_dt.replace(hour=p_hour + 12)
            time_str = parsed_dt.strftime("%I:%M %p")

        return TemporalGrounding(
            target_date=target_d,
            day_label_hi=label_hi,
            day_label_en=label_en,
            is_today=is_today,
            is_tomorrow=is_tomorrow,
            time_str=time_str,
            raw_match=raw_match_str,
        )

    return None
