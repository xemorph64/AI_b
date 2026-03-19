import os

import queries
from services.whatsapp import whatsapp_service


async def _format_leads_list() -> str:
    leads = await queries.get_active_leads_for_broker()
    if not leads:
        return "Koi active leads nahi hain."

    lines = ["Active leads:"]
    for lead in leads[:20]:
        lines.append(
            f"{lead['wa_id']} | {lead.get('name') or 'Unknown'} | {lead.get('qualification_status')}"
        )
    return "\n".join(lines)


async def _format_lead_details(wa_id: str) -> str:
    lead = await queries.get_lead_by_wa_id(wa_id)
    if not lead:
        return "Lead nahi mila."

    history = await queries.get_last_messages(wa_id, limit=5)
    history_text = "\n".join([f"{m['direction']}: {m['content']}" for m in history]) or "No messages"
    return (
        f"Lead: {lead.get('name') or 'Unknown'} ({lead['wa_id']})\n"
        f"Status: {lead.get('qualification_status')} | Bot: {lead.get('bot_active')}\n"
        f"Purpose: {lead.get('purpose')} | BHK: {lead.get('bhk_preference')}\n"
        f"Budget: {lead.get('budget_min')}-{lead.get('budget_max')} L\n"
        f"Area: {lead.get('preferred_area')} | Timeline: {lead.get('timeline')}\n"
        f"Notes: {lead.get('notes') or '-'}\n"
        f"Last 5 messages:\n{history_text}"
    )


async def _confirm_site_visit(wa_id: str) -> str:
    lead = await queries.get_lead_by_wa_id(wa_id)
    if not lead:
        return "Lead nahi mila."
    await queries.confirm_latest_site_visit(wa_id)
    await whatsapp_service.send_text(wa_id, "Perfect, aapka site visit confirm ho gaya hai ✅")
    return "Site visit confirmed aur lead ko message bheja gaya."


async def handle_broker_command(message_text: str) -> str:
    text = (message_text or "").strip()
    lower = text.lower()

    if lower == "help":
        return (
            "Commands:\n"
            "leads\n"
            "lead 91XXXXXXXXXX\n"
            "takeover 91XXXXXXXXXX\n"
            "botback 91XXXXXXXXXX\n"
            "note 91XXXXXXXXXX your note\n"
            "confirm 91XXXXXXXXXX\n"
            "help"
        )

    if lower == "leads":
        return await _format_leads_list()

    if lower.startswith("lead "):
        wa_id = text.split(maxsplit=1)[1]
        return await _format_lead_details(wa_id)

    if lower.startswith("takeover "):
        wa_id = text.split(maxsplit=1)[1]
        await queries.update_lead_fields(wa_id, {"bot_active": 0, "qualification_status": "handed_off"})
        return f"Takeover done for {wa_id}."

    if lower.startswith("botback "):
        wa_id = text.split(maxsplit=1)[1]
        await queries.update_lead_fields(wa_id, {"bot_active": 1})
        return f"Bot re-enabled for {wa_id}."

    if lower.startswith("note "):
        parts = text.split(maxsplit=2)
        if len(parts) < 3:
            return "Format: note 91XXXXXXXXXX your note"
        await queries.append_lead_note(parts[1], parts[2])
        return "Note added."

    if lower.startswith("confirm "):
        wa_id = text.split(maxsplit=1)[1]
        return await _confirm_site_visit(wa_id)

    broker_name = os.getenv("BROKER_NAME", "Broker")
    return f"{broker_name} ji, command samajh nahi aaya. 'help' bhejiye."
