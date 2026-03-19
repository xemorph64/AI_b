from pathlib import Path
import re

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

import queries
from utils.lead_priority import get_lead_priority, get_next_action

router = APIRouter()


class PropertyPayload(BaseModel):
    title: str
    bhk: str
    area: str
    price_min: int
    price_max: int
    purpose: str
    description: str | None = None
    pdf_filename: str | None = None
    image_filename: str | None = None
    is_active: int = 1


@router.get("/admin")
async def serve_admin() -> FileResponse:
    return FileResponse("public/admin.html")


@router.get("/api/leads")
async def api_get_leads() -> list[dict]:
    leads = await queries.get_all_leads()
    confirmation_map = await queries.get_latest_site_visit_confirmed_map([lead["wa_id"] for lead in leads])
    enriched = []
    for lead in leads:
        item = dict(lead)
        item["site_visit_confirmed"] = confirmation_map.get(item["wa_id"], 0)
        item["priority"] = get_lead_priority(item)
        item["next_action"] = get_next_action(item)
        enriched.append(item)

    priority_order = {"🔥 HOT": 0, "🟠 WARM": 1, "🟡 ACTIVE": 2, "⚪ COLD": 3}
    enriched.sort(key=lambda x: x.get("last_inbound_at") or "", reverse=True)
    enriched.sort(key=lambda x: priority_order.get(x["priority"], 4))
    return enriched


@router.get("/api/leads/{wa_id}")
async def api_get_lead(wa_id: str) -> dict:
    lead = await queries.get_lead_by_wa_id(wa_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    messages = await queries.get_last_messages(wa_id, limit=20)
    confirmation_map = await queries.get_latest_site_visit_confirmed_map([wa_id])
    lead["messages"] = messages
    lead["site_visit_confirmed"] = confirmation_map.get(wa_id, 0)
    lead["priority"] = get_lead_priority(lead)
    lead["next_action"] = get_next_action(lead)
    return lead


@router.get("/api/leads/{wa_id}/messages")
async def api_get_lead_messages(wa_id: str) -> list[dict]:
    return await queries.get_last_messages(wa_id, limit=500)


@router.post("/api/properties")
async def api_add_property(payload: PropertyPayload) -> dict:
    property_id = await queries.upsert_property(payload.model_dump())
    return {"id": property_id}


@router.put("/api/properties/{property_id}")
async def api_edit_property(property_id: int, payload: PropertyPayload) -> dict:
    existing = await queries.get_property_by_id(property_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Property not found")
    await queries.upsert_property(payload.model_dump(), property_id=property_id)
    return {"status": "updated"}


@router.delete("/api/properties/{property_id}")
async def api_delete_property(property_id: int) -> dict:
    await queries.soft_delete_property(property_id)
    return {"status": "deleted"}


@router.post("/api/properties/{property_id}/upload")
async def api_upload_pdf(property_id: int, file: UploadFile = File(...)) -> dict:
    existing = await queries.get_property_by_id(property_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Property not found")

    if file.content_type not in {"application/pdf", "application/x-pdf"}:
        raise HTTPException(status_code=400, detail="Only PDF files are allowed")

    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing file name")

    safe_name = Path(file.filename).name
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="File extension must be .pdf")

    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", safe_name)
    filename = f"property_{property_id}_{safe_name}"

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large. Max 10MB")

    save_path = Path("uploads") / filename
    with save_path.open("wb") as f:
        f.write(content)

    payload = {
        **existing,
        "pdf_filename": filename,
    }
    payload.pop("id", None)
    await queries.upsert_property(payload, property_id=property_id)
    return {"status": "uploaded", "filename": filename}
