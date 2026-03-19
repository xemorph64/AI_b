# PRD: AI Lead Recovery Agent for Real Estate Brokers
### Version 2.0 — MVP | Python/FastAPI | Target: Nashik Real Estate Brokers

---

## 0. HOW TO USE THIS DOCUMENT (For AI Coding Assistants)

**Read this entire PRD before writing a single line of code.**
- Every section is intentional. Do not skip or summarize.
- When in doubt, refer back to this document instead of inferring.
- Build ONLY what is specified. Do not add features not listed here.
- Follow the exact data models. Do not rename fields.
- Follow the exact conversation flows. Do not improvise bot responses.
- If something is marked `[LATER]`, do not build it in this MVP.
- Sections marked `[CRITICAL]` must be implemented exactly as described — no shortcuts.

---

## 1. PRODUCT OVERVIEW

### 1.1 What This Is
An AI-powered WhatsApp lead management system for small real estate brokers. It operates as a 24/7 AI sales assistant on the broker's existing WhatsApp Business number. It qualifies inbound leads, follows up on cold leads, books site visits, sends property details automatically, and hands off hot leads to the human broker at the right moment.

### 1.2 What This Is NOT
- Not a CRM replacement
- Not a property listing portal
- Not a marketing tool or bulk message sender
- Not a chatbot with buttons or menus (must feel like a real human assistant)
- Not multi-broker or multi-tenant in MVP (one installation = one broker)

### 1.3 The Core Problem Being Solved
Nashik real estate brokers receive WhatsApp messages at all hours. They respond manually and inconsistently. Leads go cold because:
1. No one replies at night or on weekends
2. Brokers spend time on unqualified tire-kicker leads
3. No systematic follow-up on leads that went silent
4. Sending property details is manual and slow

### 1.4 Known Product Weaknesses and How This PRD Addresses Them
The following weaknesses are explicitly designed against in this version:

| Weakness | Design Decision in This PRD |
|----------|----------------------------|
| Brittle on LLM response shape → repetitive fallback | Structured output validation + fallback model chain + exponential backoff (Section 8.6) |
| Rigid qualification feels robotic | Deterministic extraction first, LLM only for missing/ambiguous fields (Section 8.4) |
| WhatsApp delivery order not guaranteed | Delivery-aware sequencing: PDF sent only after text "delivered" webhook (Section 7.6) |
| Follow-up based on coarse timestamps | Separate `last_inbound_at` tracking; follow-up uses inbound silence only (Section 10) |
| Handoff triggered by casual words like "bhai" | Explicit intent detection only — not word-matching (Section 8.5) |
| Same question asked repeatedly | Response guardrails: if same field asked in last 2 bot turns, pivot to next field (Section 8.7) |
| Race conditions on concurrent inbound messages | Per-lead processing lock in DB (Section 8.8) |
| Broker notified too often | Notifications only on meaningful state transitions (Section 9.2) |
| Admin panel doesn't highlight hot leads | Hot/warm/cold priority with next best action (Section 12) |

### 1.5 Success Definition for MVP
The MVP is successful if:
- A lead messages the broker's WhatsApp at any hour
- The bot responds within 5 seconds
- Within 3–5 messages, the bot has captured: budget, BHK preference, preferred area, timeline, purpose
- If the lead is qualified, the bot sends a matching property description, then the PDF brochure ONLY after the text is confirmed delivered
- The broker receives a WhatsApp summary notification only on meaningful state transitions
- The broker can take over the conversation at any point by WhatsApp command

---

## 2. PERSONAS

### 2.1 Primary User: The Broker (Admin)
- Age: 30–55, male, Nashik-based
- Tech literacy: Uses WhatsApp, Google Maps, possibly Justdial
- Does NOT know: APIs, webhooks, dashboards, software terminology
- Pain: Misses leads at night, wastes time on wrong customers, manually sends brochures
- Goal: More site visits per week with less manual effort
- Device: Android smartphone (primary), laptop occasionally

### 2.2 End User: The Lead (Buyer/Renter)
- Found the broker's number on MagicBricks, NoBroker, JustDial, hoarding, or referral
- Sends messages like "bhai 2bhk chahiye gangapur road mein" or "how much for 3bhk"
- Speaks: Mix of Hindi and English (Hinglish)
- Expects: Fast response, human-like interaction, no robotic menus or numbered lists

---

## 3. SYSTEM ARCHITECTURE

```
[Lead's WhatsApp]
        ↓ (sends message)
[Meta WhatsApp Cloud API]
        ↓ (webhook POST)
[FastAPI Backend]
        ↓
[Webhook Router]
    ├── Status update webhook (delivered/read) → DeliveryTracker
    └── Inbound message webhook → MessageProcessor
              ↓
    [Per-Lead Lock Check] ← [SQLite: processing_lock]
              ↓
    [Is broker number?] → BrokerCommandHandler
              ↓
    [Lead Record: get or create]
              ↓
    [DeterministicExtractor] ← regex + rule-based
              ↓ (extracted fields + remaining gaps)
    [ConversationEngine]
              ↓ (builds prompt with context)
    [GeminiClient] with fallback chain + backoff
              ↓ (validated structured response)
    [ActionHandler]
    ├── SEND_MESSAGE → WhatsAppService
    ├── SEND_DOCUMENT → DeliveryTracker queue (after text delivered)
    ├── MARK_QUALIFIED → SQLite + conditional broker notify
    ├── BOOK_SITE_VISIT → SQLite + broker notify
    ├── SUGGEST_HANDOFF → Set flag, broker notify
    └── NO_MATCH → broker notify
              ↓
[SQLite Database]
    ├── leads
    ├── messages
    ├── properties
    ├── site_visits
    └── pending_documents
```

---

## 4. TECH STACK (EXACT — DO NOT SUBSTITUTE)

