"""SQLite access. Always pass values as params; never build SQL strings."""
import sqlite3

from app.core.settings import settings

_conn = sqlite3.connect(settings.db_path, check_same_thread=False)
_conn.row_factory = sqlite3.Row

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL,
  currency TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
  id TEXT PRIMARY KEY, account_id TEXT NOT NULL, amount_cents INTEGER NOT NULL,
  kind TEXT NOT NULL, ref TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS discount_codes (
  code TEXT PRIMARY KEY, percent_bps INTEGER NOT NULL, expires_at TEXT NOT NULL
);
"""
_conn.executescript(SCHEMA)


def execute(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    cur = _conn.execute(sql, params)
    _conn.commit()
    return cur.fetchall()


def reset() -> None:
    _conn.executescript("DELETE FROM orders; DELETE FROM ledger; DELETE FROM discount_codes;")
