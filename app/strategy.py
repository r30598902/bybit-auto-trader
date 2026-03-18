from dataclasses import dataclass
from typing import Literal


SignalType = Literal["long", "short", "none"]


@dataclass
class Signal:
    side: SignalType
    strategy: str
    reason: str
    entry: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    atr: float | None = None
    score: float = 0.0


def ema(values: list[float], period: int) -> list[float]:
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    result = [sum(values[:period]) / period]
    for price in values[period:]:
        result.append(price * k + result[-1] * (1 - k))
    prefix = [result[0]] * (period - 1)
    return prefix + result


def rsi(closes: list[float], period: int = 14) -> list[float]:
    if len(closes) < period + 1:
        return []
    gains, losses = [], []
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0))
        losses.append(max(-delta, 0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    out = [50.0] * period
    if avg_loss == 0:
        out.append(100.0)
    else:
        rs = avg_gain / avg_loss
        out.append(100 - (100 / (1 + rs)))
    for i in range(period, len(gains)):
        avg_gain = ((avg_gain * (period - 1)) + gains[i]) / period
        avg_loss = ((avg_loss * (period - 1)) + losses[i]) / period
        if avg_loss == 0:
            out.append(100.0)
        else:
            rs = avg_gain / avg_loss
            out.append(100 - (100 / (1 + rs)))
    while len(out) < len(closes):
        out.insert(0, 50.0)
    return out[-len(closes):]


def atr(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> list[float]:
    if len(closes) < period + 1:
        return []
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    first = sum(trs[:period]) / period
    values = [first]
    for tr in trs[period:]:
        values.append(((values[-1] * (period - 1)) + tr) / period)
    prefix = [values[0]] * (len(closes) - len(values))
    return prefix + values


def trend_signal(
    closes: list[float],
    highs: list[float],
    lows: list[float],
    fast_period: int,
    slow_period: int,
    rsi_period: int,
    stop_atr_mult: float,
    rr: float,
    allow_long: bool,
    allow_short: bool,
) -> Signal:
    fast = ema(closes, fast_period)
    slow = ema(closes, slow_period)
    rsi_values = rsi(closes, rsi_period)
    atr_values = atr(highs, lows, closes, 14)

    if not fast or not slow or not rsi_values or not atr_values:
        return Signal(side="none", strategy="trend", reason="Недостаточно данных")

    last_close = closes[-1]
    last_fast = fast[-1]
    prev_fast = fast[-2]
    last_slow = slow[-1]
    prev_slow = slow[-2]
    last_rsi = rsi_values[-1]
    last_atr = atr_values[-1]

    cross_up = prev_fast <= prev_slow and last_fast > last_slow
    cross_down = prev_fast >= prev_slow and last_fast < last_slow

    if allow_long and cross_up and 52 <= last_rsi <= 72:
        sl = last_close - (last_atr * stop_atr_mult)
        tp = last_close + ((last_close - sl) * rr)
        return Signal("long", "trend", f"EMA cross up + RSI={last_rsi:.2f}", last_close, sl, tp, last_atr, 0.72)

    if allow_short and cross_down and 28 <= last_rsi <= 48:
        sl = last_close + (last_atr * stop_atr_mult)
        tp = last_close - ((sl - last_close) * rr)
        return Signal("short", "trend", f"EMA cross down + RSI={last_rsi:.2f}", last_close, sl, tp, last_atr, 0.72)

    return Signal("none", "trend", f"Trend: нет сигнала RSI={last_rsi:.2f}")


def breakout_signal(
    closes: list[float],
    highs: list[float],
    lows: list[float],
    lookback: int,
    stop_atr_mult: float,
    rr: float,
    allow_long: bool,
    allow_short: bool,
) -> Signal:
    if len(closes) < max(lookback + 5, 40):
        return Signal("none", "breakout", "Недостаточно данных")
    atr_values = atr(highs, lows, closes, 14)
    if not atr_values:
        return Signal("none", "breakout", "ATR не готов")
    last_close = closes[-1]
    prev_close = closes[-2]
    high_break = max(highs[-lookback-1:-1])
    low_break = min(lows[-lookback-1:-1])
    last_atr = atr_values[-1]

    if allow_long and last_close > high_break and prev_close <= high_break:
        sl = last_close - (last_atr * stop_atr_mult)
        tp = last_close + ((last_close - sl) * max(rr, 1.6))
        return Signal("long", "breakout", f"Пробой high {high_break:.4f}", last_close, sl, tp, last_atr, 0.81)

    if allow_short and last_close < low_break and prev_close >= low_break:
        sl = last_close + (last_atr * stop_atr_mult)
        tp = last_close - ((sl - last_close) * max(rr, 1.6))
        return Signal("short", "breakout", f"Пробой low {low_break:.4f}", last_close, sl, tp, last_atr, 0.81)

    return Signal("none", "breakout", "Breakout: нет сигнала")


def pick_best_signal(
    closes: list[float],
    highs: list[float],
    lows: list[float],
    fast_period: int,
    slow_period: int,
    rsi_period: int,
    breakout_lookback: int,
    stop_atr_mult: float,
    rr: float,
    allow_long: bool,
    allow_short: bool,
) -> Signal:
    if len(closes) < 60:
        return Signal("none", "system", "Недостаточно свечей")
    candidates = [
        trend_signal(closes, highs, lows, fast_period, slow_period, rsi_period, stop_atr_mult, rr, allow_long, allow_short),
        breakout_signal(closes, highs, lows, breakout_lookback, stop_atr_mult, rr, allow_long, allow_short),
    ]
    active = [c for c in candidates if c.side != "none"]
    if not active:
        return Signal("none", "system", "Нет сигнала")
    active.sort(key=lambda x: x.score, reverse=True)
    return active[0]