| Layer | Technology | Notes |
|-------|-----------|-------|
| Language | Python 3.11+ | |
| Framework | FastAPI | async, production-grade |
| ASGI Server | Uvicorn | with --reload in dev |
| Database | SQLite | via `aiosqlite` (async) |
| WhatsApp API | Meta WhatsApp Cloud API v20.0 | direct REST, no wrapper |
| LLM Primary | Google Gemini 2.0 Flash | `google-generativeai` SDK |
| LLM Fallback 1 | Google Gemini 1.5 Flash | same SDK, different model |
| LLM Fallback 2 | Static template response | hardcoded, no API call |
| HTTP Client | `httpx` | async, for WhatsApp API calls |
| Scheduler | APScheduler | AsyncIOScheduler |
| Extraction | `re` (stdlib) + simple keyword lists | no external NLP in MVP |
| Environment | `python-dotenv` | |
| File uploads | FastAPI built-in + `python-multipart` | |
| Dev tunneling | ngrok | for local webhook testing |
| Process manager | systemd or PM2 (via npx) | for VPS deployment |

### 4.1 requirements.txt (exact)
```
fastapi==0.111.0
uvicorn[standard]==0.29.0
aiosqlite==0.20.0
google-generativeai==0.7.2
httpx==0.27.0
python-dotenv==1.0.1
python-multipart==0.0.9
apscheduler==3.10.4
pydantic==2.7.1
```

---

## 5. ENVIRONMENT VARIABLES (.env)

```
# WhatsApp
WHATSAPP_TOKEN=<Meta permanent system user token>
WHATSAPP_PHONE_NUMBER_ID=<from Meta developer dashboard>
WHATSAPP_VERIFY_TOKEN=<any random string you set — used for webhook verification>
WHATSAPP_BUSINESS_ACCOUNT_ID=<from Meta dashboard>

# Broker Info
BROKER_WHATSAPP_NUMBER=91XXXXXXXXXX
BROKER_NAME=Rajesh Bhai
BROKER_BUSINESS_NAME=Nashik Prime Properties

# LLM
GEMINI_API_KEY=<from Google AI Studio>

# App
PORT=8000
BASE_URL=https://yourdomain.com
NODE_ENV=development
```

---

## 6. DATABASE SCHEMA (SQLite)

All tables are created on startup if they do not exist. All timestamps are stored as ISO8601 strings in UTC.

### 6.1 `leads` table
```sql
CREATE TABLE IF NOT EXISTS leads (
  id                    INTEGER PRIMARY KEY AUTOINCREMENT,
  wa_id                 TEXT NOT NULL UNIQUE,
  name                  TEXT,
  budget_min            INTEGER,          -- in lakhs
  budget_max            INTEGER,          -- in lakhs
  bhk_preference        TEXT,             -- "1BHK","2BHK","3BHK","plot","commercial"
  preferred_area        TEXT,
  timeline              TEXT,             -- "immediate","1-3 months","3-6 months","just looking"
  purpose               TEXT,             -- "buy","rent","invest"
  qualification_status  TEXT NOT NULL DEFAULT 'new',
    -- VALUES: 'new','in_progress','qualified','unqualified','handed_off','converted'
  bot_active            INTEGER NOT NULL DEFAULT 1,   -- 1=bot active, 0=broker took over
  first_message_at      TEXT NOT NULL,
  last_inbound_at       TEXT NOT NULL,    -- [CRITICAL] updated ONLY on inbound messages
  last_outbound_at      TEXT,             -- updated ONLY on outbound messages
  follow_up_count       INTEGER NOT NULL DEFAULT 0,
  site_visit_scheduled  INTEGER NOT NULL DEFAULT 0,
  handoff_suggested     INTEGER NOT NULL DEFAULT 0,   -- 1=bot suggested handoff, broker hasn't confirmed
  processing_lock       INTEGER NOT NULL DEFAULT 0,   -- [CRITICAL] 1=message being processed, 0=free
  notes                 TEXT,
  last_notified_status  TEXT              -- tracks last status broker was notified about
);
```

### 6.2 `messages` table
```sql
CREATE TABLE IF NOT EXISTS messages (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  lead_wa_id      TEXT NOT NULL,
  direction       TEXT NOT NULL,          -- "inbound" or "outbound"
  content         TEXT NOT NULL,
  sent_at         TEXT NOT NULL,
  message_type    TEXT NOT NULL DEFAULT 'text',  -- "text","document","image","unknown"
  wa_message_id   TEXT UNIQUE,            -- [CRITICAL] used for deduplication
  delivery_status TEXT DEFAULT 'sent'     -- "sent","delivered","read","failed"
);
```

### 6.3 `properties` table
```sql
CREATE TABLE IF NOT EXISTS properties (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  title         TEXT NOT NULL,
  bhk           TEXT NOT NULL,
  area          TEXT NOT NULL,
  price_min     INTEGER NOT NULL,         -- in lakhs
  price_max     INTEGER NOT NULL,         -- in lakhs
  purpose       TEXT NOT NULL,            -- "buy","rent","invest"
  description   TEXT,
  pdf_filename  TEXT,
  image_filename TEXT,
  is_active     INTEGER NOT NULL DEFAULT 1,
  created_at    TEXT NOT NULL
);
```

### 6.4 `site_visits` table
```sql
CREATE TABLE IF NOT EXISTS site_visits (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  lead_wa_id      TEXT NOT NULL,
  property_id     INTEGER,
  proposed_date   TEXT,
  confirmed       INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT NOT NULL
);
```

