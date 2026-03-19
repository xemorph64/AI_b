import asyncio
import aiosqlite
from datetime import datetime, timezone

DB_PATH = "app.db"
_db_connection: aiosqlite.Connection | None = None
_db_lock = asyncio.Lock()


class ManagedDBConnection:
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self.connection = connection

    async def __aenter__(self) -> aiosqlite.Connection:
        return self.connection

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

SEED_PROPERTIES = [
    {
        "title": "2BHK Ready Possession - Gangapur Road",
        "bhk": "2BHK",
        "area": "Gangapur Road",
        "price_min": 45,
        "price_max": 55,
        "purpose": "buy",
        "description": "Ready possession 2BHK, 900 sqft, 3rd floor, parking. Near Gangapur Road Naka.",
        "pdf_filename": None,
        "image_filename": None,
    },
    {
        "title": "3BHK Under Construction - Nashik Road",
        "bhk": "3BHK",
        "area": "Nashik Road",
        "price_min": 55,
        "price_max": 70,
        "purpose": "buy",
        "description": "RERA registered. Possession in 18 months. Loan approved project.",
        "pdf_filename": None,
        "image_filename": None,
    },
    {
        "title": "1BHK for Rent - College Road",
        "bhk": "1BHK",
        "area": "College Road",
        "price_min": 8,
        "price_max": 10,
        "purpose": "rent",
        "description": "Semi-furnished, ground floor, available immediately.",
        "pdf_filename": None,
        "image_filename": None,
    },
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def get_db() -> ManagedDBConnection:
    global _db_connection
    if _db_connection is None:
        async with _db_lock:
            if _db_connection is None:
                db = await aiosqlite.connect(DB_PATH)
                db.row_factory = aiosqlite.Row
                await db.execute("PRAGMA journal_mode=WAL")
                await db.execute("PRAGMA busy_timeout=5000")
                await db.commit()
                _db_connection = db
    return ManagedDBConnection(_db_connection)


async def close_db() -> None:
    global _db_connection
    if _db_connection is not None:
        await _db_connection.close()
        _db_connection = None


async def init_db() -> None:
    async with await get_db() as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
              id                    INTEGER PRIMARY KEY AUTOINCREMENT,
              wa_id                 TEXT NOT NULL UNIQUE,
              name                  TEXT,
              budget_min            INTEGER,
              budget_max            INTEGER,
              bhk_preference        TEXT,
              preferred_area        TEXT,
              timeline              TEXT,
              purpose               TEXT,
              qualification_status  TEXT NOT NULL DEFAULT 'new',
              bot_active            INTEGER NOT NULL DEFAULT 1,
              first_message_at      TEXT NOT NULL,
              last_inbound_at       TEXT NOT NULL,
              last_outbound_at      TEXT,
              follow_up_count       INTEGER NOT NULL DEFAULT 0,
              site_visit_scheduled  INTEGER NOT NULL DEFAULT 0,
              handoff_suggested     INTEGER NOT NULL DEFAULT 0,
              processing_lock       INTEGER NOT NULL DEFAULT 0,
              notes                 TEXT,
              last_notified_status  TEXT
            )
            """
        )

        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
              id              INTEGER PRIMARY KEY AUTOINCREMENT,
              lead_wa_id      TEXT NOT NULL,
              direction       TEXT NOT NULL,
              content         TEXT NOT NULL,
              sent_at         TEXT NOT NULL,
              message_type    TEXT NOT NULL DEFAULT 'text',
              wa_message_id   TEXT UNIQUE,
              delivery_status TEXT DEFAULT 'sent'
            )
            """
        )

        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS properties (
              id             INTEGER PRIMARY KEY AUTOINCREMENT,
              title          TEXT NOT NULL,
              bhk            TEXT NOT NULL,
              area           TEXT NOT NULL,
              price_min      INTEGER NOT NULL,
              price_max      INTEGER NOT NULL,
              purpose        TEXT NOT NULL,
              description    TEXT,
              pdf_filename   TEXT,
              image_filename TEXT,
              is_active      INTEGER NOT NULL DEFAULT 1,
              created_at     TEXT NOT NULL
            )
            """
        )

        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS site_visits (
              id              INTEGER PRIMARY KEY AUTOINCREMENT,
              lead_wa_id      TEXT NOT NULL,
              property_id     INTEGER,
              proposed_date   TEXT,
              confirmed       INTEGER NOT NULL DEFAULT 0,
              created_at      TEXT NOT NULL
            )
            """
        )

        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS pending_documents (
              id                    INTEGER PRIMARY KEY AUTOINCREMENT,
              lead_wa_id            TEXT NOT NULL,
              property_id           INTEGER NOT NULL,
              trigger_wa_message_id TEXT NOT NULL,
              status                TEXT NOT NULL DEFAULT 'waiting',
              created_at            TEXT NOT NULL
            )
            """
        )

        await db.execute("CREATE INDEX IF NOT EXISTS idx_leads_wa_id ON leads(wa_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(qualification_status)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_messages_lead ON messages(lead_wa_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_messages_wa_id ON messages(wa_message_id)")
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_pending_docs_trigger ON pending_documents(trigger_wa_message_id)"
        )

        cursor = await db.execute("SELECT COUNT(*) AS cnt FROM properties")
        row = await cursor.fetchone()
        if row["cnt"] == 0:
            created_at = utc_now_iso()
            for item in SEED_PROPERTIES:
                await db.execute(
                    """
                    INSERT INTO properties (
                        title, bhk, area, price_min, price_max, purpose,
                        description, pdf_filename, image_filename, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["title"],
                        item["bhk"],
                        item["area"],
                        item["price_min"],
                        item["price_max"],
                        item["purpose"],
                        item["description"],
                        item["pdf_filename"],
                        item["image_filename"],
                        created_at,
                    ),
                )

        await db.commit()
