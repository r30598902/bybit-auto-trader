import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.bybit_client import BybitClient
from app.config import settings
from app.risk import calc_daily_loss_limit, calc_position_qty, round_to_step
from app.storage import add_log, add_trade, fetch_recent_logs, fetch_recent_trades, get_stats, init_db, update_trade_status
from app.strategy import pick_best_signal
from app.telegram_bot import TelegramNotifier


templates = Jinja2Templates(directory="/app/app/templates")


class TraderState:
    def __init__(self) -> None:
        self.running: bool = False
        self.last_signal: str = "Нет сигнала"
        self.last_error: str = ""
        self.current_position: dict[str, Any] | None = None
        self.last_cycle_at: str | None = None
        self.start_equity: float | None = None
        self.realized_pnl_today: float = 0.0
        self.cooldown_until: datetime | None = None
        self.loop_task: asyncio.Task | None = None
        self.day_started: str = ""
        self.trades_today: int = 0


state = TraderState()
client = BybitClient()
telegram = TelegramNotifier()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def get_equity_usdt() -> float:
    data = await client.get_wallet_balance()
    items = data.get("result", {}).get("list", [])
    if not items:
        return 0.0
    for coin in items[0].get("coin", []):
        if coin.get("coin") == "USDT":
            return float(coin.get("equity", 0) or 0)
    return 0.0


async def get_market_snapshot() -> dict[str, Any]:
    ticker = await client.get_ticker(settings.BYBIT_CATEGORY, settings.BYBIT_SYMBOL)
    price = float(ticker["result"]["list"][0]["lastPrice"])
    return {"price": price}


async def get_open_position() -> dict[str, Any] | None:
    data = await client.get_positions(settings.BYBIT_CATEGORY, settings.BYBIT_SYMBOL)
    positions = data.get("result", {}).get("list", [])
    for pos in positions:
        size = float(pos.get("size", 0) or 0)
        if size > 0:
            return pos
    return None


async def get_symbol_rules() -> dict[str, float]:
    data = await client.get_instruments_info(settings.BYBIT_CATEGORY, settings.BYBIT_SYMBOL)
    item = data["result"]["list"][0]
    qty_step = float(item["lotSizeFilter"]["qtyStep"])
    min_qty = float(item["lotSizeFilter"]["minOrderQty"])
    max_qty = float(item["lotSizeFilter"]["maxOrderQty"])
    tick_size = float(item["priceFilter"]["tickSize"])
    return {
        "qty_step": qty_step,
        "min_qty": min_qty,
        "max_qty": max_qty,
        "tick_size": tick_size,
    }


def reset_day_if_needed() -> None:
    today = utc_now().date().isoformat()
    if state.day_started != today:
        state.day_started = today
        state.trades_today = 0
        state.realized_pnl_today = 0.0


