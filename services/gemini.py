import asyncio
import json
import os
from typing import Any

import google.generativeai as genai

VALID_ACTIONS = {
    "NONE",
    "QUALIFIED",
    "SEND_PROPERTY",
    "BOOK_SITE_VISIT",
    "SUGGEST_HANDOFF",
    "NO_MATCH",
    "UNQUALIFIED",
}
VALID_BHK = {"1BHK", "2BHK", "3BHK", "plot", "commercial", None}
VALID_PURPOSE = {"buy", "rent", "invest", None}
VALID_TIMELINE = {"immediate", "1-3 months", "3-6 months", "just looking", None}

MODEL_CHAIN = ["gemini-2.0-flash", "gemini-1.5-flash", None]
BACKOFF_SECONDS = [1, 2, 4]
_is_genai_configured = False

FIELD_FALLBACK_QUESTIONS = {
    "purpose": [
        "Aap buy ke liye dekh rahe ho, rent ke liye ya investment ke liye?",
        "Perfect, aapka purpose bata do please — buy, rent ya invest?",
        "Samajh gayi, yeh property aap khud ke liye lena chahte ho ya investment/rent ke liye?",
    ],
    "bhk_preference": [
        "Aapko 1BHK, 2BHK ya 3BHK mein kya chahiye?",
        "BHK preference bata do please — 1, 2 ya 3BHK?",
        "Thik hai, aap kitne BHK ka option dekhna chahenge?",
    ],
    "budget": [
        "Aapka approximate budget range kitna rahega lakh mein?",
        "Budget bata do please, jaise 40 se 60 lakh ke beech.",
        "Great, budget range share kar do taaki exact options bhej sakun.",
    ],
    "preferred_area": [
        "Nashik mein kaunsa area prefer karoge?",
        "Aapki preferred locality kaunsi hai Nashik mein?",
        "Kis side mein dekh rahe ho — area naam bata do please.",
    ],
    "timeline": [
        "Kab tak final karna chahoge — immediate, 1-3 months ya 3-6 months?",
        "Aapka purchase/rent timeline kya hai?",
        "Expected timeline bata do please, us hisaab se options shortlist karungi.",
    ],
}


def get_missing_fields(lead: dict) -> list[str]:
    missing: list[str] = []
    if not lead.get("purpose"):
        missing.append("purpose")
    if not lead.get("bhk_preference"):
        missing.append("bhk_preference")
    if not lead.get("budget_min") or not lead.get("budget_max"):
        missing.append("budget")
    if not lead.get("preferred_area"):
        missing.append("preferred_area")
    if not lead.get("timeline"):
        missing.append("timeline")
    return missing


def build_static_fallback_response(lead: dict) -> dict[str, Any]:
    missing = get_missing_fields(lead)
    if not missing:
        return {
            "reply": "Main ek second mein property details check karke batati hoon 😊",
            "action": "QUALIFIED",
            "property_id": None,
            "confidence": "low",
            "extracted_data": {
                "name": None,
                "purpose": None,
                "bhk_preference": None,
                "budget_min": None,
                "budget_max": None,
                "preferred_area": None,
                "timeline": None,
            },
        }

    field = missing[0]
    idx = int(lead.get("follow_up_count", 0)) % 3
    reply = FIELD_FALLBACK_QUESTIONS[field][idx]
    return {
        "reply": reply,
        "action": "NONE",
        "property_id": None,
        "confidence": "low",
        "extracted_data": {
            "name": None,
            "purpose": None,
            "bhk_preference": None,
            "budget_min": None,
            "budget_max": None,
            "preferred_area": None,
            "timeline": None,
        },
    }


def validate_llm_response(raw_text: str) -> dict[str, Any] | None:
    try:
        data = json.loads(raw_text)
        if not isinstance(data.get("reply"), str) or not data["reply"].strip():
            return None
        if data.get("action") not in VALID_ACTIONS:
            return None
        if data.get("property_id") is not None and not isinstance(data.get("property_id"), int):
            return None

        extracted = data.get("extracted_data") or {}
        if extracted.get("bhk_preference") not in VALID_BHK:
            return None
        if extracted.get("purpose") not in VALID_PURPOSE:
            return None
        if extracted.get("timeline") not in VALID_TIMELINE:
            return None

        budget_min = extracted.get("budget_min")
        budget_max = extracted.get("budget_max")
        if budget_min is not None and budget_max is not None and budget_min > budget_max:
            extracted["budget_min"], extracted["budget_max"] = budget_max, budget_min
        data["extracted_data"] = extracted
        return data
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def ensure_genai_configured() -> None:
    global _is_genai_configured
    if _is_genai_configured:
        return

    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY")

    genai.configure(api_key=api_key)
    _is_genai_configured = True


async def call_gemini(model_name: str, prompt: str) -> str:
    ensure_genai_configured()
    model = genai.GenerativeModel(model_name)
    generation_config = {
        "temperature": 0.4,
        "max_output_tokens": 400,
        "response_mime_type": "application/json",
    }

    response = await model.generate_content_async(
        contents=prompt,
        generation_config=generation_config,
    )
    text = response.text if hasattr(response, "text") else ""
    if not text:
        raise RuntimeError("Empty LLM response")
    return text


async def call_llm_with_fallback(prompt: str, lead: dict) -> dict[str, Any]:
    for idx, model in enumerate(MODEL_CHAIN):
        if model is None:
            return build_static_fallback_response(lead)
        try:
            await asyncio.sleep(BACKOFF_SECONDS[idx] if idx > 0 else 0)
            raw = await call_gemini(model, prompt)
            validated = validate_llm_response(raw)
            if validated:
                return validated
        except Exception:
            continue
    return build_static_fallback_response(lead)
