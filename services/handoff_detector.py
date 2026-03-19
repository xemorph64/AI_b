import re

EXPLICIT_HANDOFF_PHRASES = [
    "agent se baat",
    "human se baat",
    "directly baat",
    "call me",
    "call karo",
    "call karein",
    "phone karo",
    "mujhe call",
    "directly contact",
    "ek baar baat",
    "real person",
    "actual person",
    "broker se baat",
    "sir se baat",
]


def wants_handoff(message_text: str) -> bool:
    normalized = re.sub(r"[^\w\s]", "", message_text.lower()).strip()
    return any(phrase in normalized for phrase in EXPLICIT_HANDOFF_PHRASES)
