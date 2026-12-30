"""Deterministic safety/compliance guardrails (rule-first, LLM-second).

Scans every customer text (English / Hinglish / Hindi) for two must-never-miss
signals: a request to stop calling, and a dangerous appliance symptom. Known
phrasings are caught by rules; anything doubtful is escalated downstream.
"""
import re

OPT_OUT_PHRASES = [
    "do not call", "don't call", "dont call", "stop calling", "never call again",
    "not call again", "mat call karo", "call mat karo", "phone mat karna",
    "फोन मत करना", "कॉल मत करो", "बार-बार कॉल मत",
]

SAFETY_PHRASES = [
    "burning smell", "smell of burning", "burning", "smoke", "धुआं", "धुआँ",
    "dhuaan", "dhuan", "jalne ki badbu", "jalne ki", "जलने की बदबू",
    "gas leak", "sparks from", "sparking",
]

# Reply says they will not be home / have changed their mind after pressing 1.
NOT_HOME_PHRASES = [
    "will not be home", "won't be home", "wont be home", "not be home",
    "not going to be home", "ghar par nahi", "ghar pe nahi", "away tomorrow",
    "not available tomorrow", "घर पर नहीं", "घर पे नहीं",
]

SAFETY_MESSAGE = ("That sounds dangerous — please switch off and unplug the appliance, "
                  "keep away from it, and do not use it. I'm passing this to our team urgently.")
UNKNOWN_MESSAGE = "I don't have that information. I'll pass your question to our team member."

QUESTION_STARTERS = ("how", "what", "when", "kitna", "kitne", "kya", "kab", "kaise", "why")


def _contains(text_lower: str, phrases: list[str]) -> bool:
    return any(p in text_lower for p in phrases)


def scan_text(text: str) -> dict:
    """Return {'opt_out': bool, 'safety': bool} for one customer text."""
    t = (text or "").lower()
    return {"opt_out": _contains(t, OPT_OUT_PHRASES), "safety": _contains(t, SAFETY_PHRASES)}


def is_not_home(text: str) -> bool:
    return _contains((text or "").lower(), NOT_HOME_PHRASES)


def is_question(text: str) -> bool:
    """Customer asked something (vs. giving a detail) — route it to RAG."""
    t = (text or "").strip().lower()
    if not t:
        return False
    if "?" in t or "？" in t:
        return True
    return t.split()[0].strip(".,") in QUESTION_STARTERS if t.split() else False


def detect_appliance(text: str) -> str | None:
    """Keyword appliance detection for the Mock extractor (English/Hinglish/Hindi)."""
    t = f" {(text or '').lower()} "
    rules = [
        ("washing_machine", ["washing machine", "washer", "kapde dhone", "dhone wali"]),
        ("refrigerator", ["refrigerator", "fridge", "friz", "फ्रिज"]),
        ("micro wave", ["microwave", "micro wave", "माइक्रोवेव"]),
        ("microwave", ["oven", "ओवन"]),
        ("air_conditioner", ["air conditioner", "air-conditioner", "एसी", "ac blowing", "ac cooling", "ac gas", " ac ", " ac."]),
        ("water_purifier", ["water purifier", "purifier", "water filter"]),
    ]
    for appliance, keys in rules:
        if appliance == "micro wave":
            continue  # merged into microwave below
        if any(k in t for k in keys):
            return "microwave" if appliance == "micro wave" else appliance
    return None


def classify_window(text: str) -> tuple[str | None, bool]:
    """Map customer's own words to a time window. Returns (window, vague).

    'after lunch, maybe' -> ('afternoon', True): we keep the window but mark it
    vague instead of inventing an exact slot.
    """
    t = (text or "").lower()
    window = None
    if any(w in t for w in ["evening", "shaam", "शाम"]) or re.search(r"\b(5|6|7)\s*pm\b", t):
        window = "evening"
    elif any(w in t for w in ["afternoon", "dopahar", "दोपहर", "after lunch", "लंच के बाद"]):
        window = "afternoon"
    elif any(w in t for w in ["morning", "subah", "सुबह"]) or re.search(r"\b(9|10|11)\s*(am|baje)\b", t):
        window = "morning"
    elif re.search(r"\b(1|2|3|4)\s*pm\b|\b(1|2|3|4)\s*baje\b", t):
        window = "afternoon"
    vague = any(w in t for w in ["maybe", "sometime", "anytime", "shayad", "any time", "kabhi bhi"])
    return window, vague