### 6.5 `pending_documents` table [CRITICAL]
Used by the delivery-aware sequencing system. A PDF is queued here after the preceding text message is sent. It is dispatched only when that text message's delivery status webhook arrives.
```sql
CREATE TABLE IF NOT EXISTS pending_documents (
  id                    INTEGER PRIMARY KEY AUTOINCREMENT,
  lead_wa_id            TEXT NOT NULL,
  property_id           INTEGER NOT NULL,
  trigger_wa_message_id TEXT NOT NULL,    -- the text message ID whose delivery triggers this send
  status                TEXT NOT NULL DEFAULT 'waiting',  -- "waiting","sent","failed"
  created_at            TEXT NOT NULL
);
```

### 6.6 Indexes
```sql
CREATE INDEX IF NOT EXISTS idx_leads_wa_id ON leads(wa_id);
CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(qualification_status);
CREATE INDEX IF NOT EXISTS idx_messages_lead ON messages(lead_wa_id);
CREATE INDEX IF NOT EXISTS idx_messages_wa_id ON messages(wa_message_id);
CREATE INDEX IF NOT EXISTS idx_pending_docs_trigger ON pending_documents(trigger_wa_message_id);
```

---

## 7. WHATSAPP API INTEGRATION

### 7.1 Webhook Setup
- Inbound + status endpoint: `POST /webhook`
- Verification endpoint: `GET /webhook`
- Verify token must match `WHATSAPP_VERIFY_TOKEN` in env

### 7.2 Webhook Verification (GET /webhook)
```python
# Query params from Meta: hub.mode, hub.verify_token, hub.challenge
if hub_mode == "subscribe" and hub_verify_token == WHATSAPP_VERIFY_TOKEN:
    return PlainTextResponse(hub_challenge)
else:
    raise HTTPException(status_code=403)
```

### 7.3 Incoming Webhook Payload Types [CRITICAL]
Meta sends TWO fundamentally different payload types to the same POST /webhook endpoint. These MUST be handled separately:

**Type 1 — Inbound message** (lead sent a message):
```
body.entry[0].changes[0].value.messages  → exists and is non-empty
body.entry[0].changes[0].value.messages[0].from → sender wa_id
body.entry[0].changes[0].value.messages[0].type → "text","image","audio","document"
body.entry[0].changes[0].value.messages[0].text.body → message text (only if type=="text")
body.entry[0].changes[0].value.messages[0].id → wa_message_id
body.entry[0].changes[0].value.messages[0].timestamp → unix timestamp string
body.entry[0].changes[0].value.contacts[0].profile.name → lead's name (may be missing)
```

**Type 2 — Status update** (delivery/read receipt for a message WE sent):
```
body.entry[0].changes[0].value.statuses  → exists and is non-empty
body.entry[0].changes[0].value.statuses[0].id → wa_message_id of the outbound message
body.entry[0].changes[0].value.statuses[0].status → "sent","delivered","read","failed"
body.entry[0].changes[0].value.statuses[0].recipient_id → lead's wa_id
```

**Detection logic:**
```python
value = body["entry"][0]["changes"][0]["value"]
if "messages" in value and value["messages"]:
    # Type 1: process as inbound message
elif "statuses" in value and value["statuses"]:
    # Type 2: process as delivery status update
else:
    # Unknown payload type: log and ignore
```

### 7.4 Response to Meta [CRITICAL]
Always return HTTP 200 to Meta IMMEDIATELY (before any async processing). If Meta does not receive 200 within 20 seconds, it retries the webhook. Use FastAPI's `BackgroundTasks` to process asynchronously:
```python
@app.post("/webhook")
async def webhook(request: Request, background_tasks: BackgroundTasks):
    body = await request.json()
    background_tasks.add_task(process_webhook, body)
    return {"status": "ok"}
```

### 7.5 Sending a Text Message
```python
url = f"https://graph.facebook.com/v20.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"
headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}", "Content-Type": "application/json"}
payload = {
    "messaging_product": "whatsapp",
    "to": wa_id,
    "type": "text",
    "text": {"body": message_text}
}
response = await httpx_client.post(url, headers=headers, json=payload)
# Extract and return the wa_message_id from response:
# response.json()["messages"][0]["id"]
```

### 7.6 Sending a Document (PDF) — Delivery-Aware [CRITICAL]
Do NOT call this directly. Use the pending_documents queue system:
1. Send the text message → get back `wa_message_id`
2. Insert a row into `pending_documents` with `trigger_wa_message_id = wa_message_id`
3. When the status webhook arrives for that `wa_message_id` with status `"delivered"`:
   - Find matching row in `pending_documents` where status = "waiting"
   - Send the PDF document
   - Update `pending_documents.status = "sent"`

```python
# Actual PDF send call (only called from delivery handler):
payload = {
    "messaging_product": "whatsapp",
    "to": wa_id,
    "type": "document",
    "document": {
        "link": f"{BASE_URL}/uploads/{pdf_filename}",
        "filename": "Property Details.pdf",
        "caption": "Yeh raha property ka full detail 🏠"
    }
}
```

### 7.7 Marking Messages as Read
```python
payload = {
    "messaging_product": "whatsapp",
    "status": "read",
    "message_id": wa_message_id
}
```
Call this after successfully processing each inbound message.

---

## 8. CONVERSATION ENGINE

### 8.1 Conversation States

| Status | bot_active | Bot Behavior |
|--------|-----------|-------------|
| `new` | 1 | Greet, start qualification |
| `in_progress` | 1 | Continue gathering missing fields |
| `qualified` | 1 | Send matching properties, offer site visit |
| `unqualified` | 1 | Politely close conversation |
| `handed_off` | 0 | Silent. Broker handles. |
| `converted` | 1 | Site visit confirmed. Send reminder. |

