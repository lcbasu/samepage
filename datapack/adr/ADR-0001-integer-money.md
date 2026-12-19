# ADR-0001: Money is integer cents

Status: accepted (2025-03-02)

## Context
The 2025 payout reconciliation was off by $41.12 because discounts and FX were computed with floats.

## Decision
- All amounts are `int` cents (`amount_cents`). Rates and percentages are integer basis points (1% = 100 bps).
- No `float` values and no true division (`/`) in `app/`. Use `app.core.money.apply_bps(amount_cents, bps)`, which rounds half to even.
- FX rates are stored as integer parts-per-million and applied with integer math.

## Consequences
A 15% discount is `apply_bps(amount, 1500)`. Reviewers reject any `/` in `app/`.
