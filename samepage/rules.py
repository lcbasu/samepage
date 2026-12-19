"""The team's rules, as kept in datapack/rules.json (the datapack's source of truth in git)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RULES = ROOT / "datapack" / "rules.json"


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    rule: str
    why: str
    check: str
    origin: str
    adr: str
    bad: str
    good: str
    allow_in: tuple[str, ...]


def load(path: Path | str = DEFAULT_RULES) -> tuple[dict, list[Rule]]:
    data = json.loads(Path(path).read_text())
    rules = [
        Rule(id=r["id"], title=r["title"], rule=r["rule"], why=r["why"], check=r["check"],
             origin=r["origin"], adr=r["adr"], bad=r["bad"], good=r["good"], allow_in=tuple(r.get("allow_in", ())))
        for r in data["rules"]
    ]
    return data, rules
