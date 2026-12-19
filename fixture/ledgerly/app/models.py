from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Order:
    id: str
    customer_id: str
    amount_cents: int
    currency: str
    status: str
    created_at: datetime