async def run_cycle() -> None:
    reset_day_if_needed()
    market = await get_market_snapshot()
    price = market["price"]

    if state.start_equity is None:
        state.start_equity = await get_equity_usdt()

    if state.start_equity is None or state.start_equity <= 0:
        raise RuntimeError("Не удалось получить equity USDT")

    daily_limit = calc_daily_loss_limit(state.start_equity, settings.MAX_DAILY_LOSS_PERCENT)
    if state.realized_pnl_today <= -daily_limit:
        state.last_signal = "Достигнут дневной лимит убытка"
        return

    if state.trades_today >= settings.MAX_TRADES_PER_DAY:
        state.last_signal = "Достигнут дневной лимит сделок"
        return

    if state.cooldown_until and utc_now() < state.cooldown_until:
        state.last_signal = f"Cooldown до {state.cooldown_until.isoformat()}"
        return

    state.current_position = await get_open_position()
    if state.current_position:
        state.last_signal = "Позиция уже открыта, новых входов нет"
        return

    kline = await client.get_kline(settings.BYBIT_CATEGORY, settings.BYBIT_SYMBOL, settings.TIMEFRAME, 250)
    candles = list(reversed(kline["result"]["list"]))
    closes = [float(x[4]) for x in candles]
    highs = [float(x[2]) for x in candles]
    lows = [float(x[3]) for x in candles]

    signal = pick_best_signal(
        closes=closes,
        highs=highs,
        lows=lows,
        fast_period=settings.FAST_EMA,
        slow_period=settings.SLOW_EMA,
        rsi_period=settings.RSI_PERIOD,
        breakout_lookback=settings.BREAKOUT_LOOKBACK,
        stop_atr_mult=settings.STOP_ATR_MULT,
        rr=settings.TAKE_PROFIT_RR,
        allow_long=settings.ALLOW_LONG,
        allow_short=settings.ALLOW_SHORT,
    )
    state.last_signal = f"{signal.strategy}: {signal.reason}"

    if signal.side == "none" or signal.entry is None or signal.stop_loss is None or signal.take_profit is None:
        return

    rules = await get_symbol_rules()
    equity = await get_equity_usdt()
    effective_risk = settings.RISK_PERCENT
    if settings.MODE.lower() == "aggressive":
        effective_risk = min(settings.RISK_PERCENT * 1.35, settings.RISK_PERCENT + 0.5)

    qty = calc_position_qty(
        equity=equity,
        risk_percent=effective_risk,
        entry=signal.entry,
        stop_loss=signal.stop_loss,
        qty_step=rules["qty_step"],
        min_qty=rules["min_qty"],
        max_qty=rules["max_qty"],
    )
    if qty <= 0:
        await add_log("WARN", "Слишком маленький qty после расчёта риска. Сделка пропущена.")
        state.last_signal = "Qty слишком маленький, сигнал пропущен"
        return

    stop_loss = round_to_step(signal.stop_loss, rules["tick_size"])
    take_profit = round_to_step(signal.take_profit, rules["tick_size"])
    side = "Buy" if signal.side == "long" else "Sell"

    await client.set_leverage(
        category=settings.BYBIT_CATEGORY,
        symbol=settings.BYBIT_SYMBOL,
        buy_leverage=settings.MAX_LEVERAGE,
        sell_leverage=settings.MAX_LEVERAGE,
    )

    result = await client.place_order(
        category=settings.BYBIT_CATEGORY,
        symbol=settings.BYBIT_SYMBOL,
        side=side,
        qty=qty,
        stop_loss=stop_loss,
        take_profit=take_profit,
    )

    order_id = result.get("result", {}).get("orderId", "")
    await add_trade(
        symbol=settings.BYBIT_SYMBOL,
        strategy=signal.strategy,
        side=signal.side,
        qty=qty,
        entry_price=price,
        stop_loss=stop_loss,
        take_profit=take_profit,
        order_id=order_id,
        status="OPENED",
        note=signal.reason,
    )
    state.trades_today += 1
    await add_log("INFO", f"Открыта сделка {signal.side} strategy={signal.strategy} qty={qty} price={price} sl={stop_loss} tp={take_profit}")
    await telegram.send(
        f"📈 Новый ордер\n"
        f"Символ: {settings.BYBIT_SYMBOL}\n"
        f"Стратегия: {signal.strategy}\n"
        f"Сторона: {signal.side}\n"
        f"Qty: {qty}\n"
        f"Entry: {price}\n"
        f"SL: {stop_loss}\n"
        f"TP: {take_profit}\n"
        f"Причина: {signal.reason}"
    )
    state.current_position = await get_open_position()


async def sync_order_statuses() -> None:
    try:
        data = await client.get_order_history(settings.BYBIT_CATEGORY, settings.BYBIT_SYMBOL, 20)
        items = data.get("result", {}).get("list", [])
        for item in items:
            order_id = item.get("orderId")
            status = item.get("orderStatus", "")
            if order_id and status in {"Filled", "Cancelled", "Rejected", "Deactivated"}:
                await update_trade_status(order_id, status)
    except Exception as exc:
        await add_log("WARN", f"Не удалось синхронизировать ордера: {exc}")


