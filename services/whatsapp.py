import os
from typing import Any

import httpx

GRAPH_API_BASE = "https://graph.facebook.com/v20.0"


class WhatsAppService:
    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    async def startup(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=20.0)

    async def shutdown(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            await self.startup()
        return self._client

    def _token(self) -> str:
        return os.getenv("WHATSAPP_TOKEN", "")

    def _phone_number_id(self) -> str:
        return os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")

    def _base_url(self) -> str:
        return os.getenv("BASE_URL", "")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token()}",
            "Content-Type": "application/json",
        }

    async def send_text(self, wa_id: str, message_text: str) -> str | None:
        url = f"{GRAPH_API_BASE}/{self._phone_number_id()}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": wa_id,
            "type": "text",
            "text": {"body": message_text},
        }
        client = await self._get_client()
        response = await client.post(url, headers=self._headers(), json=payload)
        if response.status_code // 100 != 2:
            raise RuntimeError(
                f"WhatsApp text send failed: status={response.status_code}, body={response.text}"
            )
        data = response.json()
        messages = data.get("messages") or []
        if messages:
            return messages[0].get("id")
        return None

    async def send_document(self, wa_id: str, pdf_filename: str, caption: str) -> str | None:
        url = f"{GRAPH_API_BASE}/{self._phone_number_id()}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": wa_id,
            "type": "document",
            "document": {
                "link": f"{self._base_url()}/uploads/{pdf_filename}",
                "filename": "Property Details.pdf",
                "caption": caption,
            },
        }
        client = await self._get_client()
        response = await client.post(url, headers=self._headers(), json=payload)
        if response.status_code // 100 != 2:
            raise RuntimeError(
                f"WhatsApp document send failed: status={response.status_code}, body={response.text}"
            )
        data = response.json()
        messages = data.get("messages") or []
        if messages:
            return messages[0].get("id")
        return None

    async def mark_as_read(self, wa_message_id: str) -> None:
        url = f"{GRAPH_API_BASE}/{self._phone_number_id()}/messages"
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": wa_message_id,
        }
        client = await self._get_client()
        response = await client.post(url, headers=self._headers(), json=payload)
        if response.status_code // 100 != 2:
            raise RuntimeError(
                f"WhatsApp mark read failed: status={response.status_code}, body={response.text}"
            )


whatsapp_service = WhatsAppService()
