import os
from pathlib import Path

import queries
from services.whatsapp import whatsapp_service


async def handle_status_update(status_payload: dict) -> None:
    wa_message_id = status_payload.get("id")
    status = status_payload.get("status")

    if not wa_message_id or not status:
        return

    await queries.update_message_delivery_status(wa_message_id, status)

    if status != "delivered":
        return

    pending = await queries.get_pending_document_by_trigger(wa_message_id)
    if not pending:
        return

    prop = await queries.get_property_by_id(int(pending["property_id"]))
    if not prop:
        await queries.update_pending_document_status(pending["id"], "failed")
        return

    pdf_filename = prop.get("pdf_filename")
    if not pdf_filename:
        await queries.update_pending_document_status(pending["id"], "failed")
        return

    uploads_path = Path("uploads") / pdf_filename
    if not uploads_path.exists():
        await queries.update_pending_document_status(pending["id"], "failed")
        return

    try:
        msg_id = await whatsapp_service.send_document(
            pending["lead_wa_id"],
            pdf_filename,
            "Yeh raha property ka full detail 🏠",
        )
        await queries.update_pending_document_status(pending["id"], "sent")
        await queries.insert_message(
            lead_wa_id=pending["lead_wa_id"],
            direction="outbound",
            content=f"[DOCUMENT] {pdf_filename}",
            message_type="document",
            wa_message_id=msg_id,
            delivery_status="sent",
        )
        await queries.update_last_outbound_at(pending["lead_wa_id"])
    except Exception:
        await queries.update_pending_document_status(pending["id"], "failed")
