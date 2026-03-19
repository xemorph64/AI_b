import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

load_dotenv()

import queries
from database import close_db, init_db
from routes.admin import router as admin_router
from routes.webhook import router as webhook_router
from services.scheduler import start_scheduler, stop_scheduler
from services.whatsapp import whatsapp_service


REQUIRED_ENV_VARS = [
    "WHATSAPP_TOKEN",
    "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_VERIFY_TOKEN",
    "BROKER_WHATSAPP_NUMBER",
    "BROKER_NAME",
    "BROKER_BUSINESS_NAME",
    "GEMINI_API_KEY",
    "BASE_URL",
]


def validate_required_env() -> None:
    missing = [key for key in REQUIRED_ENV_VARS if not os.getenv(key)]
    if missing:
        missing_csv = ", ".join(missing)
        raise RuntimeError(f"Missing required environment variables: {missing_csv}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_required_env()
    await init_db()
    await whatsapp_service.startup()
    await queries.clear_all_processing_locks()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()
        await whatsapp_service.shutdown()
        await close_db()


app = FastAPI(title="AI Lead Recovery Agent", version="2.0", lifespan=lifespan)
app.include_router(webhook_router)
app.include_router(admin_router)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "env": os.getenv("NODE_ENV", "development")}
