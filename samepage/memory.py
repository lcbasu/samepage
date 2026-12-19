"""Team memory operations on a Meko datapack: seed, recall, decide (with a decision trace), promote."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .meko import Meko, MekoError
from .rules import ROOT, Rule


def rule_text(r: Rule) -> str:
    return (f"[{r.id}] {r.title}. Rule: {r.rule} Why: {r.why} Bad: {r.bad} Good: {r.good} "
            f"Source: {r.adr}.")


def seed(m: Meko, rules: list[Rule], adr_dir: Path, *, promote: bool = True) -> dict[str, Any]:
    """Upload the ADRs to the knowledge base and save each accepted rule as a memory.

    Accepted rules are promoted into the datapack's collective memory (team-approved knowledge).
    Learned rules (origin "learned") are not seeded: an agent session teaches them.
    """
    uploaded = []
    for f in sorted(adr_dir.glob("*.md")):
        m.call("knowledgebase_upload_file", path=str(f.resolve()))
        uploaded.append(f.name)
    ids = []
    index = "; ".join(f"{r.id} {r.title}" for r in rules if r.origin != "learned")
    res = m.call("memory_add", text=f"ledgerly team rules index (search a rule id or topic for details): {index}. "
                                    "Team decisions learned in agent sessions are saved as memories of kind decision.",
                 metadata={"kind": "index"})
    ids.append(res["results"][0]["id"])
    for r in rules:
        if r.origin == "learned":
            continue
        res = m.call("memory_add", text=rule_text(r),
                     metadata={"kind": "rule", "rule_id": r.id, "source": r.adr, "origin": r.origin})
        ids.append(res["results"][0]["id"])
    promoted: dict[str, Any] = {}
    if promote and ids:
        promoted = m.call("memory_promote", memory_ids=ids)
    return {"knowledge_files": uploaded, "rule_memories": ids, "promoted": promoted}


def recall(m: Meko, task: str, limit: int = 8) -> list[dict[str, Any]]:
    """Rules and decisions relevant to a task, from memories and the knowledge base, with ids."""
    res = m.call("context_search", query=task, limit=limit)["results"]
    # The knowledge base holds the ADRs and the promoted (team-approved) rules; widen it for recall.
    kb = m.call("knowledgebase_search", query=task, limit=max(limit, 12)).get("results") or []
    seen = {h.get("id") for h in res.get("knowledge_base") or []}
    res["knowledge_base"] = (res.get("knowledge_base") or []) + [h for h in kb if h.get("id") not in seen]
    out = []
    for hit in res.get("memory") or []:
        meta = hit.get("metadata") or {}
        out.append({"source": "memory", "id": hit["id"], "text": hit["memory"],
                    "score": round(float(hit.get("score", 0)), 3), "kind": meta.get("kind"),
                    "rule_id": meta.get("rule_id"), "taught_by": meta.get("taught_by") or hit.get("agent_id")})
    for hit in res.get("knowledge_base") or []:
        out.append({"source": "knowledge_base", "id": hit.get("id") or hit.get("document_id"),
                    "text": hit.get("chunk_text", "")[:600],
                    "score": round(1 - float(hit.get("distance", 0) or 0), 3),
                    "kind": "promoted" if (hit.get("metadata_filters") or {}).get("source") == "memory" else "doc"})
    return out


def record_recall(m: Meko, task: str, hits: list[dict[str, Any]]) -> None:
    """Record what the agent looked up and what memory it got back, so the turn's trace shows it."""
    used = [f"{h['source']}:{h['id']}" + (f" ({h['rule_id']})" if h.get("rule_id") else "")
            + (f" taught by {h['taught_by']}" if h.get("kind") == "decision" and h.get("taught_by") else "")
            for h in hits]
    m.call("conversation_add_message", input=f"recall: {task}",
           output="; ".join(used) or "no team memory matched",
           reasoning="Searched team memory before writing code, as the repo's AGENTS.md asks.",
           metadata={"kind": "recall", "memory_ids": [h["id"] for h in hits if h["source"] == "memory"]})


def decide(m: Meko, decision: str, *, because: str, said_by: str, agent: str,
           rule_id: str | None = None, context: str = "") -> dict[str, Any]:
    """Save a team decision as a memory and record the turn that produced it (the decision trace)."""
    meta = {"kind": "decision", "taught_by": agent, "said_by": said_by, "because": because}
    if rule_id:
        meta["rule_id"] = rule_id
    mem = m.call("memory_add", text=f"Team decision{f' [{rule_id}]' if rule_id else ''}: {decision} Why: {because}",
                 metadata=meta)
    mem_id = mem["results"][0]["id"]
    turn = m.call("conversation_add_message",
                  input=context or f"{said_by}: {decision}",
                  output=f"Saved team decision {mem_id}: {decision}",
                  reasoning=f"{said_by} stated a team-wide decision during review. Because: {because}. "
                            f"Saved as a memory so every agent on this datapack follows it.",
                  plan=json.dumps(["memory_add decision", "apply decision in this change",
                                   "promote after human review (samepage promote)"]),
                  metadata={"kind": "decision", "memory_id": mem_id, "agent": agent})
    return {"memory_id": mem_id, "message_id": turn.get("message_id"), "conversation_id": turn.get("conversation_id")}


def promote(m: Meko, memory_ids: list[str]) -> dict[str, Any]:
    if not memory_ids:
        raise MekoError("no memory ids to promote")
    return m.call("memory_promote", memory_ids=memory_ids)
