#!/usr/bin/env bash
# The demo flow, end to end, against a local Meko (no account needed).
#   1. seed the team datapack   2. Claude Code learns a decision   3. a different agent recalls it
#   4. the review agent cites the memory   5. print the decision trace
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python3}
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

say "1. Seed: ADRs -> knowledge base, rules -> collective memory"
$PY -m samepage --agent samepage-seed seed | head -20

say "2. Claude Code session (T1): Priya states a team decision; the agent saves it with its trace"
$PY -m samepage --agent claude-code decide \
  "Money movements are ledger entries: never mutate a stored amount or balance; post a reversing entry with ledger.post()." \
  --because "Finance needs the audit trail for chargebacks" --said-by "Priya (staff engineer)" --rule-id R12

say "3. Codex session (T4, partial refunds): recalls team memory before coding"
$PY -m samepage --agent codex recall "partial refunds of a paid order" --limit 4

say "4. Review agent on a change that rewrites amount_cents"
tmp=$(mktemp -d); cp -R fixture/ledgerly/. "$tmp"; git -C "$tmp" init -q; git -C "$tmp" add -A
git -C "$tmp" -c user.email=d@x -c user.name=demo commit -qm base
cat > "$tmp/app/services/partial_refunds.py" <<'PYEOF'
from app.core import db
from app.core.context import RequestContext


def refund_partial(ctx: RequestContext, order_id: str, amount_cents: int) -> None:
    db.execute("UPDATE orders SET amount_cents = amount_cents - ? WHERE id = ?", (amount_cents, order_id))
PYEOF
$PY -m samepage --agent samepage-review review --root "$tmp" --title "demo partial refund" || true

say "5. Decision trace of the review (open it in the Meko web UI too: meko ui)"
conv=$($PY -m samepage --agent samepage-review review --root "$tmp" --format json | $PY -c 'import json,sys;print(json.load(sys.stdin)["trace"]["conversation_id"])')
$PY -m samepage --agent samepage-review trace "$conv" | tail -12
