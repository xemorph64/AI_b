import asyncio
import json
import sys
from pathlib import Path

import aiosqlite

sys.path.append(str(Path(__file__).resolve().parents[1]))

import queries
from database import DB_PATH, init_db
from services import conversation_engine as ce
from services.whatsapp import whatsapp_service


sent_texts = []
sent_docs = []


async def fake_send_text(wa_id: str, message_text: str) -> str:
    message_id = f"wamid.OUT.{len(sent_texts) + 1}"
    sent_texts.append({"to": wa_id, "text": message_text, "id": message_id})
    return message_id


async def fake_send_document(wa_id: str, pdf_filename: str, caption: str) -> str:
    message_id = f"wamid.DOC.{len(sent_docs) + 1}"
    sent_docs.append({"to": wa_id, "pdf": pdf_filename, "caption": caption, "id": message_id})
    return message_id


async def fake_mark_read(_: str) -> None:
    return None


async def fake_llm(_: str, lead: dict) -> dict:
    missing = []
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

    if missing:
        return {
            "reply": "Thanks! thoda aur detail share kar do.",
            "action": "NONE",
            "property_id": None,
            "confidence": "medium",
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

    return {
        "reply": "Perfect! Mere paas ek matching option hai, details bhej rahi hoon.",
        "action": "SEND_PROPERTY",
        "property_id": 1,
        "confidence": "high",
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


async def send_inbound(wa_id: str, message_id: str, text: str) -> None:
    await ce.process_webhook_payload(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": wa_id,
                                        "id": message_id,
                                        "type": "text",
                                        "text": {"body": text},
                                    }
                                ],
                                "contacts": [{"profile": {"name": "Demo Lead"}}],
                            }
                        }
                    ]
                }
            ]
        }
    )


async def main() -> None:
    await init_db()
    wa_id = "919876543210"

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM pending_documents WHERE lead_wa_id = ?", (wa_id,))
        await db.execute("DELETE FROM messages WHERE lead_wa_id = ?", (wa_id,))
        await db.execute("DELETE FROM site_visits WHERE lead_wa_id = ?", (wa_id,))
        await db.execute("DELETE FROM leads WHERE wa_id = ?", (wa_id,))
        await db.commit()

    Path("uploads").mkdir(exist_ok=True)
    Path("uploads", "test_property.pdf").write_bytes(b"%PDF-1.4\n%test\n")

    prop = await queries.get_property_by_id(1)
    if prop:
        update_payload = {**prop, "pdf_filename": "test_property.pdf"}
        update_payload.pop("id", None)
        await queries.upsert_property(update_payload, property_id=1)

    whatsapp_service.send_text = fake_send_text
    whatsapp_service.send_document = fake_send_document
    whatsapp_service.mark_as_read = fake_mark_read
    ce.call_llm_with_fallback = fake_llm

    await send_inbound(wa_id, "wamid.IN.1", "2bhk chahiye gangapur road pe")
    await send_inbound(wa_id, "wamid.IN.2", "buy karna hai, 45 se 55 lakh")
    await send_inbound(wa_id, "wamid.IN.3", "jaldi chahiye asap")

    trigger_message_id = sent_texts[-1]["id"]
    await ce.process_webhook_payload(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [
                                    {
                                        "id": trigger_message_id,
                                        "status": "delivered",
                                        "recipient_id": wa_id,
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
    )

    lead = await queries.get_lead_by_wa_id(wa_id)

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT status FROM pending_documents WHERE trigger_wa_message_id = ? ORDER BY id DESC LIMIT 1",
            (trigger_message_id,),
        )
        pending = await cursor.fetchone()

    result = {
        "lead": {
            "purpose": lead.get("purpose"),
            "bhk_preference": lead.get("bhk_preference"),
            "budget_min": lead.get("budget_min"),
            "budget_max": lead.get("budget_max"),
            "preferred_area": lead.get("preferred_area"),
            "timeline": lead.get("timeline"),
            "qualification_status": lead.get("qualification_status"),
        },
        "outbound_text_count": len(sent_texts),
        "outbound_doc_count": len(sent_docs),
        "pending_status_for_trigger": pending["status"] if pending else None,
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
