"""Prefixed, sortable-enough ids: ord_3f9a..., led_..., cus_..."""
import uuid


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"
