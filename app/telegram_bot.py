import asyncio
from typing import Any

import httpx

from app.config import settings
from app.storage import add_log


class TelegramNotifier:
    def __init__(self) -> None:
        self.enabled = settings.TELEGRAM_ENABLED and bool(settings.TELEGRAM_BOT_TOKEN) and bool(settings.TELEGRAM_CHAT_ID)
        self.base = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}" if settings.TELEGRAM_BOT_TOKEN else ""
        self.last_update_id: int = 0

    async def send(self, text: str) -> None:
        if not self.enabled:
            return
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                await client.post(
                    f"{self.base}/sendMessage",
                    json={"chat_id": settings.TELEGRAM_CHAT_ID, "text": text},
                )
        except Exception as exc:
            await add_log("WARN", f"Telegram send error: {exc}")

    async def get_updates(self) -> list[dict[str, Any]]:
        if not self.enabled or not settings.TELEGRAM_ALLOW_COMMANDS:
            return []
        try:
            params = {"timeout": 1, "offset": self.last_update_id + 1}
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.get(f"{self.base}/getUpdates", params=params)
                data = resp.json()
            if not data.get("ok"):
                return []
            result = data.get("result", [])
            if result:
                self.last_update_id = result[-1]["update_id"]
            return result
        except Exception as exc:
            await add_log("WARN", f"Telegram updates error: {exc}")
            return []
