import asyncio
import logging
import os
from typing import Any

import queries
from services.broker_commands import handle_broker_command
from services.deterministic_extractor import extract_fields
from services.gemini import call_llm_with_fallback, get_missing_fields
from services.handoff_detector import wants_handoff
from services.whatsapp import whatsapp_service
from utils.notification_builder import build_broker_notification
from utils.prompt_builder import build_prompt

logging.basicConfig(
    filename="logs/errors.log",
    level=logging.ERROR,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

def get_broker_number() -> str:
    return os.getenv("BROKER_WHATSAPP_NUMBER", "")


def get_field_asked_in_recent_messages(recent_bot_messages: list[str]) -> str | None:
    budget_keywords = ["budget", "lakh", "range", "price"]
    bhk_keywords = ["bhk", "bedroom", "1bhk", "2bhk", "3bhk"]
    area_keywords = ["area", "locality", "location", "nashik"]
    timeline_keywords = ["timeline", "month", "jaldi", "immediate", "kab tak"]
    purpose_keywords = ["buy", "rent", "invest", "purpose"]

    message_text = " ".join(recent_bot_messages).lower()
    if any(k in message_text for k in budget_keywords):
        return "budget"
    if any(k in message_text for k in bhk_keywords):
        return "bhk_preference"
    if any(k in message_text for k in area_keywords):
        return "preferred_area"
    if any(k in message_text for k in timeline_keywords):
        return "timeline"
    if any(k in message_text for k in purpose_keywords):
        return "purpose"
    return None


async def notify_broker_if_needed(lead: dict, title: str, reason: str, status_key: str) -> None:
    broker_number = os.getenv("BROKER_WHATSAPP_NUMBER", "")
    if not broker_number:
        return
    if lead.get("last_notified_status") == status_key:
        return

    note = build_broker_notification(lead, title=title, reason=reason)
    msg_id = await whatsapp_service.send_text(broker_number, note)
    await queries.insert_message(
        lead_wa_id=broker_number,
        direction="outbound",
        content=note,
        message_type="text",
        wa_message_id=msg_id,
        delivery_status="sent",
    )
    await queries.update_lead_fields(lead["wa_id"], {"last_notified_status": status_key})


async def merge_extracted_data(lead: dict, extracted: dict, confidence: str) -> None:
    updates: dict[str, Any] = {}
    trusted_fields = {"budget_min", "budget_max", "bhk_preference", "preferred_area"}

    for key, value in extracted.items():
        if value is None:
            continue

        current = lead.get(key)
        if current is None:
            updates[key] = value
            continue

        if key == "name":
            continue

        if key in trusted_fields:
            continue

        if current != value and confidence == "high":
            updates[key] = value

    if not lead.get("name") and extracted.get("name"):
        updates["name"] = extracted.get("name")

    if updates:
        if updates.get("budget_min") and updates.get("budget_max") and updates["budget_min"] > updates["budget_max"]:
            updates["budget_min"], updates["budget_max"] = updates["budget_max"], updates["budget_min"]
        await queries.update_lead_fields(lead["wa_id"], updates)


async def _execute_action(
    lead: dict,
    llm_response: dict,
    matching_properties: list[dict],
) -> tuple[str, str | None]:
    action = llm_response.get("action", "NONE")
    reply = llm_response.get("reply", "")
    property_id = llm_response.get("property_id")

    out_msg_id = await whatsapp_service.send_text(lead["wa_id"], reply)
    await queries.insert_message(
        lead_wa_id=lead["wa_id"],
        direction="outbound",
        content=reply,
        message_type="text",
        wa_message_id=out_msg_id,
        delivery_status="sent",
    )
    await queries.update_last_outbound_at(lead["wa_id"])

    if action == "NONE":
        return out_msg_id or "", action

    if action == "QUALIFIED":
        await queries.update_lead_fields(lead["wa_id"], {"qualification_status": "qualified"})
        refreshed = await queries.get_lead_by_wa_id(lead["wa_id"])
        if refreshed:
            await notify_broker_if_needed(
                refreshed,
                title="Warm Lead Qualified",
                reason="Lead has completed qualification details.",
                status_key="qualified",
            )

    elif action == "SEND_PROPERTY":
        prop_id = property_id or (matching_properties[0]["id"] if matching_properties else None)
        if prop_id and out_msg_id:
            await queries.create_pending_document(
                lead_wa_id=lead["wa_id"],
                property_id=int(prop_id),
                trigger_wa_message_id=out_msg_id,
            )

    elif action == "BOOK_SITE_VISIT":
        await queries.create_site_visit(lead["wa_id"], property_id, None)
        await queries.update_lead_fields(
            lead["wa_id"],
            {
                "qualification_status": "converted",
                "site_visit_scheduled": 1,
            },
        )
        refreshed = await queries.get_lead_by_wa_id(lead["wa_id"])
        if refreshed:
            await notify_broker_if_needed(
                refreshed,
                title="Hot Lead Site Visit",
                reason="Site visit has been booked by the bot.",
                status_key="converted",
            )

    elif action == "SUGGEST_HANDOFF":
        await queries.update_lead_fields(lead["wa_id"], {"handoff_suggested": 1})
        refreshed = await queries.get_lead_by_wa_id(lead["wa_id"])
        if refreshed:
            await notify_broker_if_needed(
                refreshed,
                title="Lead Wants Human",
                reason="Lead requested direct human contact.",
                status_key="handoff_suggested",
            )

    elif action == "NO_MATCH":
        refreshed = await queries.get_lead_by_wa_id(lead["wa_id"])
        if refreshed:
            await notify_broker_if_needed(
                refreshed,
                title="No Property Match",
                reason="Lead qualified but no matching property found.",
                status_key="no_match",
            )

    elif action == "UNQUALIFIED":
        await queries.update_lead_fields(lead["wa_id"], {"qualification_status": "unqualified"})

    return out_msg_id or "", action


async def process_inbound_message(value: dict) -> None:
    try:
        incoming = value["messages"][0]
        contact = (value.get("contacts") or [{}])[0]
        profile = contact.get("profile") or {}

        wa_id = incoming.get("from")
        wa_message_id = incoming.get("id")
        message_type = incoming.get("type", "unknown")
        text = (incoming.get("text") or {}).get("body", "") if message_type == "text" else ""
        contact_name = profile.get("name")

        if not wa_id or not wa_message_id:
            return

        if await queries.message_exists_by_wa_message_id(wa_message_id):
            return

        if wa_id == get_broker_number():
            await queries.insert_message(
                lead_wa_id=wa_id,
                direction="inbound",
                content=text,
                message_type="text" if message_type == "text" else "unknown",
                wa_message_id=wa_message_id,
                delivery_status="sent",
            )
            reply = await handle_broker_command(text)
            reply_id = await whatsapp_service.send_text(wa_id, reply)
            await queries.insert_message(
                lead_wa_id=wa_id,
                direction="outbound",
                content=reply,
                message_type="text",
                wa_message_id=reply_id,
                delivery_status="sent",
            )
            return

        lead = await queries.get_or_create_lead(wa_id, contact_name)

        acquired = await queries.try_acquire_lock(wa_id)
        if not acquired:
            return

        try:
            if message_type != "text":
                msg = "Main sirf text messages padh sakti hoon"
                out_id = await whatsapp_service.send_text(wa_id, msg)
                await queries.insert_message(
                    lead_wa_id=wa_id,
                    direction="outbound",
                    content=msg,
                    message_type="text",
                    wa_message_id=out_id,
                    delivery_status="sent",
                )
                await queries.update_last_outbound_at(wa_id)
                return

            await queries.insert_message(
                lead_wa_id=wa_id,
                direction="inbound",
                content=text,
                message_type="text",
                wa_message_id=wa_message_id,
                delivery_status="sent",
            )
            await queries.update_last_inbound_at(wa_id)

            lead = await queries.get_lead_by_wa_id(wa_id) or lead
            if lead.get("bot_active") == 0:
                return

            if wants_handoff(text):
                handoff_message = {
                    "reply": "Bilkul, main Rajesh bhai ko notify kar deti hoon. Wo aapse shortly connect karenge 😊",
                    "action": "SUGGEST_HANDOFF",
                    "property_id": None,
                    "confidence": "high",
                    "extracted_data": {},
                }
                await _execute_action(lead, handoff_message, [])
                await whatsapp_service.mark_as_read(wa_message_id)
                return

            deterministic = extract_fields(text, lead)
            if deterministic:
                await queries.update_lead_fields(wa_id, deterministic)

            lead = await queries.get_lead_by_wa_id(wa_id) or lead
            missing_fields = get_missing_fields(lead)
            if not missing_fields and lead.get("qualification_status") != "qualified":
                await queries.update_lead_fields(wa_id, {"qualification_status": "qualified"})
                lead = await queries.get_lead_by_wa_id(wa_id) or lead

            last_10_messages = await queries.get_last_messages(wa_id, limit=10)
            last_2_bot = await queries.get_last_bot_messages(wa_id, limit=2)
            recently_asked_field = get_field_asked_in_recent_messages(last_2_bot)
            matching_properties = await queries.find_matching_properties(lead)

            prompt = build_prompt(
                lead=lead,
                missing_fields=missing_fields,
                recently_asked_field=recently_asked_field,
                matching_properties=matching_properties,
                last_10_messages=last_10_messages,
            )
            llm_response = await call_llm_with_fallback(prompt, lead)

            extracted_data = llm_response.get("extracted_data") or {}
            await merge_extracted_data(lead, extracted_data, llm_response.get("confidence", "low"))

            lead = await queries.get_lead_by_wa_id(wa_id) or lead
            if lead.get("qualification_status") == "new":
                await queries.update_lead_fields(wa_id, {"qualification_status": "in_progress"})

            await _execute_action(lead, llm_response, matching_properties)
            await whatsapp_service.mark_as_read(wa_message_id)
        finally:
            await queries.release_lock(wa_id)
    except Exception as exc:
        logging.exception("process_inbound_message failed: %s", exc)


async def process_webhook_payload(body: dict) -> None:
    try:
        value = body["entry"][0]["changes"][0]["value"]
    except Exception:
        return

    if "messages" in value and value["messages"]:
        await process_inbound_message(value)
    elif "statuses" in value and value["statuses"]:
        from services.delivery_tracker import handle_status_update

        await handle_status_update(value["statuses"][0])
