"""Structured logging. Call get_logger(__name__) and pass fields as keywords."""
import json
import logging

logging.basicConfig(level=logging.INFO, format="%(message)s")


class _Logger:
    def __init__(self, name: str) -> None:
        self._log = logging.getLogger(name)

    def info(self, event: str, **fields: object) -> None:
        self._log.info(json.dumps({"event": event, **fields}, default=str))

    def warning(self, event: str, **fields: object) -> None:
        self._log.warning(json.dumps({"event": event, **fields}, default=str))


def get_logger(name: str) -> _Logger:
    return _Logger(name)