### 8.2 Qualification Fields
ALL five must be non-null to mark a lead as `qualified`:
1. `purpose` — buy / rent / invest
2. `bhk_preference` — 1BHK / 2BHK / 3BHK / plot / commercial
3. `budget_min` + `budget_max` — budget range in lakhs
4. `preferred_area` — locality in Nashik
5. `timeline` — immediate / 1-3 months / 3-6 months / just looking

### 8.3 Missing Fields Calculation
```python
def get_missing_fields(lead: dict) -> list[str]:
    missing = []
    if not lead["purpose"]: missing.append("purpose")
    if not lead["bhk_preference"]: missing.append("bhk_preference")
    if not lead["budget_min"] or not lead["budget_max"]: missing.append("budget")
    if not lead["preferred_area"]: missing.append("preferred_area")
    if not lead["timeline"]: missing.append("timeline")
    return missing
```

### 8.4 Deterministic Extraction (Pre-LLM Step) [CRITICAL]
Before calling the LLM, run a rule-based extractor on every inbound message. This reduces LLM dependency for common patterns and makes the system more robust.

```python
# Run on EVERY inbound message. Update lead fields ONLY if currently None.

# BHK extraction
BHK_PATTERNS = [
    (r'\b1\s*bhk\b', '1BHK'), (r'\b2\s*bhk\b', '2BHK'), (r'\b3\s*bhk\b', '3BHK'),
    (r'\bone\s*bhk\b', '1BHK'), (r'\btwo\s*bhk\b', '2BHK'), (r'\bthree\s*bhk\b', '3BHK'),
    (r'\b1\s*bedroom\b', '1BHK'), (r'\b2\s*bedroom\b', '2BHK'), (r'\b3\s*bedroom\b', '3BHK'),
    (r'\bplot\b', 'plot'), (r'\bcommercial\b', 'commercial'), (r'\bshop\b', 'commercial'),
]

# Budget extraction — handles formats like "50 lakh", "50L", "₹50", "40-60", "40 se 60"
BUDGET_PATTERNS = [
    r'(\d+)\s*(?:se|to|-)\s*(\d+)\s*(?:lakh|l\b|lac)',   # range: 40 se 60 lakh
    r'(\d+)\s*(?:lakh|l\b|lac)',                           # single: 50 lakh
    r'₹\s*(\d+)',                                          # ₹50
    r'(\d+)\s*k\b',                                        # 40k (treat as thousands, not lakhs)
]

# Purpose extraction
BUY_KEYWORDS = ['buy', 'kharidna', 'purchase', 'lena hai', 'invest']
RENT_KEYWORDS = ['rent', 'kiraya', 'lease', 'renting', 'monthly']

# Area extraction — Nashik locality list
NASHIK_AREAS = [
    'gangapur road', 'nashik road', 'college road', 'satpur', 'ambad',
    'indira nagar', 'panchvati', 'canada corner', 'deolali', 'cidco',
    'new nashik', 'old nashik', 'mhasrul', 'trimbak road', 'adgaon',
]

# Timeline extraction
TIMELINE_KEYWORDS = {
    'immediate': ['immediately', 'jaldi', 'asap', 'urgent', 'abhi', 'this month'],
    '1-3 months': ['1 month', '2 month', '3 month', 'few months', 'soon'],
    '3-6 months': ['3-6', '4 month', '5 month', '6 month'],
    'just looking': ['just looking', 'exploring', 'dekhna tha', 'not urgent', 'future'],
}

# Return dict of extracted fields. Only non-None values are returned.
# Do NOT overwrite already-filled lead fields.
```

**IMPORTANT:** The extractor uses case-insensitive matching. Input text should be lowercased before matching. After extraction, if any new fields were found, update the lead record in DB immediately before calling the LLM.

### 8.5 Handoff Intent Detection [CRITICAL]
Do NOT trigger handoff on casual words like "bhai", "sir", "yaar". These are normal Hinglish address terms.

Trigger `SUGGEST_HANDOFF` ONLY when the lead explicitly requests human contact:
```python
EXPLICIT_HANDOFF_PHRASES = [
    'agent se baat', 'human se baat', 'directly baat', 'call me', 'call karo',
    'call karein', 'phone karo', 'mujhe call', 'directly contact', 'ek baar baat',
    'real person', 'actual person', 'broker se baat', 'sir se baat',
]
# Match on full message, case-insensitive, after stripping punctuation
```

`SUGGEST_HANDOFF` sets `handoff_suggested = 1` on the lead and notifies broker. It does NOT set `bot_active = 0` — the broker must explicitly run the `takeover` command to silence the bot. Until then, bot continues to assist but flags the lead as needing human attention.

### 8.6 LLM Client with Fallback Chain [CRITICAL]

```python
MODEL_CHAIN = [
    "gemini-2.0-flash",     # Primary
    "gemini-1.5-flash",     # Fallback 1
    None,                    # Fallback 2: static template (no API call)
]

BACKOFF_SECONDS = [1, 2, 4]  # exponential backoff between retries

async def call_llm_with_fallback(prompt: str, lead: dict) -> dict:
    for i, model in enumerate(MODEL_CHAIN):
        if model is None:
            return build_static_fallback_response(lead)
        try:
            await asyncio.sleep(BACKOFF_SECONDS[i] if i > 0 else 0)
            response = await call_gemini(model, prompt)
            validated = validate_llm_response(response)
            if validated:
                return validated
            # If validation fails, try next model
        except Exception as e:
            log_error(f"LLM call failed on {model}: {e}")
            continue
    return build_static_fallback_response(lead)
```

**Static fallback response** (when all models fail):
- If missing fields exist: ask about the FIRST missing field using a hardcoded Hinglish template
- If all fields filled: "Main ek second mein property details check karke batati hoon 😊"
- These templates must be varied — maintain a list of 3 per field, rotate using `(follow_up_count % 3)` to avoid repetition

### 8.7 Response Guardrails — Anti-Repetition [CRITICAL]

