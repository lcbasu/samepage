# ADR-0004: Service layer contract

Status: accepted (2025-06-08)

- Every public function in `app/services/` takes `ctx: RequestContext` first.
- Errors: raise `AppError` subclasses from `app.core.errors` (`NotFound`, `Invalid`, `Conflict`) with a stable `code=`. Never raise builtin exceptions; the API maps `code` to HTTP.
- Every `app/services/<name>.py` ships with `tests/test_<name>.py` (unittest, frozen clock, `db.reset()` in setUp).
