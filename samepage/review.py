"""Review agent: check a change against team memory and cite the memory behind every finding."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import checker
from .meko import Meko, MekoError
from .memory import recall
from .rules import Rule


def changed_files(root: Path, base: str | None) -> list[str]:
    """Files changed since base (committed, staged, unstaged, untracked), relative to root."""
    def git(*args: str) -> list[str]:
        out = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout
        return [l for l in out.splitlines() if l]
    prefix = git("rev-parse", "--show-prefix")
    prefix = prefix[0] if prefix else ""
    files = set()
    if base:
        files |= set(git("diff", "--name-only", "--relative", f"{base}...HEAD"))
    has_head = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
                              capture_output=True).returncode == 0
    if has_head:
        files |= set(git("diff", "--name-only", "--relative", "HEAD"))
    files |= set(git("ls-files", "--others", "--exclude-standard"))
    return sorted(f[len(prefix):] if prefix and f.startswith(prefix) else f for f in files)


@dataclass
class Finding:
    violation: checker.Violation
    rule: Rule
    citations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Review:
    findings: list[Finding]
    files: list[str]
    trace: dict[str, Any] = field(default_factory=dict)
    offline: bool = False

    @property
    def ok(self) -> bool:
        return not self.findings

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "files": self.files, "offline": self.offline, "trace": self.trace,
                "findings": [{**f.violation.to_dict(), "title": f.rule.title, "rule_text": f.rule.rule,
                              "source": f.rule.adr, "citations": f.citations} for f in self.findings]}

    def markdown(self) -> str:
        if self.ok:
            head = f"### samepage review: no rule violations in {len(self.files)} changed file(s)"
            return head + self._trace_line()
        by_rule: dict[str, list[Finding]] = {}
        for f in self.findings:
            by_rule.setdefault(f.rule.id, []).append(f)
        lines = [f"### samepage review: {len(self.findings)} violation(s) of {len(by_rule)} team rule(s)", ""]
        for rid, fs in by_rule.items():
            r = fs[0].rule
            lines.append(f"**{rid} · {r.title}** ({r.adr}{', learned in an agent session' if r.origin == 'learned' else ''})")
            lines.append(f"> {r.rule}")
            for f in fs:
                v = f.violation
                lines.append(f"- `{v.path}:{v.line}` {v.message}")
            cites = fs[0].citations
            if cites:
                c = cites[0]
                who = f", taught by `{c['taught_by']}`" if c.get("taught_by") else ""
                lines.append(f"- Memory used: `{c['source']}:{c['id']}` (score {c['score']}{who})")
            lines.append(f"- Fix: `{r.good}`")
            lines.append("")
        return "\n".join(lines) + self._trace_line()

    def _trace_line(self) -> str:
        if self.offline:
            return "\n\n<sub>Offline review: rules read from datapack/rules.json (no Meko connection in this run).</sub>"
        if self.trace:
            return (f"\n\n<sub>Decision trace: Meko conversation `{self.trace.get('conversation_id')}`, "
                    f"turn `{self.trace.get('message_id')}`.</sub>")
        return ""


def review(root: Path, rules: list[Rule], m: Meko | None, *, base: str | None = None,
           files: list[str] | None = None, agent: str = "samepage-review") -> Review:
    files = files if files is not None else changed_files(root, base)
    violations = checker.check_paths(root, files, rules)
    by_id = {r.id: r for r in rules}
    findings = [Finding(v, by_id[v.rule]) for v in violations if v.rule in by_id]
    rv = Review(findings=findings, files=files, offline=m is None)
    if m is None:
        return rv
    cache: dict[str, list[dict[str, Any]]] = {}
    for f in findings:
        if f.rule.id not in cache:
            hits = recall(m, f"{f.rule.id} {f.rule.title}: {f.violation.message}", limit=5)
            # Prefer the memory that names this rule; fall back to the best hit.
            named = [h for h in hits if h.get("rule_id") == f.rule.id or f"[{f.rule.id}]" in h["text"]]
            cache[f.rule.id] = (named or hits)[:2]
        f.citations = cache[f.rule.id]
    verdict = "approve" if rv.ok else "request_changes"
    reasoning = "; ".join(
        f"{f.rule.id} at {f.violation.path}:{f.violation.line} ({f.violation.message}) "
        f"cites {f.citations[0]['source']}:{f.citations[0]['id']}" if f.citations else
        f"{f.rule.id} at {f.violation.path}:{f.violation.line} (no memory found)"
        for f in findings) or "No team rule violated in the changed files."
    try:
        turn = m.call("conversation_add_message",
                      input=f"Review {len(files)} changed file(s): {', '.join(files)[:2000]}",
                      output=f"{verdict}: {len(findings)} violation(s)",
                      reasoning=reasoning[:8000],
                      plan=json.dumps([f"fix {f.violation.path}:{f.violation.line} per {f.rule.id}" for f in findings][:50]),
                      metadata={"kind": "review", "verdict": verdict,
                                "rules": sorted({f.rule.id for f in findings})})
        rv.trace = {"conversation_id": turn.get("conversation_id"), "message_id": turn.get("message_id"),
                    "verdict": verdict}
    except MekoError as exc:
        rv.trace = {"error": str(exc)}
    return rv
