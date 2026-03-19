def build_broker_notification(lead: dict, title: str, reason: str) -> str:
    name = lead.get("name") or "Unknown"
    wa_id = lead.get("wa_id") or "N/A"
    bhk = lead.get("bhk_preference") or "N/A"
    purpose = lead.get("purpose") or "N/A"
    area = lead.get("preferred_area") or "N/A"
    budget_min = lead.get("budget_min") or 0
    budget_max = lead.get("budget_max") or 0
    timeline = lead.get("timeline") or "N/A"
    status = lead.get("qualification_status") or "N/A"

    return (
        f"🔔 {title}\n\n"
        f"👤 {name} · {wa_id}\n"
        f"🏠 {bhk} to {purpose} · {area}\n"
        f"💰 ₹{budget_min}L – ₹{budget_max}L\n"
        f"⏰ Timeline: {timeline}\n"
        f"📍 Status: {status}\n\n"
        f"Reason: {reason}\n\n"
        f"Commands:\n"
        f"• takeover {wa_id}\n"
        f"• lead {wa_id}"
    )
