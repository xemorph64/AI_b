# 🏠 MVP Deep-Dive Assessment — AI Lead Recovery Agent

## Part A: Is the MVP Fully Working?

**Short Answer: Mostly yes, but with several bugs and gaps that would break a real demo.**

The core happy-path works: a WhatsApp message comes in → webhook receives it → deterministic extractor + Gemini LLM qualifies the lead → bot replies → properties are matched → PDF documents are sent → broker gets notified → follow-up scheduler runs for cold leads. The [smoke_flow.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/scripts/smoke_flow.py) test script confirms this flow with mocked WhatsApp/LLM calls.

**However, the following issues mean it is NOT fully production/demo-ready:**

---

## Part B: Detailed Findings

### 🔴 CRITICAL BUGS (Will break during a live demo)

| # | Issue | File(s) | Detail |
|---|-------|---------|--------|
| 3 | **Stale lock can permanently freeze a lead** | [queries.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py) L68-83 | If the server crashes after [try_acquire_lock()](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py#68-80) but before [release_lock()](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py#82-84), that lead's `processing_lock = 1` stays forever. While [clear_all_processing_locks()](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py#86-93) is called at startup, a crash during background task processing (which runs after HTTP response) can still leave stale locks between restarts. |
| 4 | **Broker inbound messages ARE saved** (previous assessment was wrong) but **non-text messages for regular leads skip inbound storage** | [conversation_engine.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/conversation_engine.py) L231-243 | When a lead sends an image/voice, the outbound "I can only read text" reply is saved, but the original inbound message is never inserted into [messages](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py#129-144). This creates orphan conversations. |
| 5 | **[update_lead_fields](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py#45-58) is vulnerable to SQL injection via key names** | [queries.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py) L45-57 | Field names from [extracted_data](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/conversation_engine.py#66-95) dict are f-string interpolated directly into SQL: `f"{key} = ?"`. If the LLM returns a malicious key name like `"name; DROP TABLE leads--"`, it becomes raw SQL. The trusted LLM JSON schema makes this unlikely but it's a real risk. |
| 6 | **`genai.configure()` has a flag guard but no thread-safety** | [gemini.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/gemini.py) L136-146 | The `_is_genai_configured` boolean is checked without a lock. In concurrent webhook processing, two coroutines could call `genai.configure()` simultaneously on first startup. |

### 🟡 MODERATE BUGS

| # | Issue | File(s) | Detail |
|---|-------|---------|--------|
| 7 | **Budget "k" pattern is wrong for rental leads** | [deterministic_extractor.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/deterministic_extractor.py) L81-86 | A lead saying "10k rent" → `10 / 100 = 0.1 lakhs` → `max(1, round(0.1)) = 1` → budget saved as ₹1L-1L, which is wrong. Rental budgets in thousands (₹8000-15000) are common. |
| 8 | **[_extract_purpose](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/deterministic_extractor.py#91-99) doesn't lower-case before matching** | [deterministic_extractor.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/deterministic_extractor.py) L91-98 | The [text](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/whatsapp.py#42-61) parameter is already lowered by the caller [extract_fields](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/deterministic_extractor.py#115-146), so this works. BUT the keywords `"lena hai"` won't match because it's a phrase — if user writes `"lena  hai"` (double space), it fails. Minor but real. |
| 9 | **Admin sorting produces correct result by accident** | [routes/admin.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/routes/admin.py) L44-46 | The code sorts by `last_inbound_at DESC` first, then by priority. Since Python's sort is stable, the final sort by priority (HOT=0 ascending) correctly puts HOT leads first. This is correct but fragile — any change to sort order could break it. |
| 10 | **[site_visit_confirmed](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py#294-313) is injected by admin route but not by conversation engine** | [routes/admin.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/routes/admin.py) L39, [utils/lead_priority.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/utils/lead_priority.py) L15 | [get_next_action()](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/utils/lead_priority.py#11-22) checks `lead.get("site_visit_confirmed")` which is added by the admin API route but NOT available when [lead_priority](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/utils/lead_priority.py#1-9) is called from other contexts. |
| 11 | **Scheduler cron runs at 4:30 UTC** — that's 10:00 AM IST | [scheduler.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/scheduler.py) L60-61 | Follow-ups sent at 10 AM are okay, but may not be optimal. The cron should probably be configurable. |
| 12 | **No deduplication for status webhook events** | [delivery_tracker.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/delivery_tracker.py) | Meta can send the same status update multiple times. No check for duplicate processing. |

### 🏗️ CODE QUALITY & MODULARITY ISSUES

| # | Issue | Detail |
|---|-------|--------|
| 1 | **[conversation_engine.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/services/conversation_engine.py) is a 322-line god-module** | It handles: webhook parsing, broker commands routing, field extraction, LLM calling, action execution, property matching, lock management, broker notifications. Should be split into at least 3-4 focused modules. |
| 2 | **No configuration module** — env vars accessed via `os.getenv()` in 8+ scattered files | Should have a single `config.py` that loads and validates all config at startup. |
| 3 | **Magic strings everywhere** — `"new"`, `"in_progress"`, `"qualified"`, `"converted"`, `"unqualified"`, `"handed_off"` scattered across files | Should be enums or constants in one place. |
| 4 | **No type definitions/models** — Lead, Message, Property are all [dict](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py#9-11) everywhere | Should use Pydantic models or dataclasses for type safety. |
| 5 | **[database.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/database.py) mixes schema definition with seed data** | SEED_PROPERTIES should be in a separate `seed.py` or config file. |
| 6 | **No [__init__.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/utils/__init__.py) re-exports** | The [__init__.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/utils/__init__.py) files in routes/services/utils are empty. Minor but should export key symbols. |
| 7 | **[queries.py](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/queries.py) is a 438-line flat file** | Should be split by domain: `lead_queries.py`, `message_queries.py`, `property_queries.py`, `site_visit_queries.py`. |
| 8 | **No docstrings anywhere** | Not a single function has a docstring across the entire codebase. |
| 9 | **Inconsistent error handling** — some places raise, some return None, some silently continue | Need a consistent error handling strategy. |
| 10 | **[PRD_v2_RealEstate_WhatsApp_Agent_Python.md](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/PRD_v2_RealEstate_WhatsApp_Agent_Python.md) is 43KB** sitting in project root | Should be in a `docs/` folder. |

### 🎨 ADMIN DASHBOARD GAPS

The current [admin.html](file:///c:/Users/Ojas%20Bhalerao/Documents/AI_b/public/admin.html) is a 107-line bare-bones page with:
- A plain HTML table for leads
- A basic form for adding/updating properties
- No styling beyond minimal CSS
- No conversation viewer
- No analytics/stats
- No property listing view
- No authentication
- No responsive design
- No dark mode or modern aesthetics

**This is the single biggest gap for a pitch-ready MVP. Use Streamlit UI for it**

### ✅ WHAT'S WORKING WELL

| Component | Assessment |
|-----------|------------|
| **WhatsApp webhook integration** | Clean, correct, handles verification + message receipt properly |
| **Gemini LLM integration** | Good fallback chain (flash → 1.5-flash → static), JSON response validation, budget swap logic |
| **Deterministic extractor** | Solid regex-based field extraction for BHK, budget, area, purpose, timeline |
| **Broker command system** | Clean command parsing: help, leads, lead, takeover, botback, note, confirm |
| **Lead qualification state machine** | Proper status transitions: new → in_progress → qualified → converted |
| **Property matching** | Smart 3-tier fallback: strict match → no-area → loose |
| **Follow-up scheduler** | Good logic: 2 follow-ups, then mark unqualified |
| **Document delivery pipeline** | Creative use of delivery webhook to trigger PDF send |
| **Processing lock** | Good deduplication mechanism to prevent double-processing |
| **Prompt engineering** | Well-crafted Hinglish prompt with clear rules and JSON schema |

---

## Part C: Detailed AI Prompt for Fixing Everything

> **Copy-paste the prompt below and give it to an AI assistant to implement all fixes.**

---

````
# TASK: Make the AI Lead Recovery Agent MVP Clean, Modular, and Production-Ready

You are working on a Python FastAPI project located at `c:\Users\Ojas Bhalerao\Documents\AI_b`. This is an AI-powered WhatsApp chatbot for real estate lead qualification. The backend is mostly functional but needs bug fixes, code cleanup, modularization, and a proper admin dashboard to be MVP-ready.

## PROJECT CONTEXT
- **Stack:** Python 3.12+, FastAPI, aiosqlite (SQLite), Google Gemini API, WhatsApp Cloud API, APScheduler, **Streamlit** (for admin dashboard)
- **Purpose:** WhatsApp bot "Priya" for Nashik real estate broker — auto-qualifies leads, sends property PDFs, books site visits, notifies broker
- **Current state:** Core flow works but has bugs, no tests, 107-line barebones admin page, code is not modular

---

## PHASE 1: CODE CLEANUP & MODULARIZATION (Do this first)

### 1.1 Create a centralized config module
Create `config.py` in the project root:
- Load ALL environment variables in one place using Pydantic `BaseSettings`
- Validate required vars at import time with clear error messages
- Export a singleton `settings` object
- Variables needed: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `BROKER_WHATSAPP_NUMBER`, `BROKER_NAME`, `BROKER_BUSINESS_NAME`, `GEMINI_API_KEY`, `PORT`, `BASE_URL`, `NODE_ENV`
- Remove ALL `os.getenv()` calls from other files and replace with `from config import settings`

### 1.2 Create status/action constants
Create `constants.py` in the project root:
- Define `LeadStatus` enum with values: `NEW`, `IN_PROGRESS`, `QUALIFIED`, `CONVERTED`, `UNQUALIFIED`, `HANDED_OFF`
- Define `Action` enum with values: `NONE`, `QUALIFIED`, `SEND_PROPERTY`, `BOOK_SITE_VISIT`, `SUGGEST_HANDOFF`, `NO_MATCH`, `UNQUALIFIED`
- Define `MessageDirection` enum: `INBOUND`, `OUTBOUND`
- Define `Priority` enum: `HOT`, `WARM`, `ACTIVE`, `COLD`
- Replace ALL magic strings across the codebase with these enums

### 1.3 Create data models
Create `models.py` in the project root:
- Define Pydantic models for: `Lead`, `Message`, `Property`, `SiteVisit`, `PendingDocument`
- Use these models as return types from query functions instead of raw dicts
- This improves type safety and makes the codebase self-documenting

### 1.4 Split `queries.py` into domain modules
Create a `queries/` package directory:
- `queries/__init__.py` — re-export everything for backward compatibility
- `queries/leads.py` — all lead CRUD: `get_lead_by_wa_id`, `create_lead`, `get_or_create_lead`, `update_lead_fields`, `get_all_leads`, `get_active_leads_for_broker`, `get_eligible_followup_leads`, `append_lead_note`, lock functions
- `queries/messages.py` — all message CRUD: `insert_message`, `message_exists_by_wa_message_id`, `get_last_messages`, `get_last_bot_messages`, `update_message_delivery_status`
- `queries/properties.py` — all property CRUD: `get_property_by_id`, `find_matching_properties`, `upsert_property`, `soft_delete_property`, `list_properties`
- `queries/site_visits.py` — all site visit CRUD: `create_site_visit`, `get_latest_site_visit`, `confirm_latest_site_visit`, `get_latest_site_visit_confirmed_map`
- `queries/documents.py` — pending document CRUD: `create_pending_document`, `get_pending_document_by_trigger`, `update_pending_document_status`

### 1.5 Split `conversation_engine.py` into focused modules
Refactor `services/conversation_engine.py` (currently 322 lines, does too much):
- `services/conversation_engine.py` — keep only the main `process_inbound_message` orchestration (under 100 lines)
- `services/action_executor.py` — move `_execute_action` function here
- `services/data_merger.py` — move `merge_extracted_data` function here
- `services/broker_notifier.py` — move `notify_broker_if_needed` function here
- Keep `process_webhook_payload` in conversation_engine.py as the entry point

### 1.6 Move seed data out of database.py
- Move `SEED_PROPERTIES` from `database.py` to a new `seed_data.py` file
- `database.py` should only contain connection management + schema DDL
- Import seed data only when needed during `init_db()`

### 1.7 Add docstrings to ALL functions
- Every function and class must have a one-line docstring explaining what it does
- For complex functions (e.g., `process_inbound_message`, `merge_extracted_data`, `find_matching_properties`), add parameter descriptions

### 1.8 Move `PRD_v2_RealEstate_WhatsApp_Agent_Python.md` to `docs/` folder

### 1.9 Clean up field name safety in `update_lead_fields`
In `queries/leads.py` (previously `queries.py`), the `update_lead_fields` function builds SQL with f-string field names. Add a whitelist of allowed field names:
```python
ALLOWED_LEAD_FIELDS = {
    "name", "budget_min", "budget_max", "bhk_preference", "preferred_area",
    "timeline", "purpose", "qualification_status", "bot_active",
    "last_inbound_at", "last_outbound_at", "follow_up_count",
    "site_visit_scheduled", "handoff_suggested", "processing_lock",
    "notes", "last_notified_status",
}
```
Reject any keys not in this whitelist before building the SQL query.

---

## PHASE 2: BUG FIXES

### 2.1 Fix budget "k" extraction for rental leads
In `services/deterministic_extractor.py`, the `_extract_budget` function's "k" pattern handler:
- Currently: `40k` → `40/100 = 0.4 lakhs` → rounds to 0 → `max(1, 0) = 1` lakh (WRONG)
- Fix: Treat "k" amounts differently based on context. If value is under 100 (like `10k`, `15k`), treat it as thousands (monthly rent budget). Convert intelligently:
  - `10k` → budget_min=10, budget_max=10 (in thousands, for rent context)
  - OR better: just drop the "k" pattern entirely and let the LLM handle it, since "k" values are ambiguous

### 2.2 Fix non-text message handling
In `services/conversation_engine.py`, when a non-text message arrives (image, voice, etc.):
- Currently: the inbound message is NOT saved to the database before sending the "I can only read text" reply
- Fix: Save the inbound message FIRST (with content like `[IMAGE]`, `[VOICE]`, `[DOCUMENT]`, etc.) THEN send the reply
- Also improve the response: instead of "Main sirf text messages padh sakti hoon", say something like:
  "Namaste! Main abhi sirf text messages padh sakti hoon 😊 Aap text mein bata do kya chahiye, main help karungi!"

### 2.3 Add thread-safe genai configuration
In `services/gemini.py`:
- Add an `asyncio.Lock` around the `ensure_genai_configured()` function
- Or simply call `genai.configure()` once during app startup in `main.py` lifespan

### 2.4 Fix `.env.example` and validate at startup
- Update `.env.example` with clear instructions for each variable
- The `validate_required_env()` in `main.py` already exists — keep it
- Add warning (not error) for `BASE_URL` still being `https://yourdomain.com`

---

## PHASE 3: ADMIN DASHBOARD — STREAMLIT APP

This is the MOST IMPORTANT phase for pitch readiness. Build a **separate Streamlit app** as the admin dashboard, replacing the current barebones `public/admin.html`.

### Setup:
- Create a new file `dashboard.py` in the project root (the Streamlit entry point)
- Add `streamlit` and `requests` to `requirements.txt`
- The Streamlit app runs as a separate process alongside the FastAPI server (e.g., `streamlit run dashboard.py`)
- It communicates with the FastAPI backend via HTTP calls to `http://localhost:8000/api/*`
- Use `st.set_page_config(page_title="AI Lead Recovery", page_icon="🏠", layout="wide")`

### 3.1 KPI Stats Row (top of page)
- Use `st.columns(4)` to create 4 metric cards:
  - **Total Leads** — count of all leads
  - **Qualified** — count where `qualification_status` in ('qualified', 'converted')
  - **Site Visits Booked** — count where `site_visit_scheduled = 1`
  - **Active Conversations** — count where `bot_active = 1` and `qualification_status` in ('new', 'in_progress')
- Use `st.metric()` for each card with delta indicators where applicable
- Fetch data from a new `GET /api/stats` endpoint (see Phase 4)

### 3.2 Leads Table (main section)
- Use `st.dataframe()` or `st.data_editor()` with the leads data from `GET /api/leads`
- Columns: Priority (color-coded), Name, WhatsApp Number, Status, BHK, Budget, Area, Last Active, Next Action
- Add filter widgets above the table:
  - `st.selectbox` for status filter (All, New, In Progress, Qualified, Converted, Unqualified)
  - `st.text_input` for name/number search
- Color-code priority badges using custom CSS or `st.markdown` with HTML

### 3.3 Lead Detail Panel
When a lead is selected from the table (via `st.selectbox` or clicking):
- Show lead info in a card layout using `st.columns` and `st.markdown`
- **WhatsApp-style conversation thread** using `st.chat_message()` components:
  - Inbound (lead) messages: use `st.chat_message("user")` — left-aligned
  - Outbound (bot) messages: use `st.chat_message("assistant")` — right-aligned
  - Show timestamps below each message
- Action buttons row using `st.columns`:
  - "Takeover" button → calls `POST` to update lead's `bot_active = 0`
  - "Bot Back" button → calls `POST` to update lead's `bot_active = 1`
  - "Confirm Visit" button → calls the confirm endpoint
- Fetch data from `GET /api/leads/{wa_id}`

### 3.4 Properties Management Tab
- Use `st.tabs()` to create "Leads" and "Properties" tabs
- Properties tab shows all properties in a card grid using `st.columns(3)`
- Each property card shows: title, BHK badge, area, price range, purpose, PDF indicator
- "Add Property" section with `st.form()` containing all property fields
- Edit/Delete buttons per property
- PDF upload using `st.file_uploader(type="pdf")`
- Fetch from `GET /api/properties`, submit via `POST /api/properties`

### 3.5 Styling
- Use `st.markdown()` with `unsafe_allow_html=True` for custom CSS
- Dark theme: configure via `.streamlit/config.toml`:
  ```toml
  [theme]
  primaryColor = "#6366f1"
  backgroundColor = "#0f172a"
  secondaryBackgroundColor = "#1e293b"
  textColor = "#f1f5f9"
  font = "sans serif"
  ```
- Create `.streamlit/config.toml` in the project root with the above theme
- Add custom CSS via `st.markdown` for badges, card styling, chat bubbles
- Auto-refresh data every 15 seconds using `st.rerun()` with `time.sleep()` or `streamlit-autorefresh` package

---

## PHASE 4: BACKEND ENDPOINTS FOR DASHBOARD

### 4.1 Create `GET /api/stats`
Query the database for:
- Total leads count
- Qualified leads count (status in qualified, converted)
- Site visits booked count
- Active conversations count
Return as JSON object.

### 4.2 Create `GET /api/properties`
Return `await queries.list_properties(active_only=True)` as JSON list.

### 4.3 Improve `.gitignore`
The current `.gitignore` has only 69 bytes. Make sure it includes:
```
.env
__pycache__/
*.pyc
.venv/
app.db
app.db-shm
app.db-wal
logs/
uploads/
.streamlit/
```

---

## PHASE 5: FINAL POLISH

### 5.1 Add structured logging
- Create `utils/logger.py` with a configured logger
- Use `logging.getLogger(__name__)` in each module
- Add request ID tracking via FastAPI middleware
- Log: incoming webhooks, LLM calls (prompt length, model used, latency), outbound messages, errors with full context
- Configure both file logging (`logs/app.log`) and console logging

### 5.2 Add health check improvements
Enhance `GET /health` to return:
```json
{
  "status": "ok",
  "db": "connected",
  "uptime_seconds": 3600,
  "env": "development"
}
```

### 5.3 Create a proper `README.md`
- Project description
- Setup instructions (env vars, install, run — both FastAPI server and Streamlit dashboard)
- Architecture overview
- API endpoints list
- Deployment notes

---

## IMPORTANT GUIDELINES

1. **The admin dashboard is a Streamlit app** (`dashboard.py`) — it runs as a separate process from the FastAPI server. Use `streamlit run dashboard.py` to start it. Do NOT use vanilla HTML for the dashboard.
2. **Do NOT change the WhatsApp webhook contract** — the webhook endpoints must stay at `GET /webhook` and `POST /webhook` with the same behavior.
3. **Do NOT change the Gemini prompt format or LLM response schema** — the current prompt and JSON response format are working well.
4. **Maintain backward compatibility** — the `smoke_flow.py` test script should still work after refactoring (update imports if needed).
5. **Use `aiosqlite` only** — do not switch to PostgreSQL or any other DB for MVP.
6. **All new files must have docstrings.**
7. **Test your changes by running the smoke test:** `python scripts/smoke_flow.py` — it should complete without errors and print the expected JSON output.
8. **The Streamlit dashboard must be visually polished** — this is the single most important deliverable. Use the dark theme config, custom CSS for badges and chat bubbles, and `st.metric` / `st.chat_message` components to make it look professional.
````

---

## Part D: File-by-File Change Summary

| File | Action | What Changes |
|------|--------|-------------|
| `config.py` | **NEW** | Centralized Pydantic settings, all env vars |
| `constants.py` | **NEW** | Enums for LeadStatus, Action, MessageDirection, Priority |
| `models.py` | **NEW** | Pydantic data models for Lead, Message, Property, etc. |
| `queries/__init__.py` | **NEW** | Re-exports from sub-modules |
| `queries/leads.py` | **NEW** | Lead CRUD extracted from queries.py |
| `queries/messages.py` | **NEW** | Message CRUD extracted from queries.py |
| `queries/properties.py` | **NEW** | Property CRUD extracted from queries.py |
| `queries/site_visits.py` | **NEW** | Site visit CRUD extracted from queries.py |
| `queries/documents.py` | **NEW** | Pending document CRUD extracted from queries.py |
| `queries.py` | **DELETE** | Replaced by queries/ package |
| `services/action_executor.py` | **NEW** | `_execute_action` extracted from conversation_engine |
| `services/data_merger.py` | **NEW** | `merge_extracted_data` extracted from conversation_engine |
| `services/broker_notifier.py` | **NEW** | `notify_broker_if_needed` extracted from conversation_engine |
| `services/conversation_engine.py` | **MODIFY** | Slim down to orchestration only (~80 lines) |
| `services/deterministic_extractor.py` | **MODIFY** | Fix "k" budget extraction bug |
| `services/gemini.py` | **MODIFY** | Thread-safe genai config, use constants |
| `services/whatsapp.py` | **MODIFY** | Use config module |
| `services/scheduler.py` | **MODIFY** | Use config module |
| `services/delivery_tracker.py` | **MODIFY** | Use config module |
| `services/broker_commands.py` | **MODIFY** | Use config module |
| `routes/admin.py` | **MODIFY** | New endpoints (stats, properties list) |
| `utils/logger.py` | **NEW** | Structured logging setup |
| `utils/lead_priority.py` | **MODIFY** | Use enums |
| `utils/notification_builder.py` | **MODIFY** | Use models |
| `utils/prompt_builder.py` | **MODIFY** | Use config module |
| `dashboard.py` | **NEW** | **Streamlit admin dashboard** — leads table, conversation viewer, properties management, KPI stats |
| `.streamlit/config.toml` | **NEW** | Streamlit dark theme configuration |
| `database.py` | **MODIFY** | Remove seed data, keep only connection + schema |
| `seed_data.py` | **NEW** | Seed properties moved here |
| `main.py` | **MODIFY** | Use config, add genai init, add CORS |
| `.gitignore` | **MODIFY** | Comprehensive ignore rules |
| `README.md` | **NEW** | Project documentation |
| `docs/PRD_v2_...md` | **MOVE** | Move PRD from root to docs/ |
| `scripts/smoke_flow.py` | **MODIFY** | Update imports for new module structure |

**Total: ~16 new files, ~13 modified files, 1 deleted, 1 moved**

> **Note:** `public/admin.html` can be kept as a minimal fallback or removed entirely — the Streamlit `dashboard.py` replaces it as the primary admin UI.
