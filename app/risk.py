import math


def floor_to_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    return math.floor(value / step) * step


def round_to_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    return round(round(value / step) * step, 10)


def calc_position_qty(
    equity: float,
    risk_percent: float,
    entry: float,
    stop_loss: float,
    qty_step: float,
    min_qty: float,
    max_qty: float,
) -> float:
    risk_amount = equity * (risk_percent / 100.0)
    stop_distance = abs(entry - stop_loss)
    if stop_distance <= 0:
        return 0.0
    raw_qty = risk_amount / stop_distance
    qty = floor_to_step(raw_qty, qty_step)
    if qty < min_qty:
        return 0.0
    return min(qty, max_qty)


def calc_daily_loss_limit(start_equity: float, max_daily_loss_percent: float) -> float:
    return start_equity * (max_daily_loss_percent / 100.0)
