import unittest
from datetime import datetime, timedelta, timezone

from app.core import clock, db
from app.core.context import RequestContext
from app.core.errors import Conflict, Invalid
from app.services import discounts, orders

CTX = RequestContext(actor_id="usr_test", request_id="req_test")
NOW = datetime(2027, 1, 5, tzinfo=timezone.utc)


class DiscountsTest(unittest.TestCase):
    def setUp(self) -> None:
        db.reset()
        clock.freeze(NOW)

    def tearDown(self) -> None:
        clock.freeze(None)

    def test_apply_reduces_total(self) -> None:
        discounts.create_code(CTX, "SAVE15", 15, NOW + timedelta(days=1))
        order = orders.create_order(CTX, "cus_1", 2000)
        self.assertEqual(discounts.apply_code(CTX, order.id, "save15").amount_cents, 1700)

    def test_expired_rejected(self) -> None:
        discounts.create_code(CTX, "OLD", 10, NOW - timedelta(seconds=1))
        order = orders.create_order(CTX, "cus_1", 2000)
        with self.assertRaises(Invalid) as cm:
            discounts.apply_code(CTX, order.id, "OLD")
        self.assertEqual(cm.exception.code, "code_expired")
        self.assertEqual(orders.get_order(CTX, order.id).amount_cents, 2000)

    def test_unknown_rejected(self) -> None:
        order = orders.create_order(CTX, "cus_1", 2000)
        with self.assertRaises(Invalid) as cm:
            discounts.apply_code(CTX, order.id, "NOPE")
        self.assertEqual(cm.exception.code, "code_unknown")

    def test_only_open_orders(self) -> None:
        discounts.create_code(CTX, "SAVE15", 15, NOW + timedelta(days=1))
        order = orders.create_order(CTX, "cus_1", 2000)
        db.execute("UPDATE orders SET status = 'paid' WHERE id = ?", (order.id,))
        with self.assertRaises(Invalid):
            discounts.apply_code(CTX, order.id, "SAVE15")

    def test_create_validation(self) -> None:
        discounts.create_code(CTX, "A", 5, NOW + timedelta(days=1))
        with self.assertRaises(Conflict):
            discounts.create_code(CTX, "a", 5, NOW + timedelta(days=1))
        with self.assertRaises(Invalid):
            discounts.create_code(CTX, "B", 0, NOW + timedelta(days=1))
        with self.assertRaises(Invalid):
            discounts.create_code(CTX, "C", 5, datetime(2027, 2, 1))


if __name__ == "__main__":
    unittest.main()
