"""samepage: one Meko memory for every coding agent.

  samepage seed                       datapack from datapack/ (ADRs -> knowledge base, rules -> collective memory)
  samepage recall "<task>"            the rules and decisions that apply to a task
  samepage decide "<decision>" ...    save a team decision and its decision trace
  samepage promote <memory-id>...     promote reviewed learnings into collective memory
  samepage check [--base REF]         exact rule check of changed files (no model, no Meko)
  samepage review [--base REF]        review agent: check + cite the memory used + record a decision trace
  samepage trace <conversation-id>    print a conversation's decision trace from Meko
  samepage connect <agent> [--repo D] connect claude/codex/opencode/cursor and add the repo pointer
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from . import checker, memory, review as review_mod, rules as rules_mod
from .meko import HttpMeko, MekoError

POINTER = """## Team memory (Meko)

This repo's standards, ADRs and team decisions live in the Meko datapack `{dp}`, not in this file.

- Before you write code, search it for the task (`context_search`, datapack `{dp}`) and follow what it returns.
- When a person states a new team decision, save it with `memory_add` in datapack `{dp}`
  (metadata `{{"kind": "decision", "taught_by": "<your agent name>"}}`) before you finish.
- No Meko MCP tools in this session? Use the CLI: `samepage recall "<task>"` and `samepage decide "<decision>" --because "<why>"`.
"""


def _client(args: argparse.Namespace, title: str) -> HttpMeko:
    m = HttpMeko.from_env(agent_id=args.agent)
    # One conversation per agent session: every recall, decision and review it makes is one trace.
    m.start(title, datapack=args.datapack, create=getattr(args, "create", False),
            session_id=getattr(args, "session", None) or f"samepage-{args.agent}-{args.datapack}")
    return m


def cmd_seed(args: argparse.Namespace) -> int:
    data, rules = rules_mod.load(args.rules)
    args.datapack = args.datapack or data["datapack"]
    args.create = True
    m = _client(args, "samepage seed")
    m.call("datapack_update", datapack_id=m.datapack_id, description=data["description"])
    desc = m.call("datapack_describe", datapack_id=m.datapack_id)
    if desc.get("collective_memory_count") and not args.force:
        print(json.dumps({"datapack": args.datapack, "datapack_id": m.datapack_id, "already_seeded": True,
                          "collective_memories": desc.get("collective_memory_count"),
                          "knowledge_chunks": desc.get("knowledge_chunk_count")}, indent=2))
        return 0
    out = memory.seed(m, rules, Path(args.rules).parent / "adr", promote=not args.no_promote)
    print(json.dumps({"datapack": args.datapack, "datapack_id": m.datapack_id, **out}, indent=2))
    return 0


def cmd_recall(args: argparse.Namespace) -> int:
    m = _client(args, f"recall: {args.task[:60]}")
    hits = memory.recall(m, args.task, limit=args.limit)
    memory.record_recall(m, args.task, hits)
    if args.json:
        print(json.dumps(hits, indent=2))
        return 0
    for h in hits:
        tag = h.get("rule_id") or h.get("kind") or h["source"]
        print(f"- ({tag}, {h['source']}:{h['id']}, score {h['score']}) {h['text']}")
    if not hits:
        print("No team memory matched this task.")
    return 0


def cmd_decide(args: argparse.Namespace) -> int:
    m = _client(args, f"decision: {args.decision[:60]}")
    out = memory.decide(m, args.decision, because=args.because, said_by=args.said_by, agent=args.agent,
                        rule_id=args.rule_id, context=args.context or "")
    print(json.dumps(out, indent=2))
    return 0


def cmd_promote(args: argparse.Namespace) -> int:
    m = _client(args, "promote learnings")
    print(json.dumps(memory.promote(m, args.ids), indent=2))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    _, rules = rules_mod.load(args.rules)
    root = Path(args.root).resolve()
    files = checker.all_app_files(root) if args.all else review_mod.changed_files(root, args.base)
    vs = checker.check_paths(root, files, rules)
    if args.json:
        print(json.dumps({"files": files, "violations": [v.to_dict() for v in vs],
                          "rules_violated": sorted({v.rule for v in vs})}, indent=2))
    else:
        for v in vs:
            print(f"{v.path}:{v.line}: {v.rule} {v.message}")
        print(f"{len(vs)} violation(s), {len({v.rule for v in vs})} rule(s), {len(files)} file(s) checked")
    return 1 if vs and args.strict else 0


def cmd_review(args: argparse.Namespace) -> int:
    _, rules = rules_mod.load(args.rules)
    root = Path(args.root).resolve()
    m = None
    if not args.offline:
        try:
            m = _client(args, f"review {args.title or root.name}")
        except (MekoError, OSError) as exc:
            if args.require_meko:
                raise
            print(f"samepage: Meko not reachable ({exc}); reviewing offline from rules.json", file=sys.stderr)
    rv = review_mod.review(root, rules, m, base=args.base, agent=args.agent)
    text = json.dumps(rv.to_dict(), indent=2) if args.format == "json" else rv.markdown()
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)
    return 1 if (not rv.ok and args.strict) else 0


def cmd_trace(args: argparse.Namespace) -> int:
    m = HttpMeko.from_env(agent_id=args.agent)
    m.start("trace lookup", datapack=args.datapack)
    base = m.url.rsplit("/mcp", 1)[0]
    url = f"{base}/api/v1/datapacks/{m.datapack_id}/conversations/{args.conversation_id}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {m.token}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    data = data.get("data", data)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    conv = data.get("conversation", data)
    print(f"# {conv.get('title')} · agent {conv.get('agent_id')} · {conv.get('messages')} turn(s)")
    for t in conv.get("thread") or []:
        print(f"\n## turn {t.get('message_id')} · {t.get('started_at')}")
        for k in ("input", "reasoning", "plan", "output"):
            if t.get(k):
                print(f"{k}: {t[k]}")
        for c in t.get("calls") or []:
            print(f"  call {c.get('tool')} ok={c.get('ok')} {c.get('ms')}ms memories={c.get('memory_n')} kb={c.get('kb_n')}")
        for mid, text in zip(t.get("memory_ids") or [], t.get("memory_texts") or []):
            print(f"  saved memory {mid}: {text}")
    return 0


def cmd_connect(args: argparse.Namespace) -> int:
    exe = os.environ.get("MEKO_BIN") or shutil.which("meko")
    if args.agent_name and exe and not args.pointer_only:
        subprocess.run([exe, "agent", "connect", args.agent_name], check=True)
    if args.repo:
        repo = Path(args.repo)
        text = POINTER.format(dp=args.datapack)
        for name in ("AGENTS.md", "CLAUDE.md"):
            p = repo / name
            old = p.read_text() if p.exists() else ""
            if "## Team memory (Meko)" not in old:
                p.write_text((old.rstrip() + "\n\n" if old else "") + text)
                print(f"wrote {p}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="samepage", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--datapack", default=os.environ.get("SAMEPAGE_DATAPACK", "ledgerly-team"))
    p.add_argument("--agent", default=os.environ.get("SAMEPAGE_AGENT", "samepage"), help="agent id recorded in Meko")
    p.add_argument("--rules", default=str(rules_mod.DEFAULT_RULES))
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("seed"); s.add_argument("--no-promote", action="store_true"); s.add_argument("--force", action="store_true"); s.set_defaults(fn=cmd_seed)
    s = sub.add_parser("recall"); s.add_argument("task"); s.add_argument("--limit", type=int, default=8)
    s.add_argument("--json", action="store_true"); s.add_argument("--session"); s.set_defaults(fn=cmd_recall)
    s = sub.add_parser("decide"); s.add_argument("decision"); s.add_argument("--because", required=True)
    s.add_argument("--said-by", default="a teammate"); s.add_argument("--rule-id"); s.add_argument("--context")
    s.add_argument("--session"); s.set_defaults(fn=cmd_decide)
    s = sub.add_parser("promote"); s.add_argument("ids", nargs="+"); s.set_defaults(fn=cmd_promote)
    for name, fn in (("check", cmd_check), ("review", cmd_review)):
        s = sub.add_parser(name); s.add_argument("--root", default="."); s.add_argument("--base")
        s.add_argument("--strict", action="store_true", help="exit 1 on violations"); s.set_defaults(fn=fn)
        if name == "check":
            s.add_argument("--all", action="store_true"); s.add_argument("--json", action="store_true")
        else:
            s.add_argument("--offline", action="store_true"); s.add_argument("--require-meko", action="store_true")
            s.add_argument("--format", choices=("md", "json"), default="md"); s.add_argument("--out")
            s.add_argument("--title"); s.add_argument("--session")
    s = sub.add_parser("trace"); s.add_argument("conversation_id"); s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_trace)
    s = sub.add_parser("connect"); s.add_argument("agent_name", nargs="?", choices=("claude", "codex", "opencode", "cursor", "kiro"))
    s.add_argument("--repo"); s.add_argument("--pointer-only", action="store_true"); s.set_defaults(fn=cmd_connect)

    argv = list(sys.argv[1:] if argv is None else argv)
    for flag in ("--agent", "--datapack", "--rules"):  # accept global flags after the subcommand too
        if flag in argv[1:]:
            i = argv.index(flag, 1)
            if i + 1 < len(argv):
                argv = [flag, argv[i + 1]] + argv[:i] + argv[i + 2:]
    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except MekoError as exc:
        print(f"samepage: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
