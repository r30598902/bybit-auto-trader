import aiosqlite
from pathlib import Path
from typing import Any


DB_PATH = Path("/app/data/trader.db")


CREATE_TRADES_SQL = '''
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    strategy TEXT DEFAULT '',
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    entry_price REAL NOT NULL,
    stop_loss REAL NOT NULL,
    take_profit REAL NOT NULL,
    order_id TEXT,
    status TEXT NOT NULL,
    pnl REAL DEFAULT 0,
    note TEXT DEFAULT ''
);
'''

CREATE_LOGS_SQL = '''
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL
);
'''


async def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(CREATE_TRADES_SQL)
        await db.execute(CREATE_LOGS_SQL)

        cur = await db.execute("PRAGMA table_info(trades)")
        cols = [row[1] for row in await cur.fetchall()]
        if "strategy" not in cols:
            await db.execute("ALTER TABLE trades ADD COLUMN strategy TEXT DEFAULT ''")
        await db.commit()


async def add_log(level: str, message: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO logs(ts, level, message) VALUES(datetime('now'), ?, ?)",
            (level, message),
        )
        await db.commit()


async def add_trade(symbol: str, strategy: str, side: str, qty: float, entry_price: float, stop_loss: float, take_profit: float, order_id: str, status: str, note: str = "") -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            '''
            INSERT INTO trades(ts, symbol, strategy, side, qty, entry_price, stop_loss, take_profit, order_id, status, note)
            VALUES(datetime('now'), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (symbol, strategy, side, qty, entry_price, stop_loss, take_profit, order_id, status, note),
        )
        await db.commit()


async def update_trade_status(order_id: str, status: str, pnl: float = 0.0, note: str = "") -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE trades SET status = ?, pnl = ?, note = CASE WHEN ? = '' THEN note ELSE ? END WHERE order_id = ?",
            (status, pnl, note, note, order_id),
        )
        await db.commit()


async def fetch_recent_trades(limit: int = 20) -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM trades ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def fetch_recent_logs(limit: int = 50) -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM logs ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def get_stats() -> dict[str, Any]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            '''
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN status = 'Filled' THEN 1 ELSE 0 END) as filled,
                SUM(COALESCE(pnl,0)) as pnl_sum
            FROM trades
            '''
        )
        row = await cur.fetchone()
        return dict(row) if row else {"total": 0, "filled": 0, "pnl_sum": 0}
