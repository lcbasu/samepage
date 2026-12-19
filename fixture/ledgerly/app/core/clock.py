"""The one source of time. Everything else asks this module."""
from datetime import datetime, timezone

_frozen: datetime | None = None


def now() -> datetime:
    """Current time, always timezone-aware UTC."""
    return _frozen if _frozen is not None else datetime.now(timezone.utc)


def freeze(at: datetime | None) -> None:
    """Pin the clock in tests; pass None to unpin."""
    global _frozen
    _frozen = at
