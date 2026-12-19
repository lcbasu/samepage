"""Orders: create, read, pay."""
from datetime import datetime

from app.core import clock, db, ledger
from app.core.context import RequestContext
from app.core.errors import Invalid, NotFound
from app.core.ids import new_id
from app.core.log import get_logger
from app.models import Order

log = get_logger(__name__)


def _row_to_order(row) -> Order:
    return Order(
        id=row["id"], customer_id=row["customer_id"], amount_cents=row["amount_cents"],
        currency=row["currency"], status=row["status"], created_at=datetime.fromisoformat(row["created_at"]),
    )


def create_order(ctx: RequestContext, customer_id: str, amount_cents: int, currency: str = "USD") -> Order:
    if amount_cents <= 0:
        raise Invalid("amount must be positive", code="amount_not_positive")
    order = Order(new_id("ord"), customer_id, amount_cents, currency, "open", clock.now())
    db.execute(
        "INSERT INTO orders (id, customer_id, amount_cents, currency, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (order.id, order.customer_id, order.amount_cents, order.currency, order.status, order.created_at.isoformat()),
    )
    log.info("order.created", order_id=order.id, actor=ctx.actor_id)
    return order


def get_order(ctx: RequestContext, order_id: str) -> Order:
    rows = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not rows:
        raise NotFound(f"order {order_id} not found")
    return _row_to_order(rows[0])


def pay_order(ctx: RequestContext, order_id: str) -> Order:
    order = get_order(ctx, order_id)
    if order.status != "open":
        raise Invalid("only open orders can be paid", code="order_not_open")
    ledger.post(ctx, order.customer_id, -order.amount_cents, "payment", order.id)
    db.execute("UPDATE orders SET status = ? WHERE id = ?", ("paid", order.id))
    log.info("order.paid", order_id=order.id, actor=ctx.actor_id)
    return get_order(ctx, order_id)
