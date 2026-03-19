import re
from typing import Any

BHK_PATTERNS = [
    (r"\b1\s*bhk\b", "1BHK"),
    (r"\b2\s*bhk\b", "2BHK"),
    (r"\b3\s*bhk\b", "3BHK"),
    (r"\bone\s*bhk\b", "1BHK"),
    (r"\btwo\s*bhk\b", "2BHK"),
    (r"\bthree\s*bhk\b", "3BHK"),
    (r"\b1\s*bedroom\b", "1BHK"),
    (r"\b2\s*bedroom\b", "2BHK"),
    (r"\b3\s*bedroom\b", "3BHK"),
    (r"\bplot\b", "plot"),
    (r"\bcommercial\b", "commercial"),
    (r"\bshop\b", "commercial"),
]

BUDGET_RANGE_PATTERN = r"(\d+)\s*(?:se|to|-)\s*(\d+)\s*(?:lakh|l\b|lac)"
BUDGET_SINGLE_PATTERN = r"(\d+)\s*(?:lakh|l\b|lac)"
BUDGET_RUPEE_PATTERN = r"₹\s*(\d+)"
BUDGET_K_PATTERN = r"(\d+)\s*k\b"

BUY_KEYWORDS = ["buy", "kharidna", "purchase", "lena hai"]
RENT_KEYWORDS = ["rent", "kiraya", "lease", "renting", "monthly"]
INVEST_KEYWORDS = ["invest", "investment"]

NASHIK_AREAS = [
    "gangapur road",
    "nashik road",
    "college road",
    "satpur",
    "ambad",
    "indira nagar",
    "panchvati",
    "canada corner",
    "deolali",
    "cidco",
    "new nashik",
    "old nashik",
    "mhasrul",
    "trimbak road",
    "adgaon",
]

TIMELINE_KEYWORDS = {
    "immediate": ["immediately", "jaldi", "asap", "urgent", "abhi", "this month"],
    "1-3 months": ["1 month", "2 month", "3 month", "few months", "soon"],
    "3-6 months": ["3-6", "4 month", "5 month", "6 month"],
    "just looking": ["just looking", "exploring", "dekhna tha", "not urgent", "future"],
}


def _extract_bhk(text: str) -> str | None:
    for pattern, value in BHK_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return value
    return None


def _extract_budget(text: str) -> tuple[int | None, int | None]:
    text = text.lower()
    match = re.search(BUDGET_RANGE_PATTERN, text, re.IGNORECASE)
    if match:
        low = int(match.group(1))
        high = int(match.group(2))
        if low > high:
            low, high = high, low
        return low, high

    match = re.search(BUDGET_SINGLE_PATTERN, text, re.IGNORECASE)
    if match:
        value = int(match.group(1))
        return value, value

    match = re.search(BUDGET_RUPEE_PATTERN, text, re.IGNORECASE)
    if match:
        value = int(match.group(1))
        return value, value

    match = re.search(BUDGET_K_PATTERN, text, re.IGNORECASE)
    if match:
        thousands = int(match.group(1))
        lakhs = round(thousands / 100, 2)
        normalized = max(1, int(round(lakhs)))
        return normalized, normalized

    return None, None


def _extract_purpose(text: str) -> str | None:
    if any(keyword in text for keyword in INVEST_KEYWORDS):
        return "invest"
    if any(keyword in text for keyword in RENT_KEYWORDS):
        return "rent"
    if any(keyword in text for keyword in BUY_KEYWORDS):
        return "buy"
    return None


def _extract_area(text: str) -> str | None:
    for area in NASHIK_AREAS:
        if area in text:
            return area.title()
    return None


def _extract_timeline(text: str) -> str | None:
    for timeline, keywords in TIMELINE_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            return timeline
    return None


def extract_fields(message_text: str, lead: dict[str, Any]) -> dict[str, Any]:
    text = message_text.lower().strip()
    extracted: dict[str, Any] = {}

    if not lead.get("bhk_preference"):
        bhk = _extract_bhk(text)
        if bhk:
            extracted["bhk_preference"] = bhk

    if not lead.get("budget_min") or not lead.get("budget_max"):
        budget_min, budget_max = _extract_budget(text)
        if budget_min is not None and budget_max is not None:
            extracted["budget_min"] = budget_min
            extracted["budget_max"] = budget_max

    if not lead.get("purpose"):
        purpose = _extract_purpose(text)
        if purpose:
            extracted["purpose"] = purpose

    if not lead.get("preferred_area"):
        area = _extract_area(text)
        if area:
            extracted["preferred_area"] = area

    if not lead.get("timeline"):
        timeline = _extract_timeline(text)
        if timeline:
            extracted["timeline"] = timeline

    return extracted
