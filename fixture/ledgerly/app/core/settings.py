"""Configuration, read once from the environment."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_path: str
    currency: str
    rates_url: str


def load() -> Settings:
    return Settings(
        db_path=os.environ.get("LEDGERLY_DB", ":memory:"),
        currency=os.environ.get("LEDGERLY_CURRENCY", "USD"),
        rates_url=os.environ.get("LEDGERLY_RATES_URL", "http://rates.internal/v1"),
    )


settings = load()