async def handle_telegram_commands() -> None:
    updates = await telegram.get_updates()
    for upd in updates:
        msg = upd.get("message", {})
        text = (msg.get("text") or "").strip().lower()
        if not text:
            continue
        if text == "/status":
            equity = 0.0
            try:
                equity = await get_equity_usdt()
            except Exception:
                pass
            await telegram.send(
                f"🤖 Статус: {'RUNNING' if state.running else 'STOPPED'}\n"
                f"Пара: {settings.BYBIT_SYMBOL}\n"
                f"Equity: {equity:.4f} USDT\n"
                f"Сигнал: {state.last_signal}"
            )
        elif text == "/startbot":
            if not state.running:
                state.running = True
                state.loop_task = asyncio.create_task(bot_loop())
                await telegram.send("▶️ Бот запущен из Telegram")
        elif text == "/stopbot":
            state.running = False
            await telegram.send("⏹ Бот остановлен из Telegram")
        elif text == "/help":
            await telegram.send("/status /startbot /stopbot /help")


async def bot_loop() -> None:
    await add_log("INFO", "Торговый бот запущен")
    await telegram.send(f"🤖 {settings.APP_TITLE} запущен. Режим={'TESTNET' if settings.USE_TESTNET else 'REAL'} Пара={settings.BYBIT_SYMBOL}")
    while state.running:
        try:
            state.last_cycle_at = utc_now().isoformat()
            await run_cycle()
            await sync_order_statuses()
            await handle_telegram_commands()
            state.current_position = await get_open_position()
        except Exception as exc:
            state.last_error = str(exc)
            await add_log("ERROR", str(exc))
            await telegram.send(f"❌ Ошибка бота: {exc}")
        await asyncio.sleep(settings.POLL_SECONDS)
    await add_log("INFO", "Торговый бот остановлен")
    await telegram.send("⏹ Бот остановлен")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    reset_day_if_needed()
    try:
        await client.get_server_time()
        await add_log("INFO", "Подключение к Bybit API успешно")
    except Exception as exc:
        await add_log("ERROR", f"Ошибка подключения к Bybit API: {exc}")
    yield
    state.running = False
    if state.loop_task:
        state.loop_task.cancel()


app = FastAPI(title=settings.APP_TITLE, lifespan=lifespan)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    equity = 0.0
    price = 0.0
    try:
        equity = await get_equity_usdt()
        snapshot = await get_market_snapshot()
        price = snapshot["price"]
    except Exception as exc:
        state.last_error = str(exc)

    trades = await fetch_recent_trades(30)
    logs = await fetch_recent_logs(40)
    stats = await get_stats()
    state.current_position = await get_open_position()

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "title": settings.APP_TITLE,
            "state": state,
            "equity": equity,
            "price": price,
            "symbol": settings.BYBIT_SYMBOL,
            "use_testnet": settings.USE_TESTNET,
            "risk_percent": settings.RISK_PERCENT,
            "max_leverage": settings.MAX_LEVERAGE,
            "timeframe": settings.TIMEFRAME,
            "trades": trades,
            "logs": logs,
            "stats": stats,
            "mode": settings.MODE,
            "telegram_enabled": settings.TELEGRAM_ENABLED,
            "max_trades_per_day": settings.MAX_TRADES_PER_DAY,
        },
    )


@app.post("/start")
async def start_bot():
    if state.running:
        return RedirectResponse("/", status_code=303)
    state.running = True
    state.last_error = ""
    state.start_equity = await get_equity_usdt()
    state.realized_pnl_today = 0.0
    state.loop_task = asyncio.create_task(bot_loop())
    return RedirectResponse("/", status_code=303)


@app.post("/stop")
async def stop_bot():
    state.running = False
    return RedirectResponse("/", status_code=303)


@app.get("/api/status")
async def api_status():
    equity = 0.0
    price = 0.0
    try:
        equity = await get_equity_usdt()
        snapshot = await get_market_snapshot()
        price = snapshot["price"]
    except Exception as exc:
        state.last_error = str(exc)

    return JSONResponse(
        {
            "running": state.running,
            "symbol": settings.BYBIT_SYMBOL,
            "testnet": settings.USE_TESTNET,
            "equity": equity,
            "price": price,
            "mode": settings.MODE,
            "last_signal": state.last_signal,
            "last_error": state.last_error,
            "last_cycle_at": state.last_cycle_at,
            "current_position": state.current_position,
            "telegram_enabled": settings.TELEGRAM_ENABLED,
            "trades_today": state.trades_today,
        }
    )
