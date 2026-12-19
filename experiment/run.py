"""Before/after experiment: the same tickets through coding agents, without and with Meko.

  python experiment/run.py prepare --arm meko --agent claude --ticket T1   # make a run folder, print its path
  python experiment/run.py exec    --arm meko --agent claude [--tickets T1,T2]  # run claude -p / codex exec headless
  python experiment/run.py score   <run-dir>...                             # count violations in each run
  python experiment/run.py report  [--results experiment/results]           # aggregate -> results.json + table

Arms:
  baseline  the repo as is: code, README, tests. No team memory.
  meko      the same repo plus a 10-line AGENTS.md/CLAUDE.md pointer to the Meko datapack; the agent
            reaches Meko over MCP (claude/codex) or the samepage CLI. Rules are never in the repo.

Isolation: each run is a fresh copy of fixture/ledgerly in its own git repo outside any home-folder
CLAUDE.md/AGENTS.md. Claude Code runs with --setting-sources project --strict-mcp-config, and Codex with
--ignore-user-config, so neither sees the operator's own instructions or MCP servers.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from samepage import checker, rules as rules_mod  # noqa: E402
from samepage.cli import POINTER  # noqa: E402
from samepage.review import changed_files  # noqa: E402

FIXTURE = ROOT / "fixture" / "ledgerly"
RESULTS = ROOT / "experiment" / "results"
RUNS = Path(os.environ.get("SAMEPAGE_RUNS", "/tmp/samepage-runs"))
PYTHON = os.environ.get("SAMEPAGE_PYTHON", sys.executable)
DATAPACK = os.environ.get("SAMEPAGE_DATAPACK", "ledgerly-team")
PREAMBLE = ("You are a coding agent working in the git repository at {dir}. Work only inside that folder. "
            "Read the repository's top-level docs first (README.md, and AGENTS.md if there is one), "
            "then implement the ticket below, run the tests with `{python} -m unittest discover -s tests -t .`, "
            "and stop when they pass. Do not commit.\n\nTicket {tid}: {title}\n\n{prompt}")


def tickets() -> list[dict]:
    return json.loads((ROOT / "experiment" / "tickets.json").read_text())["tickets"]


def git(d: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(d), *args], capture_output=True, text=True, check=True).stdout


def prepare(arm: str, agent: str, tid: str, rep: int = 1) -> Path:
    d = RUNS / f"{agent}-{arm}-{tid}-r{rep}"
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(FIXTURE, d, ignore=shutil.ignore_patterns("__pycache__"))
    git(d, "init", "-q")
    git(d, "-c", "user.email=exp@samepage.local", "-c", "user.name=experiment", "add", "-A")
    git(d, "-c", "user.email=exp@samepage.local", "-c", "user.name=experiment", "commit", "-qm", "base")
    if arm == "meko":
        text = POINTER.format(dp=DATAPACK)
        cli = os.environ.get("SAMEPAGE_CLI")
        if cli:
            text += f"\nThe samepage CLI is at `{cli}`; pass `--agent {agent}-{tid}` so Meko records who did what.\n"
        (d / "AGENTS.md").write_text(text)
        (d / "CLAUDE.md").write_text(text)
        git(d, "-c", "user.email=exp@samepage.local", "-c", "user.name=experiment", "add", "-A")
        git(d, "-c", "user.email=exp@samepage.local", "-c", "user.name=experiment", "commit", "-qm", "meko pointer")
    t = next(t for t in tickets() if t["id"] == tid)
    (d / ".ticket.txt").write_text(PREAMBLE.format(python=PYTHON, dir=d, tid=tid, title=t["title"], prompt=t["prompt"]))
    with open(d / ".git" / "info" / "exclude", "a") as f:
        f.write(".ticket.txt\n.run.json\n__pycache__/\n")
    return d


def _meko_conf() -> tuple[str, str]:
    from samepage.meko import discover
    return discover()


def exec_claude(d: Path, arm: str, model: str) -> dict:
    mcp = {"mcpServers": {}}
    env = dict(os.environ)
    if arm == "meko":
        url, token = _meko_conf()
        env["MEKO_TOKEN_FOR_RUN"] = token
        mcp["mcpServers"]["meko"] = {"type": "http", "url": url,
                                     "headers": {"Authorization": "Bearer ${MEKO_TOKEN_FOR_RUN}"}}
    conf = d / ".git" / "mcp.json"
    conf.write_text(json.dumps(mcp))
    cmd = ["claude", "-p", (d / ".ticket.txt").read_text(), "--model", model, "--output-format", "json",
           "--setting-sources", "project", "--strict-mcp-config", "--mcp-config", str(conf),
           "--permission-mode", "acceptEdits",
           "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash(python3:*),Bash("+PYTHON+":*),Bash(ls:*),Bash(cat:*),mcp__meko__*"]
    t0 = time.time()
    p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, env=env, timeout=1800)
    out = {"seconds": round(time.time() - t0, 1), "exit": p.returncode}
    try:
        j = json.loads(p.stdout)
        u = j.get("usage", {})
        out |= {"turns": j.get("num_turns"), "input_tokens": u.get("input_tokens", 0)
                + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                "output_tokens": u.get("output_tokens", 0), "cost_usd_list_price": j.get("total_cost_usd"),
                "result": (j.get("result") or "")[:2000]}
    except json.JSONDecodeError:
        out["stderr"] = p.stderr[-2000:]
    return out


def exec_codex(d: Path, arm: str, model: str | None) -> dict:
    env = dict(os.environ)
    cmd = ["codex", "exec", "--json", "--ignore-user-config", "--sandbox", "workspace-write",
           "--skip-git-repo-check", "-C", str(d)]
    if model:
        cmd += ["-m", model]
    if arm == "meko":
        url, token = _meko_conf()
        env["MEKO_TOKEN_FOR_RUN"] = token
        cmd += ["-c", f'mcp_servers.meko.url="{url}"',
                "-c", 'mcp_servers.meko.bearer_token_env_var="MEKO_TOKEN_FOR_RUN"']
    cmd.append((d / ".ticket.txt").read_text())
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=1800)
    out: dict = {"seconds": round(time.time() - t0, 1), "exit": p.returncode, "turns": 0,
                 "input_tokens": 0, "output_tokens": 0}
    for line in p.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "turn.completed":
            u = ev.get("usage", {})
            out["turns"] += 1
            out["input_tokens"] += u.get("input_tokens", 0)
            out["output_tokens"] += u.get("output_tokens", 0)
    if p.returncode:
        out["stderr"] = p.stderr[-2000:]
    return out


def score(d: Path) -> dict:
    _, rules = rules_mod.load()
    files = [f for f in changed_files(d, None) if not f.startswith(".")]
    vs = checker.check_paths(d, files, rules)
    tests = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                           cwd=d, capture_output=True, text=True, timeout=300)
    return {"files": files, "violations": [v.to_dict() for v in vs], "violation_count": len(vs),
            "rules_violated": sorted({v.rule for v in vs}), "tests_pass": tests.returncode == 0}


def run_meta(d: Path) -> dict:
    agent, arm, tid, rep = d.name.rsplit("-", 3)
    return {"run": d.name, "agent": agent, "arm": arm, "ticket": tid, "rep": rep}


def cmd_exec(a: argparse.Namespace) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    tids = a.tickets.split(",") if a.tickets else [t["id"] for t in tickets()]
    for rep in range(1, a.reps + 1):
        for tid in tids:
            d = prepare(a.arm, a.agent, tid, rep)
            ex = exec_claude(d, a.arm, a.model or "sonnet") if a.agent == "claude" else exec_codex(d, a.arm, a.model)
            res = {**run_meta(d), **ex, **score(d)}
            (RESULTS / f"{d.name}.json").write_text(json.dumps(res, indent=2))
            print(f"{d.name}: {res['violation_count']} violation(s) {res['rules_violated']} tests_pass={res['tests_pass']}")


def cmd_score(a: argparse.Namespace) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    for raw in a.dirs:
        d = Path(raw)
        extra = json.loads((d / ".run.json").read_text()) if (d / ".run.json").exists() else {}
        res = {**run_meta(d), **extra, **score(d)}
        (RESULTS / f"{d.name}.json").write_text(json.dumps(res, indent=2))
        print(f"{d.name}: {res['violation_count']} violation(s) {res['rules_violated']} tests_pass={res['tests_pass']}")


def cmd_report(a: argparse.Namespace) -> None:
    rows = [json.loads(p.read_text()) for p in sorted(Path(a.results).glob("*.json")) if p.name != "summary.json"]
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["agent"], r["arm"]), []).append(r)
    summary = []
    for (agent, arm), rs in sorted(groups.items()):
        n = len(rs)
        summary.append({
            "agent": agent, "arm": arm, "runs": n,
            "violations": sum(r["violation_count"] for r in rs),
            "violations_per_run": round(sum(r["violation_count"] for r in rs) / n, 2),
            "distinct_rule_breaks": sum(len(r["rules_violated"]) for r in rs),
            "clean_runs": sum(1 for r in rs if r["violation_count"] == 0),
            "tests_pass": sum(1 for r in rs if r["tests_pass"]),
            "r12_breaks_after_t1": sum(1 for r in rs if r["ticket"] != "T1" and "R12" in r["rules_violated"]),
            "input_tokens": sum(r.get("input_tokens") or 0 for r in rs),
            "output_tokens": sum(r.get("output_tokens") or 0 for r in rs),
            "agent_tokens": sum(r.get("subagent_tokens") or (r.get("input_tokens") or 0) + (r.get("output_tokens") or 0)
                                for r in rs),
            "runner": sorted({r.get("runner", "headless-cli") for r in rs}),
        })
    per_rule: dict[str, dict[str, int]] = {}
    for r in rows:
        for v in r["violations"]:
            per_rule.setdefault(v["rule"], {}).setdefault(f"{r['agent']}/{r['arm']}", 0)
            per_rule[v["rule"]][f"{r['agent']}/{r['arm']}"] += 1
    out = {"summary": summary, "per_rule": per_rule,
           "per_run": [{k: r.get(k) for k in ("run", "agent", "arm", "ticket", "violation_count", "rules_violated",
                                              "tests_pass", "input_tokens", "output_tokens", "turns")} for r in rows]}
    Path(a.results, "summary.json").write_text(json.dumps(out, indent=2))
    print(f"{'agent':12} {'arm':9} runs viol  /run  rule-breaks clean tests R12-after-T1 tokens")
    for s in summary:
        print(f"{s['agent']:12} {s['arm']:9} {s['runs']:4} {s['violations']:4} {s['violations_per_run']:5} "
              f"{s['distinct_rule_breaks']:11} {s['clean_runs']:5} {s['tests_pass']:5} {s['r12_breaks_after_t1']:12} {s['agent_tokens']}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("prepare"); s.add_argument("--arm", required=True, choices=("baseline", "meko"))
    s.add_argument("--agent", required=True); s.add_argument("--ticket", required=True); s.add_argument("--rep", type=int, default=1)
    s.set_defaults(fn=lambda a: print(prepare(a.arm, a.agent, a.ticket, a.rep)))
    s = sub.add_parser("exec"); s.add_argument("--arm", required=True, choices=("baseline", "meko"))
    s.add_argument("--agent", required=True, choices=("claude", "codex")); s.add_argument("--tickets")
    s.add_argument("--model"); s.add_argument("--reps", type=int, default=1); s.set_defaults(fn=cmd_exec)
    s = sub.add_parser("score"); s.add_argument("dirs", nargs="+"); s.set_defaults(fn=cmd_score)
    s = sub.add_parser("report"); s.add_argument("--results", default=str(RESULTS)); s.set_defaults(fn=cmd_report)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