Before building the prompt, check the last 2 outbound bot messages:
```python
async def get_last_bot_questions(lead_wa_id: str) -> list[str]:
    # Return content of last 2 outbound messages for this lead
    # Returns list of strings

def get_field_asked_in_recent_messages(recent_bot_messages: list[str]) -> str | None:
    # Detect which qualification field was asked in recent bot messages
    # Check for budget keywords, BHK keywords, area keywords, timeline keywords
    # Return field name ("budget", "bhk_preference", etc.) or None
```

Pass to LLM prompt: `"recently_asked_field": "budget"` — the LLM must NOT ask about this field again. It should ask about a different missing field instead.

### 8.8 Per-Lead Processing Lock [CRITICAL]
WhatsApp users sometimes send multiple messages rapidly. Without a lock, two concurrent requests for the same lead cause race conditions (duplicate responses, incorrect state).

```python
async def try_acquire_lock(wa_id: str) -> bool:
    # Atomic SQLite update:
    # UPDATE leads SET processing_lock=1
    # WHERE wa_id=? AND processing_lock=0
    # Returns True if 1 row was updated (lock acquired), False if already locked

async def release_lock(wa_id: str):
    # UPDATE leads SET processing_lock=0 WHERE wa_id=?

# Usage in message processor:
acquired = await try_acquire_lock(wa_id)
if not acquired:
    # Another message is being processed for this lead. Queue/drop this one.
    # For MVP: log and return. The lead will follow up.
    return
try:
    await process_message(...)
finally:
    await release_lock(wa_id)
```

### 8.9 LLM Prompt Design

#### System Prompt (built by `prompt_builder.py`):
```
You are an AI assistant named "Priya" working for {BROKER_BUSINESS_NAME} in Nashik.
You help qualify property buyers and schedule site visits for {BROKER_NAME}.

YOUR PERSONALITY:
- Friendly, warm, professional
- Write in Hinglish (natural mix of Hindi and English)
- Never use bullet points or numbered lists
- Keep replies to 1-2 short sentences maximum
- Do not say "I am an AI" or "I am a bot". If asked, say you're Priya from the team.
- Never fabricate property details not in the knowledge base below
- Acknowledge what the lead said before asking the next question

CURRENT LEAD DATA:
{json.dumps(lead_dict, indent=2)}

MISSING QUALIFICATION FIELDS (gather these — NOT all at once):
{json.dumps(missing_fields)}

RECENTLY ASKED FIELD (do NOT ask about this again):
{recently_asked_field or "none"}

AVAILABLE MATCHING PROPERTIES:
{json.dumps(matching_properties)}

CONVERSATION HISTORY (last 10 messages, oldest first):
{json.dumps(last_10_messages)}

RULES:
1. Ask exactly ONE question per reply
2. Acknowledge the lead's last message briefly before asking
3. Do NOT ask about {recently_asked_field} — pivot to another missing field
4. When all fields are filled → set action to "QUALIFIED"
5. When a matching property exists and lead is qualified → set action to "SEND_PROPERTY"
6. When lead explicitly requests human contact → set action to "SUGGEST_HANDOFF"
7. When lead wants to see a property → set action to "BOOK_SITE_VISIT"
8. When no property matches → set action to "NO_MATCH"
9. When lead is clearly outside scope (wrong city etc.) → set action to "UNQUALIFIED"

RESPOND IN THIS EXACT JSON FORMAT. No markdown, no extra text, only valid JSON:
{
  "reply": "your message here",
  "action": "NONE | QUALIFIED | SEND_PROPERTY | BOOK_SITE_VISIT | SUGGEST_HANDOFF | NO_MATCH | UNQUALIFIED",
  "property_id": null or integer,
  "confidence": "high | medium | low",
  "extracted_data": {
    "name": null or string,
    "purpose": null or string,
    "bhk_preference": null or string,
    "budget_min": null or integer,
    "budget_max": null or integer,
    "preferred_area": null or string,
    "timeline": null or string
  }
}
```

#### LLM Call Config:
```python
generation_config = {
    "temperature": 0.4,
    "max_output_tokens": 400,
    "response_mime_type": "application/json",
}
```

### 8.10 LLM Response Validation [CRITICAL]

```python
VALID_ACTIONS = {"NONE","QUALIFIED","SEND_PROPERTY","BOOK_SITE_VISIT","SUGGEST_HANDOFF","NO_MATCH","UNQUALIFIED"}
VALID_BHK = {"1BHK","2BHK","3BHK","plot","commercial", None}
VALID_PURPOSE = {"buy","rent","invest", None}
VALID_TIMELINE = {"immediate","1-3 months","3-6 months","just looking", None}

def validate_llm_response(raw_text: str) -> dict | None:
    try:
        data = json.loads(raw_text)
        assert isinstance(data.get("reply"), str) and len(data["reply"]) > 0
        assert data.get("action") in VALID_ACTIONS
        assert data.get("property_id") is None or isinstance(data["property_id"], int)
        extracted = data.get("extracted_data", {})
        assert extracted.get("bhk_preference") in VALID_BHK
        assert extracted.get("purpose") in VALID_PURPOSE
        assert extracted.get("timeline") in VALID_TIMELINE
        budget_min = extracted.get("budget_min")
        budget_max = extracted.get("budget_max")
        if budget_min and budget_max:
            assert budget_min <= budget_max
        return data
    except (json.JSONDecodeError, AssertionError, KeyError):
        return None  # Triggers fallback model
```

### 8.11 Extracted Data Merge Rules [CRITICAL]
When merging LLM-extracted data into the lead record:
- NEVER overwrite a non-None field with None
- NEVER overwrite a non-None field with a different value from LLM unless confidence is "high"
- ALWAYS trust the DeterministicExtractor (Section 8.4) over LLM for budget/BHK/area fields
- For name: accept any non-None value from LLM if lead.name is currently None

