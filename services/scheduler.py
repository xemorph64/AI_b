import os

import queries
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from services.whatsapp import whatsapp_service

FOLLOWUP_TEMPLATE_1 = [
    "Namaste {name}! Main Priya, {business} se. Aapne property ke baare mein poochha tha — kya abhi bhi dekhna hai? 😊",
    "Hi {name}! Priya here from {business}. Property search chal rahi hai? Hamare paas kuch fresh options aaye hain 🏠",
    "Hello {name}! Bas check kar rahi thi — kya aap Nashik mein property dhundh rahe hain? Help kar sakti hoon 😊",
]

FOLLOWUP_TEMPLATE_2 = [
    "Hi {name}, last message kar rahi hoon — kya property search abhi bhi chal rahi hai? Batayein, main yahan hoon 🙂",
    "{name} ji, ek baar aur poochh rahi hoon — kya 2BHK ya 3BHK ke options dekhne hain? Bata dein toh arrange karein.",
    "Namaste {name}! Agar kabhi bhi property dekhni ho Nashik mein toh {business} ko zaroor yaad karein 🏠",
]

scheduler = AsyncIOScheduler(timezone="UTC")


async def run_cold_lead_followup() -> None:
    leads = await queries.get_eligible_followup_leads()
    business = os.getenv("BROKER_BUSINESS_NAME", "Nashik Prime Properties")

    for lead in leads:
        next_count = (lead.get("follow_up_count") or 0) + 1
        idx = next_count % 3
        name = lead.get("name") or "ji"

        if next_count == 1:
            message = FOLLOWUP_TEMPLATE_1[idx].format(name=name, business=business)
        else:
            message = FOLLOWUP_TEMPLATE_2[idx].format(name=name, business=business)

        msg_id = await whatsapp_service.send_text(lead["wa_id"], message)
        await queries.insert_message(
            lead_wa_id=lead["wa_id"],
            direction="outbound",
            content=message,
            message_type="text",
            wa_message_id=msg_id,
            delivery_status="sent",
        )
        updates = {"follow_up_count": next_count, "last_outbound_at": queries.utc_now_iso()}

        if next_count >= 2:
            updates["qualification_status"] = "unqualified"
            updates["bot_active"] = 0

        await queries.update_lead_fields(lead["wa_id"], updates)


def start_scheduler() -> None:
    if scheduler.running:
        return
    scheduler.add_job(
        run_cold_lead_followup,
        "cron",
        hour=4,
        minute=30,
        misfire_grace_time=3600,
    )
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
