from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from database import get_db, utc_now_iso


def row_to_dict(row: Any) -> dict:
    return dict(row) if row else {}


async def get_lead_by_wa_id(wa_id: str) -> dict | None:
    async with await get_db() as db:
        cursor = await db.execute("SELECT * FROM leads WHERE wa_id = ?", (wa_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def create_lead(wa_id: str, name: str | None) -> dict:
    now = utc_now_iso()
    async with await get_db() as db:
        await db.execute(
            """
            INSERT INTO leads (wa_id, name, first_message_at, last_inbound_at, qualification_status)
            VALUES (?, ?, ?, ?, 'new')
            """,
            (wa_id, name, now, now),
        )
        await db.commit()
    lead = await get_lead_by_wa_id(wa_id)
    return lead or {}


async def get_or_create_lead(wa_id: str, name: str | None) -> dict:
    lead = await get_lead_by_wa_id(wa_id)
    if lead:
        if not lead.get("name") and name:
            await update_lead_fields(wa_id, {"name": name})
            return (await get_lead_by_wa_id(wa_id)) or lead
        return lead
    return await create_lead(wa_id, name)


async def update_lead_fields(wa_id: str, fields: dict) -> None:
    if not fields:
        return
    set_clauses = []
    values = []
    for key, value in fields.items():
        set_clauses.append(f"{key} = ?")
        values.append(value)
    values.append(wa_id)
    query = f"UPDATE leads SET {', '.join(set_clauses)} WHERE wa_id = ?"
    async with await get_db() as db:
        await db.execute(query, tuple(values))
        await db.commit()


async def update_last_inbound_at(wa_id: str) -> None:
    await update_lead_fields(wa_id, {"last_inbound_at": utc_now_iso()})


async def update_last_outbound_at(wa_id: str) -> None:
    await update_lead_fields(wa_id, {"last_outbound_at": utc_now_iso()})


async def try_acquire_lock(wa_id: str) -> bool:
    async with await get_db() as db:
        cursor = await db.execute(
            """
            UPDATE leads
            SET processing_lock = 1
            WHERE wa_id = ? AND processing_lock = 0
            """,
            (wa_id,),
        )
        await db.commit()
        return cursor.rowcount == 1


async def release_lock(wa_id: str) -> None:
    await update_lead_fields(wa_id, {"processing_lock": 0})


async def clear_all_processing_locks() -> int:
    async with await get_db() as db:
        cursor = await db.execute(
            "UPDATE leads SET processing_lock = 0 WHERE processing_lock = 1"
        )
        await db.commit()
        return cursor.rowcount


async def insert_message(
    lead_wa_id: str,
    direction: str,
    content: str,
    message_type: str = "text",
    wa_message_id: str | None = None,
    delivery_status: str = "sent",
) -> None:
    async with await get_db() as db:
        await db.execute(
            """
            INSERT INTO messages (lead_wa_id, direction, content, sent_at, message_type, wa_message_id, delivery_status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_wa_id,
                direction,
                content,
                utc_now_iso(),
                message_type,
                wa_message_id,
                delivery_status,
            ),
        )
        await db.commit()


async def message_exists_by_wa_message_id(wa_message_id: str) -> bool:
    async with await get_db() as db:
        cursor = await db.execute("SELECT 1 FROM messages WHERE wa_message_id = ?", (wa_message_id,))
        row = await cursor.fetchone()
        return row is not None


async def get_last_messages(lead_wa_id: str, limit: int = 10) -> list[dict]:
    async with await get_db() as db:
        cursor = await db.execute(
            """
            SELECT * FROM messages
            WHERE lead_wa_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (lead_wa_id, limit),
        )
        rows = await cursor.fetchall()
        items = [dict(row) for row in rows]
        items.reverse()
        return items


async def get_last_bot_messages(lead_wa_id: str, limit: int = 2) -> list[str]:
    async with await get_db() as db:
        cursor = await db.execute(
            """
            SELECT content FROM messages
            WHERE lead_wa_id = ? AND direction = 'outbound'
            ORDER BY id DESC LIMIT ?
            """,
            (lead_wa_id, limit),
        )
        rows = await cursor.fetchall()
        return [row["content"] for row in rows]


async def update_message_delivery_status(wa_message_id: str, status: str) -> None:
    async with await get_db() as db:
        await db.execute(
            "UPDATE messages SET delivery_status = ? WHERE wa_message_id = ?",
            (status, wa_message_id),
        )
        await db.commit()


async def create_pending_document(lead_wa_id: str, property_id: int, trigger_wa_message_id: str) -> None:
    async with await get_db() as db:
        await db.execute(
            """
            INSERT INTO pending_documents (lead_wa_id, property_id, trigger_wa_message_id, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (lead_wa_id, property_id, trigger_wa_message_id, utc_now_iso()),
        )
        await db.commit()


async def get_pending_document_by_trigger(trigger_wa_message_id: str) -> dict | None:
    async with await get_db() as db:
        cursor = await db.execute(
            """
            SELECT * FROM pending_documents
            WHERE trigger_wa_message_id = ? AND status = 'waiting'
            ORDER BY id ASC LIMIT 1
            """,
            (trigger_wa_message_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def update_pending_document_status(pending_id: int, status: str) -> None:
    async with await get_db() as db:
        await db.execute("UPDATE pending_documents SET status = ? WHERE id = ?", (status, pending_id))
        await db.commit()


async def get_property_by_id(property_id: int) -> dict | None:
    async with await get_db() as db:
        cursor = await db.execute("SELECT * FROM properties WHERE id = ?", (property_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def find_matching_properties(lead: dict) -> list[dict]:
    async with await get_db() as db:
        query = """
            SELECT * FROM properties
            WHERE is_active = 1
              AND purpose = ?
              AND bhk = ?
              AND price_min <= ?
              AND price_max >= ?
              AND (LOWER(area) LIKE '%' || LOWER(?) || '%'
                   OR LOWER(?) LIKE '%' || LOWER(area) || '%')
            ORDER BY price_min ASC LIMIT 3
        """
        cursor = await db.execute(
            query,
            (
                lead.get("purpose"),
                lead.get("bhk_preference"),
                lead.get("budget_max"),
                lead.get("budget_min"),
                lead.get("preferred_area"),
                lead.get("preferred_area"),
            ),
        )
        strict = [dict(r) for r in await cursor.fetchall()]
        if strict:
            return strict

        query_no_area = """
            SELECT * FROM properties
            WHERE is_active = 1 AND purpose = ? AND bhk = ?
              AND price_min <= ? AND price_max >= ?
            ORDER BY price_min ASC LIMIT 3
        """
        cursor = await db.execute(
            query_no_area,
            (
                lead.get("purpose"),
                lead.get("bhk_preference"),
                lead.get("budget_max"),
                lead.get("budget_min"),
            ),
        )
        no_area = [dict(r) for r in await cursor.fetchall()]
        if no_area:
            return no_area

        query_loose = """
            SELECT * FROM properties
            WHERE is_active = 1 AND purpose = ?
              AND price_min <= ? AND price_max >= ?
            ORDER BY price_min ASC LIMIT 3
        """
        cursor = await db.execute(
            query_loose,
            (
                lead.get("purpose"),
                lead.get("budget_max"),
                lead.get("budget_min"),
            ),
        )
        return [dict(r) for r in await cursor.fetchall()]


async def create_site_visit(lead_wa_id: str, property_id: int | None, proposed_date: str | None) -> None:
    async with await get_db() as db:
        await db.execute(
            """
            INSERT INTO site_visits (lead_wa_id, property_id, proposed_date, confirmed, created_at)
            VALUES (?, ?, ?, 0, ?)
            """,
            (lead_wa_id, property_id, proposed_date, utc_now_iso()),
        )
        await db.commit()


async def get_latest_site_visit(lead_wa_id: str) -> dict | None:
    async with await get_db() as db:
        cursor = await db.execute(
            "SELECT * FROM site_visits WHERE lead_wa_id = ? ORDER BY id DESC LIMIT 1",
            (lead_wa_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_latest_site_visit_confirmed_map(wa_ids: list[str]) -> dict[str, int]:
    if not wa_ids:
        return {}

    placeholders = ",".join(["?"] * len(wa_ids))
    query = f"""
        SELECT sv.lead_wa_id, sv.confirmed
        FROM site_visits sv
        INNER JOIN (
            SELECT lead_wa_id, MAX(id) AS max_id
            FROM site_visits
            WHERE lead_wa_id IN ({placeholders})
            GROUP BY lead_wa_id
        ) latest ON latest.max_id = sv.id
    """
    async with await get_db() as db:
        cursor = await db.execute(query, tuple(wa_ids))
        rows = await cursor.fetchall()
        return {row["lead_wa_id"]: int(row["confirmed"]) for row in rows}


async def confirm_latest_site_visit(lead_wa_id: str) -> None:
    async with await get_db() as db:
        await db.execute(
            """
            UPDATE site_visits
            SET confirmed = 1
            WHERE id = (
                SELECT id FROM site_visits WHERE lead_wa_id = ? ORDER BY id DESC LIMIT 1
            )
            """,
            (lead_wa_id,),
        )
        await db.commit()


async def get_all_leads() -> list[dict]:
    async with await get_db() as db:
        cursor = await db.execute("SELECT * FROM leads ORDER BY last_inbound_at DESC")
        return [dict(row) for row in await cursor.fetchall()]


async def get_active_leads_for_broker() -> list[dict]:
    async with await get_db() as db:
        cursor = await db.execute(
            """
            SELECT * FROM leads
            WHERE qualification_status NOT IN ('unqualified', 'converted')
            ORDER BY last_inbound_at DESC
            """
        )
        return [dict(row) for row in await cursor.fetchall()]


async def append_lead_note(wa_id: str, note: str) -> None:
    lead = await get_lead_by_wa_id(wa_id)
    old = (lead or {}).get("notes") or ""
    prefix = "\n" if old else ""
    await update_lead_fields(wa_id, {"notes": f"{old}{prefix}{note}"})


async def upsert_property(payload: dict, property_id: int | None = None) -> int:
    async with await get_db() as db:
        if property_id is None:
            cursor = await db.execute(
                """
                INSERT INTO properties (
                    title, bhk, area, price_min, price_max, purpose, description,
                    pdf_filename, image_filename, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["title"],
                    payload["bhk"],
                    payload["area"],
                    payload["price_min"],
                    payload["price_max"],
                    payload["purpose"],
                    payload.get("description"),
                    payload.get("pdf_filename"),
                    payload.get("image_filename"),
                    payload.get("is_active", 1),
                    utc_now_iso(),
                ),
            )
            await db.commit()
            return cursor.lastrowid

        await db.execute(
            """
            UPDATE properties
            SET title = ?, bhk = ?, area = ?, price_min = ?, price_max = ?, purpose = ?,
                description = ?, pdf_filename = ?, image_filename = ?, is_active = ?
            WHERE id = ?
            """,
            (
                payload["title"],
                payload["bhk"],
                payload["area"],
                payload["price_min"],
                payload["price_max"],
                payload["purpose"],
                payload.get("description"),
                payload.get("pdf_filename"),
                payload.get("image_filename"),
                payload.get("is_active", 1),
                property_id,
            ),
        )
        await db.commit()
        return property_id


async def soft_delete_property(property_id: int) -> None:
    async with await get_db() as db:
        await db.execute("UPDATE properties SET is_active = 0 WHERE id = ?", (property_id,))
        await db.commit()


async def list_properties(active_only: bool = False) -> list[dict]:
    async with await get_db() as db:
        if active_only:
            cursor = await db.execute("SELECT * FROM properties WHERE is_active = 1 ORDER BY id DESC")
        else:
            cursor = await db.execute("SELECT * FROM properties ORDER BY id DESC")
        return [dict(r) for r in await cursor.fetchall()]


async def get_eligible_followup_leads() -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    cutoff_iso = cutoff.isoformat()
    async with await get_db() as db:
        cursor = await db.execute(
            """
            SELECT * FROM leads
            WHERE qualification_status IN ('new', 'in_progress')
              AND bot_active = 1
              AND follow_up_count < 2
              AND handoff_suggested = 0
              AND last_inbound_at < ?
            """,
            (cutoff_iso,),
        )
        return [dict(r) for r in await cursor.fetchall()]