### 8.12 Full Message Processing Flow

```
1.  Receive inbound webhook from Meta
2.  Return HTTP 200 immediately via BackgroundTask
3.  Detect payload type (inbound message vs. status update)

IF STATUS UPDATE:
    4a. Find outbound message by wa_message_id
    4b. Update messages.delivery_status
    4c. If status == "delivered": check pending_documents for this wa_message_id
    4d. If pending document found: send PDF, update pending_documents.status = "sent"
    DONE.

IF INBOUND MESSAGE:
    4.  Extract: wa_id, text, wa_message_id, timestamp, contact_name
    5.  Check duplicate: if wa_message_id exists in messages table → return (do nothing)
    6.  If wa_id == BROKER_WHATSAPP_NUMBER → handle as broker command (Section 9) → return
    7.  Try acquire per-lead lock → if fails, log and return
    8.  Get or create lead record
    9.  If message type != "text": send "Main sirf text messages padh sakti hoon" → release lock → return
    10. Save inbound message to messages table
    11. Update lead.last_inbound_at = now (ONLY this field for inbound)
    12. If bot_active == 0: release lock → return (broker has taken over)
    13. Check handoff_suggested == 1 and still no broker takeover → add note to prompt
    14. Run DeterministicExtractor on message text → update lead fields (non-null only)
    15. Recalculate missing_fields after deterministic extraction
    16. If no missing_fields: set status = 'qualified' (if not already)
    17. Get last 10 messages for this lead
    18. Get recently_asked_field from last 2 bot messages
    19. Get matching properties from DB (Section 11)
    20. Build LLM prompt
    21. Call LLM with fallback chain
    22. Validate and parse LLM response
    23. Merge extracted_data into lead (Section 8.11)
    24. Update lead status based on action
    25. Execute action:
        - NONE: send reply text
        - QUALIFIED: send reply text, notify broker (if not already notified for this status)
        - SEND_PROPERTY: send reply text, queue PDF in pending_documents
        - BOOK_SITE_VISIT: create site_visit record, update lead status='converted', send reply, notify broker
        - SUGGEST_HANDOFF: set handoff_suggested=1, send reply, notify broker
        - NO_MATCH: send reply, notify broker
        - UNQUALIFIED: set status='unqualified', send reply
    26. Save outbound message to messages table
    27. Update lead.last_outbound_at = now
    28. Mark inbound message as read (WhatsApp API)
    29. Release per-lead lock
```

---

## 9. BROKER COMMANDS (Admin via WhatsApp)

Any message from `BROKER_WHATSAPP_NUMBER` is treated as a command, never as a lead.

### 9.1 Command Reference

| Command | Format | Action |
|---------|--------|--------|
| List active leads | `leads` | Formatted list of all leads not unqualified/converted |
| View lead detail | `lead 91XXXXXXXXXX` | Full lead info + last 5 messages |
| Take over lead | `takeover 91XXXXXXXXXX` | Sets bot_active=0 |
| Return bot to lead | `botback 91XXXXXXXXXX` | Sets bot_active=1 |
| Add note | `note 91XXXXXXXXXX your note here` | Appends to lead.notes |
| Confirm site visit | `confirm 91XXXXXXXXXX` | Sets site_visit.confirmed=1, sends confirmation to lead |
| Help | `help` | Lists all commands |

### 9.2 Broker Notifications — Meaningful Transitions Only [CRITICAL]
Notify broker ONLY when `qualification_status` changes to a new value OR `handoff_suggested` changes from 0 to 1. Track this with `last_notified_status`.

Do NOT notify broker for:
- Every single message
- Status staying the same
- NONE actions

Notify broker for:
- `new → in_progress` (first qualification started) — SKIP. Too noisy.
- `in_progress → qualified` — YES. Warm lead.
- `qualified → converted` (site visit booked) — YES. Hot lead.
- `handoff_suggested` set to 1 — YES. Lead wants human.
- `NO_MATCH` action — YES. Qualified lead but no matching property.

### 9.3 Broker Notification Format
```
🔔 {notification_title}

👤 {name or "Unknown"} · {wa_id}
🏠 {bhk_preference} to {purpose} · {preferred_area}
💰 ₹{budget_min}L – ₹{budget_max}L
⏰ Timeline: {timeline}
📍 Status: {status}

Reason: {human-readable reason}

Commands:
• takeover {wa_id}
• lead {wa_id}
```

---

## 10. COLD LEAD FOLLOW-UP SYSTEM

