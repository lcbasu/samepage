"""Append-only ledger. Balances are derived from entries, never stored."""
from app.core import clock, db
from app.core.context import RequestContext
from app.core.ids import new_id


def post(ctx: RequestContext, account_id: str, amount_cents: int, kind: str, ref: str) -> str:
    entry_id = new_id("led")
    db.execute(
        "INSERT INTO ledger (id, account_id, amount_cents, kind, ref, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (entry_id, account_id, amount_cents, kind, ref, clock.now().isoformat()),
    )
    return entry_id


def balance(ctx: RequestContext, account_id: str) -> int:
    rows = db.execute("SELECT COALESCE(SUM(amount_cents), 0) AS b FROM ledger WHERE account_id = ?", (account_id,))
    return int(rows[0]["b"])
