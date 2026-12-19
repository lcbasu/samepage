# ADR-0002: One clock

Status: accepted (2025-04-11)

## Decision
Time comes only from `app.core.clock.now()`: timezone-aware UTC, freezable with `clock.freeze()` in tests.
Never call `datetime.now()`, `datetime.utcnow()`, `date.today()` or `time.time()` in `app/`.

## Why
Discount-code expiry broke for customers east of UTC, and tests that depended on wall-clock time flaked.
