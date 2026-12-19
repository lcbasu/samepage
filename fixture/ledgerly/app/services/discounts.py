"""Percentage discount codes: create, apply to an open order."""
from datetime import datetime

from app.core import clock, db
from app.core.context import RequestContext
from app.core.errors import Conflict, Invalid
from app.core.log import get_logger
from app.core.money import apply_bps
from app.models import Order
from app.services import orders

log = get_logger(__name__)


def create_code(ctx: RequestContext, code: str, percent: int, expires_at: datetime) -> str:
    """Create a code giving `percent`% off (1-100) until `expires_at` (timezone-aware)."""
    code = code.strip().upper()
    if not code:
        raise Invalid("code is required", code="code_empty")
    if not 1 <= percent <= 100:
        raise Invalid("percent must be between 1 and 100", code="percent_out_of_range")
    if expires_at.tzinfo is None:
        raise Invalid("expiry must be timezone-aware", code="expiry_naive")
    if db.execute("SELECT 1 FROM discount_codes WHERE code = ?", (code,)):
        raise Conflict(f"code {code} already exists", code="code_exists")
    db.execute(
        "INSERT INTO discount_codes (code, percent_bps, expires_at) VALUES (?, ?, ?)",
        (code, percent * 100, expires_at.isoformat()),
    )
    log.info("discount.created", code=code, actor=ctx.actor_id)
    return code


def apply_code(ctx: RequestContext, order_id: str, code: str) -> Order:
    """Reduce an open order's total by the code's percentage. Unknown or expired codes are rejected."""
    order = orders.get_order(ctx, order_id)
    if order.status != "open":
        raise Invalid("only open orders can be discounted", code="order_not_open")
    rows = db.execute(
        "SELECT percent_bps, expires_at FROM discount_codes WHERE code = ?", (code.strip().upper(),)
    )
    if not rows:
        raise Invalid("unknown discount code", code="code_unknown")
    if datetime.fromisoformat(rows[0]["expires_at"]) <= clock.now():
        raise Invalid("discount code expired", code="code_expired")
    new_amount = order.amount_cents - apply_bps(order.amount_cents, rows[0]["percent_bps"])
    if new_amount <= 0:
        raise Invalid("discount would make the order free", code="amount_not_positive")
    db.execute("UPDATE orders SET amount_cents = ? WHERE id = ?", (new_amount, order.id))
    log.info("discount.applied", order_id=order.id, code=code, actor=ctx.actor_id)
    return orders.get_order(ctx, order_id)
