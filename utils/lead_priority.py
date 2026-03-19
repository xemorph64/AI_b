def get_lead_priority(lead: dict) -> str:
    if lead.get("handoff_suggested") or lead.get("site_visit_scheduled"):
        return "🔥 HOT"
    if lead.get("qualification_status") == "qualified":
        return "🟠 WARM"
    if lead.get("qualification_status") == "in_progress":
        return "🟡 ACTIVE"
    return "⚪ COLD"


def get_next_action(lead: dict) -> str:
    wa_id = lead.get("wa_id", "")
    if lead.get("handoff_suggested") and lead.get("bot_active") != 0:
        return f"Wants to speak directly → run: takeover {wa_id}"
    if lead.get("site_visit_scheduled") and int(lead.get("site_visit_confirmed") or 0) == 0:
        return f"Site visit pending confirmation → run: confirm {wa_id}"
    if lead.get("qualification_status") == "qualified" and not lead.get("site_visit_scheduled"):
        return "Qualified — bot will offer site visit"
    if (lead.get("follow_up_count") or 0) >= 2:
        return "Cold — no more follow-ups"
    return "Bot is handling"
