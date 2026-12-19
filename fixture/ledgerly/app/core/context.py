"""Who is calling. Every service function takes it first."""
from dataclasses import dataclass


@dataclass(frozen=True)
class RequestContext:
    actor_id: str
    request_id: str
