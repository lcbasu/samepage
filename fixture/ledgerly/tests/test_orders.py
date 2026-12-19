import unittest
from datetime import datetime, timezone

from app.core import clock, db, ledger
from app.core.context import RequestContext
from app.core.errors import Invalid
from app.services import orders

CTX = RequestContext(actor_id="usr_test", request_id="req_test")


class OrdersTest(unittest.TestCase):
    def setUp(self) -> None:
        db.reset()
        clock.freeze(datetime(2027, 1, 5, tzinfo=timezone.utc))

    def tearDown(self) -> None:
        clock.freeze(None)

    def test_create_and_pay(self) -> None:
        ledger.post(CTX, "cus_1", 5000, "topup", "seed")
        order = orders.create_order(CTX, "cus_1", 1999)
        self.assertTrue(order.id.startswith("ord_"))
        paid = orders.pay_order(CTX, order.id)
        self.assertEqual(paid.status, "paid")
        self.assertEqual(ledger.balance(CTX, "cus_1"), 3001)

    def test_rejects_non_positive(self) -> None:
        with self.assertRaises(Invalid):
            orders.create_order(CTX, "cus_1", 0)


if __name__ == "__main__":
    unittest.main()
