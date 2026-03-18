\
import hashlib
import hmac
import json
import time
from typing import Any

import httpx

from app.config import settings


class BybitClient:
    def __init__(self) -> None:
        self.api_key = settings.BYBIT_API_KEY
        self.api_secret = settings.BYBIT_API_SECRET
        self.base_url = "https://api-testnet.bybit.com" if settings.USE_TESTNET else "https://api.bybit.com"

    def _headers(self, payload: str) -> dict[str, str]:
        timestamp = str(int(time.time() * 1000))
        recv_window = "5000"
        origin = f"{timestamp}{self.api_key}{recv_window}{payload}"
        signature = hmac.new(
            self.api_secret.encode(),
            origin.encode(),
            hashlib.sha256,
        ).hexdigest()
        return {
            "X-BAPI-API-KEY": self.api_key,
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": recv_window,
            "X-BAPI-SIGN": signature,
            "Content-Type": "application/json",
        }

    async def _get(self, path: str, params: dict[str, Any] | None = None, signed: bool = False) -> dict[str, Any]:
        params = params or {}
        query = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        headers = self._headers(query) if signed else {}
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(f"{self.base_url}{path}", params=params, headers=headers)
            resp.raise_for_status()
            return resp.json()

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        payload = json.dumps(body, separators=(",", ":"))
        headers = self._headers(payload)
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(f"{self.base_url}{path}", content=payload, headers=headers)
            resp.raise_for_status()
            return resp.json()

    async def get_server_time(self) -> dict[str, Any]:
        return await self._get("/v5/market/time")

    async def get_instruments_info(self, category: str, symbol: str) -> dict[str, Any]:
        return await self._get("/v5/market/instruments-info", {"category": category, "symbol": symbol})

    async def get_ticker(self, category: str, symbol: str) -> dict[str, Any]:
        return await self._get("/v5/market/tickers", {"category": category, "symbol": symbol})

    async def get_kline(self, category: str, symbol: str, interval: int, limit: int = 200) -> dict[str, Any]:
        return await self._get("/v5/market/kline", {"category": category, "symbol": symbol, "interval": str(interval), "limit": str(limit)})

    async def get_wallet_balance(self) -> dict[str, Any]:
        return await self._get("/v5/account/wallet-balance", {"accountType": "UNIFIED"}, signed=True)

    async def get_positions(self, category: str, symbol: str) -> dict[str, Any]:
        return await self._get("/v5/position/list", {"category": category, "symbol": symbol}, signed=True)

    async def set_leverage(self, category: str, symbol: str, buy_leverage: int, sell_leverage: int) -> dict[str, Any]:
        return await self._post("/v5/position/set-leverage", {
            "category": category,
            "symbol": symbol,
            "buyLeverage": str(buy_leverage),
            "sellLeverage": str(sell_leverage),
        })

    async def place_order(
        self,
        category: str,
        symbol: str,
        side: str,
        qty: float,
        stop_loss: float,
        take_profit: float,
    ) -> dict[str, Any]:
        body = {
            "category": category,
            "symbol": symbol,
            "side": side,
            "orderType": "Market",
            "qty": str(qty),
            "timeInForce": "IOC",
            "positionIdx": 0,
            "takeProfit": str(take_profit),
            "stopLoss": str(stop_loss),
            "tpslMode": "Full",
        }
        return await self._post("/v5/order/create", body)

    async def get_order_history(self, category: str, symbol: str, limit: int = 20) -> dict[str, Any]:
        return await self._get("/v5/order/realtime", {"category": category, "symbol": symbol, "limit": str(limit)}, signed=True)