### 10.1 Follow-Up Eligibility Rules [CRITICAL]
A lead is eligible for follow-up when ALL of the following are true:
- `qualification_status` IN ('new', 'in_progress')
- `bot_active == 1`
- `follow_up_count < 2`
- `last_inbound_at` was more than 24 hours ago (use `last_inbound_at`, NOT `last_outbound_at`)
- `handoff_suggested == 0` (don't follow up if broker is already handling)

### 10.2 Follow-Up Schedule
APScheduler cron: every day at 10:00 AM IST = `hour=4, minute=30` in UTC.

```python
for lead in eligible_leads:
    lead.follow_up_count += 1
    if lead.follow_up_count == 1:
        message = FOLLOWUP_TEMPLATE_1[lead.follow_up_count % 3]  # rotate 3 variants
    elif lead.follow_up_count == 2:
        message = FOLLOWUP_TEMPLATE_2[lead.follow_up_count % 3]
    
    send_whatsapp_text(lead.wa_id, message.format(name=lead.name or "ji"))
    
    if lead.follow_up_count >= 2:
        lead.qualification_status = 'unqualified'
        lead.bot_active = 0
```

### 10.3 Follow-Up Message Templates (3 variants each to avoid repetition)

**Template Set 1 (first follow-up):**
```python
FOLLOWUP_TEMPLATE_1 = [
    "Namaste {name}! Main Priya, {BROKER_BUSINESS_NAME} se. Aapne property ke baare mein poochha tha — kya abhi bhi dekhna hai? 😊",
    "Hi {name}! Priya here from {BROKER_BUSINESS_NAME}. Property search chal rahi hai? Hamare paas kuch fresh options aaye hain 🏠",
    "Hello {name}! Bas check kar rahi thi — kya aap Nashik mein property dhundh rahe hain? Help kar sakti hoon 😊",
]

FOLLOWUP_TEMPLATE_2 = [
    "Hi {name}, last message kar rahi hoon — kya property search abhi bhi chal rahi hai? Batayein, main yahan hoon 🙂",
    "{name} ji, ek baar aur poochh rahi hoon — kya 2BHK ya 3BHK ke options dekhne hain? Bata dein toh arrange karein.",
    "Namaste {name}! Agar kabhi bhi property dekhni ho Nashik mein toh {BROKER_BUSINESS_NAME} ko zaroor yaad karein 🏠",
]
```

---

## 11. PROPERTY MATCHING LOGIC

### 11.1 Matching Query
```python
async def find_matching_properties(lead: dict) -> list[dict]:
    # Step 1: Strict match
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
    results = await db.fetch(query, [
        lead["purpose"], lead["bhk_preference"],
        lead["budget_max"], lead["budget_min"],
        lead["preferred_area"], lead["preferred_area"]
    ])
    
    if results:
        return results
    
    # Step 2: Relax area constraint
    query_no_area = """
        SELECT * FROM properties
        WHERE is_active = 1 AND purpose = ? AND bhk = ?
          AND price_min <= ? AND price_max >= ?
        ORDER BY price_min ASC LIMIT 3
    """
    results = await db.fetch(query_no_area, [
        lead["purpose"], lead["bhk_preference"],
        lead["budget_max"], lead["budget_min"]
    ])
    
    if results:
        return results
    
    # Step 3: Relax BHK constraint too
    query_loose = """
        SELECT * FROM properties
        WHERE is_active = 1 AND purpose = ?
          AND price_min <= ? AND price_max >= ?
        ORDER BY price_min ASC LIMIT 3
    """
    return await db.fetch(query_loose, [
        lead["purpose"], lead["budget_max"], lead["budget_min"]
    ])
```

---

## 12. ADMIN WEB PANEL

Single HTML file served by FastAPI. No React, no framework. Vanilla JS + CSS only.

### 12.1 Lead Prioritization Display [CRITICAL]
Leads are shown with priority labels:
```python
def get_lead_priority(lead: dict) -> str:
    if lead["handoff_suggested"] or lead["site_visit_scheduled"]:
        return "🔥 HOT"
    if lead["qualification_status"] == "qualified":
        return "🟠 WARM"
    if lead["qualification_status"] == "in_progress":
        return "🟡 ACTIVE"
    return "⚪ COLD"
```

### 12.2 Next Best Action
Show broker what to do next for each lead:
```python
def get_next_action(lead: dict) -> str:
    if lead["handoff_suggested"] and not lead["bot_active"] == 0:
        return "Wants to speak directly → run: takeover " + lead["wa_id"]
    if lead["site_visit_scheduled"] and not lead["site_visit_confirmed"]:
        return "Site visit pending confirmation → run: confirm " + lead["wa_id"]
    if lead["qualification_status"] == "qualified" and not lead["site_visit_scheduled"]:
        return "Qualified — bot will offer site visit"
    if lead["follow_up_count"] >= 2:
        return "Cold — no more follow-ups"
    return "Bot is handling"
```

### 12.3 Admin Panel Routes
```
GET  /admin                        → Serve admin.html
GET  /api/leads                    → All leads, sorted by priority then last_inbound_at
GET  /api/leads/{wa_id}            → Single lead + last 20 messages
GET  /api/leads/{wa_id}/messages   → All messages for lead
POST /api/properties               → Add property (JSON)
PUT  /api/properties/{id}          → Edit property
DELETE /api/properties/{id}        → Soft delete (set is_active=0)
POST /api/properties/{id}/upload   → Upload PDF (multipart/form-data)
GET  /uploads/{filename}           → Serve uploaded files (FastAPI StaticFiles)
```

---

## 13. FILE STRUCTURE

```
project-root/
├── .env
├── requirements.txt
├── main.py                         ← FastAPI app entry point
├── database.py                     ← aiosqlite connection + table creation + indexes
├── queries.py                      ← ALL DB query functions (no raw SQL elsewhere)
├── routes/
│   ├── webhook.py                  ← POST /webhook + GET /webhook
│   └── admin.py                    ← All /api/* and /admin routes
├── services/
│   ├── whatsapp.py                 ← All WhatsApp API calls (send text, doc, mark read)
│   ├── gemini.py                   ← Gemini calls + fallback chain + validation
│   ├── conversation_engine.py      ← Main orchestrator (all 29 steps from 8.12)
│   ├── deterministic_extractor.py  ← Regex/keyword extraction (Section 8.4)
│   ├── handoff_detector.py         ← Explicit handoff intent detection (Section 8.5)
│   ├── broker_commands.py          ← Parse and handle broker WhatsApp commands
│   ├── delivery_tracker.py         ← Handles status webhooks + pending_documents
│   └── scheduler.py                ← APScheduler cold lead follow-up jobs
├── utils/
│   ├── prompt_builder.py           ← Builds LLM system prompt (Section 8.9)
│   ├── notification_builder.py     ← Builds broker notification messages (Section 9.3)
│   └── lead_priority.py            ← Priority + next action helpers (Section 12.2)
├── public/
│   └── admin.html                  ← Single-page admin panel
└── uploads/                        ← PDFs + property images (add to .gitignore)
```

---

## 14. SAMPLE SEED DATA

Insert on startup if `properties` table is empty:
```python
SEED_PROPERTIES = [
    {
        "title": "2BHK Ready Possession - Gangapur Road",
        "bhk": "2BHK", "area": "Gangapur Road",
        "price_min": 45, "price_max": 55, "purpose": "buy",
        "description": "Ready possession 2BHK, 900 sqft, 3rd floor, parking. Near Gangapur Road Naka.",
        "pdf_filename": None, "image_filename": None
    },
    {
        "title": "3BHK Under Construction - Nashik Road",
        "bhk": "3BHK", "area": "Nashik Road",
        "price_min": 55, "price_max": 70, "purpose": "buy",
        "description": "RERA registered. Possession in 18 months. Loan approved project.",
        "pdf_filename": None, "image_filename": None
    },
    {
        "title": "1BHK for Rent - College Road",
        "bhk": "1BHK", "area": "College Road",
        "price_min": 8, "price_max": 10, "purpose": "rent",
        "description": "Semi-furnished, ground floor, available immediately.",
        "pdf_filename": None, "image_filename": None
    }
]
```

---

## 15. ERROR HANDLING

| Scenario | Handling |
|----------|---------|
| Gemini returns invalid JSON | Validate → fallback model → fallback 2 → static template |
| All LLM calls fail | Send static Hinglish fallback, log to `logs/errors.log` |
| WhatsApp API non-2xx | Log with lead wa_id + status code + response body. Do NOT auto-retry. |
| Duplicate webhook (same wa_message_id) | Check messages table → skip if exists → return 200 |
| Non-text message (voice, image, sticker) | Send "Main sirf text padh sakti hoon" → log message type |
| Per-lead lock already held | Log + return (do not queue for MVP) |
| PDF file not found in /uploads | Log error, send text-only response without queueing document |
| Budget_min > budget_max from LLM | Swap them silently before saving |
| Scheduler runs while server is restarting | APScheduler handles missed jobs on restart via `misfire_grace_time=3600` |

All errors log to `logs/errors.log` with: timestamp, wa_id (if available), error type, full traceback.

---

## 16. WHAT TO BUILD LATER (NOT IN MVP)

- [ ] Multi-broker / multi-tenant support
- [ ] Admin panel authentication
- [ ] Google Calendar integration for site visits
- [ ] Voice message transcription (Whisper API)
- [ ] WhatsApp template messages (for marketing broadcasts)
- [ ] Email notifications to broker
- [ ] Analytics dashboard (conversion rates, avg qualification time)
- [ ] CRM integration
- [ ] Lead scoring algorithm
- [ ] Automated property listing import from MagicBricks/NoBroker

---

## 17. MVP BUILD SEQUENCE

**Phase 1 — Foundation (Day 1–2)**
1. Initialize project, install dependencies from requirements.txt
2. Set up `.env` file, verify all credentials work (test Gemini API key, WhatsApp token)
3. Create `database.py` — all tables + indexes on startup
4. Set up FastAPI app in `main.py` with `/health` endpoint
5. Set up ngrok, configure WhatsApp webhook URL in Meta dashboard
6. Implement GET /webhook verification

**Phase 2 — Core Message Flow (Day 3–5)**
7. Implement `whatsapp.py` — send text, mark read
8. Implement POST /webhook — payload type detection, return 200 background task
9. Implement `deterministic_extractor.py`
10. Implement `handoff_detector.py`
11. Implement `gemini.py` — call + fallback chain + validation
12. Implement `prompt_builder.py`
13. Implement `conversation_engine.py` — full 29-step flow
14. End-to-end test: message the WhatsApp number and get a reply

**Phase 3 — Features (Day 6–8)**
15. Implement `broker_commands.py`
16. Implement `notification_builder.py`
17. Implement `delivery_tracker.py` + `pending_documents` queue
18. Implement `scheduler.py` — cold lead follow-up
19. Implement property matching in `queries.py`

**Phase 4 — Admin Panel (Day 9–10)**
20. Build `admin.html` with lead table (priority sorted), property CRUD, PDF upload
21. Implement all `/api/*` routes in `admin.py`
22. Configure FastAPI StaticFiles for `/uploads`

**Phase 5 — Hardening (Day 11–12)**
23. Add all error handling from Section 15
24. Test duplicate message detection
25. Test per-lead lock with rapid message sending
26. Seed DB with sample properties (Section 14)
27. Run full demo script (Section 18) end-to-end

---

## 18. DEMO SCRIPT

Rehearse this before visiting any broker. Practice until smooth.

**You (playing lead):** `"bhai 2bhk chahiye gangapur road pe"`
**Bot:** Should acknowledge "2BHK Gangapur Road" (confirm deterministic extractor picked it up) and ask about purpose or budget.

**You:** `"buy karna hai, 45 se 55 lakh mein"`
**Bot:** Should ask about timeline. Budget and purpose now filled.

**You:** `"jaldi chahiye, asap"`
**Bot:** Should mark as qualified, say "Perfect! Mere paas ek option hai" and send property description.

**You:** `"dekhna chahta hoon"`
**Bot:** Should ask for preferred date for site visit.

**You:** `"Saturday ko"`
**Bot:** Should confirm site visit booked. Broker gets WhatsApp notification.

**Show broker on their phone:** The WhatsApp notification they received.
**Show broker on laptop:** Admin panel — lead shows as 🔥 HOT, next action shown.
**Show broker:** Type `lead 91XXXXXXXXXX` on their WhatsApp → get full lead summary.

---

*Document Version: 2.0 | Stack: Python / FastAPI | Last Updated: March 2026*
