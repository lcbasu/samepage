"""Outbound HTTP. Every call has a timeout and is logged."""
import json
import urllib.request

from app.core.errors import AppError
from app.core.log import get_logger

log = get_logger(__name__)


def get_json(url: str, *, timeout_ms: int = 2000) -> dict:
    log.info("http.get", url=url)
    try:
        with urllib.request.urlopen(url, timeout=timeout_ms // 1000 or 1) as resp:
            return json.loads(resp.read())
    except OSError as exc:
        raise AppError(f"upstream failed: {url}", code="upstream_failed") from exc
