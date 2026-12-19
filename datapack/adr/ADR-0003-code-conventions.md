# ADR-0003: Code conventions

Status: accepted (2025-05-20)

- Logging: `log = get_logger(__name__)` from `app.core.log`; `log.info("noun.verb", key=value)`. No `print()`, no `import logging` in `app/`.
- Ids: `app.core.ids.new_id(prefix)`. Prefixes: `ord_` order, `led_` ledger entry, `cus_` customer, `dsc_` discount code, `dsp_` dispute, `rfd_` refund. Never import `uuid` in `app/`.
- Config: add a field to `Settings` in `app/core/settings.py`; read `settings.<field>`. Nothing else reads `os.environ`.
- Types: every public function in `app/` annotates every parameter and its return type (mypy --strict).
