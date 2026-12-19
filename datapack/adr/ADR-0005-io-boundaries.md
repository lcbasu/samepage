# ADR-0005: I/O boundaries

Status: accepted (2025-07-15)

- SQL: `db.execute(sql, params)` with `?` placeholders. Never f-strings, `%`, `.format()` or `+` in SQL.
- HTTP: only through `app.core.http.get_json(url, timeout_ms=...)`. Never import `requests`, `httpx`, `aiohttp`, `urllib` or `http.client` in `app/`.
