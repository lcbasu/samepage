# samepage

**One Meko memory for every coding agent.** Your team's standards, ADRs and the decisions people make
in review live in one [Meko](https://mekodata.ai) datapack. Claude Code, Codex, OpenCode and Cursor all
read it. A decision taught to one agent is followed by the next agent, and a review agent
checks every PR against that memory and cites the memory it used.

Built for ContextCon: Remember Everything, Challenge 01, "One Memory, Every Coding Agent".

[![Meko context](https://raw.githubusercontent.com/yugabyte/meko/main/assets/badges/meko-context.svg)](https://mekodata.ai)

## The result

The same 6 tickets went through Claude Code twice on a seeded repo with 12 team rules: once with no team
memory, once with only a 10-line pointer to the Meko datapack. A deterministic AST checker counted the
rule violations. No model grades another model here.

| Arm (Claude Code, Sonnet, 6 tickets each) | Violations | Rule breaks (corrections a reviewer must ask for) | Clean runs | Learned decision (R12) broken after T1 | Tests pass | Agent tokens |
|---|---|---|---|---|---|---|
| Baseline: the repo only | 12 | 4 | 3 of 6 | 1 | 6 of 6 | 409,780 |
| Meko: the same repo + pointer to the datapack | **2** | **2** | **5 of 6** | **0** | 6 of 6 | 431,522 (+5.3%) |

- **83% fewer violations and half the corrections.** The one rule break left in the Meko arm: T3 still
  used `Decimal` for FX after it had fetched ADR-0001.
- **The decision carried across sessions.** In T1, Priya's review comment ("money movements are
  ledger entries") was saved with `memory_add` by the T1 session. Later sessions searched Meko,
  and T2 and T6 named the rule when they followed it. In the baseline, T2 rewrote `amount_cents` with an `UPDATE`.
- **The cost is +5% tokens.** That buys searching memory before coding.
- This is a pilot: n = 6 per arm, one agent family. The runs were Claude Code subagents in the desktop app,
  because the headless `claude` and `codex` CLIs on the build machine were signed out. The harness for
  the full Claude Code + Codex run is `experiment/run.py exec`. Raw results are in `experiment/results/`
  and every diff is in `experiment/pilot-diffs/`.

## How it works

```mermaid
flowchart LR
  subgraph Repo["Team repo"]
    ADR["datapack/adr/*.md<br/>ADRs"]
    RJ["datapack/rules.json<br/>12 rules"]
    PTR["AGENTS.md / CLAUDE.md<br/>10-line pointer"]
  end
  subgraph Meko["Meko datapack: ledgerly-team (YugabyteDB / local SQLite)"]
    KB["Knowledge base<br/>ADRs, hybrid search"]
    CM["Collective memory<br/>promoted rules"]
    LM["Learnings<br/>decisions from sessions"]
    DT["Conversations + call log<br/>decision traces"]
  end
  ADR -- "samepage seed<br/>knowledgebase_upload_file" --> KB
  RJ -- "memory_add + memory_promote" --> CM
  CC["Claude Code<br/>meko agent connect claude"] -- "context_search" --> Meko
  CC -- "memory_add: Priya's decision" --> LM
  CX["Codex / OpenCode / Cursor<br/>meko agent connect codex"] -- "context_search finds it" --> LM
  PR["Pull request"] --> RV["samepage review<br/>GitHub Action / CLI"]
  RV -- "AST check (exact)" --> F["Findings"]
  RV -- "context_search per finding" --> Meko
  RV -- "conversation_add_message<br/>reasoning + plan" --> DT
  F --> CMT["PR comment citing the memory id<br/>and the agent that taught it"]
```

| Meko feature | Where samepage uses it |
|---|---|
| Datapack | `ledgerly-team`: one governed home for the team's context (`samepage seed`) |
| Knowledge base | ADRs uploaded with `knowledgebase_upload_file`; found by hybrid search and reranking |
| Memory, `memory_add` | Rules are seeded as memories. Agents save the decisions people make, tagged `taught_by` |
| Collective memory, `memory_promote` | Seeded rules are promoted at once. Learned decisions stay learnings until a person runs `samepage promote` |
| `meko agent connect` | Connects Claude Code and Codex (and OpenCode, Cursor, Kiro) to the same datapack, for every project |
| Decision traces | Every recall, decision and review is a conversation turn with `reasoning` and `plan`. Meko attaches the calls it made and the memories it saved. `samepage trace <id>` prints it, and the Meko web UI shows it |

## Quick start (local Meko, no account)

```sh
git clone https://github.com/lcbasu/samepage && cd samepage
./scripts/meko-local.sh                 # official Meko release, checksum-verified, data in .meko-data/
export MEKO_BIN=$PWD/.tools/meko-1.20261215.0/bin/meko MEKO_HOME=$PWD/.meko-data
python3 -m samepage seed                # ADRs -> knowledge base, rules -> collective memory
./scripts/demo.sh                       # decision -> another agent recalls it -> review cites it -> trace
```

Connect your agents to the same datapack, then put the pointer in your repo:

```sh
meko agent connect claude               # Claude Code, every project
meko agent connect codex                # Codex
python3 -m samepage connect --repo path/to/your/repo --pointer-only   # writes the AGENTS.md / CLAUDE.md pointer
```

With Meko Cloud, run `meko cloud-link` (it signs in through the browser, or takes an API key), or set
`MEKO_URL` and `MEKO_TOKEN`.

## Commands

| Command | What it does |
|---|---|
| `samepage seed` | Creates the datapack, uploads the ADRs, saves and promotes the rules. Running it again changes nothing |
| `samepage recall "<task>"` | Rules, ADR sections and decisions for a task, with ids. Recorded as a trace turn |
| `samepage decide "<decision>" --because "<why>" --said-by Priya` | Saves a team decision as a memory plus the turn that produced it |
| `samepage promote <memory-id>` | A person approves a learned decision into collective memory |
| `samepage check [--base REF] [--all]` | Exact AST check of changed files against all 12 rules. No model, no Meko |
| `samepage review [--base REF]` | Review agent: the check, then a cited memory per finding, then a decision-trace turn. `--offline` runs from `rules.json` |
| `samepage trace <conversation-id>` | Prints a decision trace: input, reasoning, plan, output, the calls, the memories saved |

### Review agent in GitHub Actions

```yaml
- uses: lcbasu/samepage@main
  with:
    root: .
    base: origin/${{ github.base_ref }}
    meko-url: ${{ secrets.MEKO_URL }}      # empty: offline review from rules.json
    meko-token: ${{ secrets.MEKO_TOKEN }}
```

It posts one PR comment per run and fails the job when a rule is broken. `.github/workflows/review.yml`
runs it on this repo's `fixture/`.

## The experiment

| Part | File |
|---|---|
| Seeded repo: a small order and wallet service that follows every rule | `fixture/ledgerly/` |
| 12 rules: 11 from ADRs and conventions, 1 learned in a session (R12) | `datapack/rules.json`, `datapack/adr/` |
| 6 tickets, each written to tempt specific rules | `experiment/tickets.json` |
| Checker: one AST check per rule, with tests that make every rule fire | `samepage/checker.py`, `tests/test_checker.py` |
| Harness: fresh git copy per run, isolated agent settings, scoring and the report | `experiment/run.py` |

```sh
python3 experiment/run.py exec --agent claude --arm baseline      # claude -p, --setting-sources project, no MCP
python3 experiment/run.py exec --agent claude --arm meko          # + Meko over MCP, + pointer
python3 experiment/run.py exec --agent codex  --arm meko          # codex exec --ignore-user-config, Meko over MCP
python3 experiment/run.py report                                  # experiment/results/summary.json
```

Fairness: both arms get the same code, README, tests and ticket text. The Meko arm adds only the
pointer. No rule text is ever written to the repo. Each run starts from a fresh copy, so nothing carries
over through code. Only Meko carries memory between sessions.

## Tests

```sh
python3 -m unittest discover -s tests -t .     # Meko is mocked (FakeMeko); CI needs no key
```

## License

MIT
