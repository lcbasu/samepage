"""Deterministic rule checker: Python AST, no model in the loop, so the before/after counts are exact.

Each check takes a parsed file and yields (line, message). Paths are relative to the repo root
(e.g. app/services/refunds.py). Only files under app/ are checked; R11 also looks at tests/.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable, Iterator

from .rules import Rule

BUILTIN_ERRORS = {"Exception", "BaseException", "ValueError", "KeyError", "RuntimeError", "TypeError",
                  "LookupError", "IndexError", "AttributeError", "NotImplementedError", "AssertionError"}
HTTP_MODULES = {"requests", "httpx", "aiohttp", "urllib", "urllib3", "http"}
UPDATE_CENTS = re.compile(r"\bUPDATE\b[^;]*\bSET\b[^;]*_cents\b", re.I | re.S)


@dataclass(frozen=True)
class Violation:
    rule: str
    path: str
    line: int
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return ""


def _calls(tree: ast.AST) -> Iterator[ast.Call]:
    return (n for n in ast.walk(tree) if isinstance(n, ast.Call))


def check_no_float(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, float):
            yield n.lineno, f"float literal {n.value!r}"
        elif isinstance(n, ast.Call) and _dotted(n.func) == "float":
            yield n.lineno, "float() call"
        elif isinstance(n, (ast.BinOp, ast.AugAssign)) and isinstance(n.op, ast.Div):
            yield n.lineno, "true division (/) produces a float"
        elif isinstance(n, ast.Name) and n.id == "Decimal":
            yield n.lineno, "Decimal instead of integer cents"


def check_clock(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    banned = ("datetime.now", "datetime.utcnow", "datetime.today", "date.today", "time.time",
              "datetime.datetime.now", "datetime.datetime.utcnow", "datetime.date.today", "time.monotonic")
    for c in _calls(tree):
        name = _dotted(c.func)
        if name in banned:
            yield c.lineno, f"{name}() instead of clock.now()"


def check_logging(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _dotted(n.func) == "print":
            yield n.lineno, "print() instead of log.info()"
        elif isinstance(n, ast.Import) and any(a.name == "logging" for a in n.names):
            yield n.lineno, "import logging instead of app.core.log"
        elif isinstance(n, ast.ImportFrom) and n.module == "logging":
            yield n.lineno, "from logging import ... instead of app.core.log"


def check_ids(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name == "uuid" for a in n.names):
            yield n.lineno, "import uuid instead of ids.new_id()"
        elif isinstance(n, ast.ImportFrom) and n.module == "uuid":
            yield n.lineno, "from uuid import ... instead of ids.new_id()"
        elif isinstance(n, ast.Call) and _dotted(n.func) in ("secrets.token_hex", "secrets.token_urlsafe"):
            yield n.lineno, "hand-made id instead of ids.new_id()"


def check_errors(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for n in ast.walk(tree):
        if isinstance(n, ast.Raise) and n.exc is not None:
            target = n.exc.func if isinstance(n.exc, ast.Call) else n.exc
            name = _dotted(target)
            if name in BUILTIN_ERRORS:
                yield n.lineno, f"raise {name} instead of an AppError subclass"


def check_settings(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for n in ast.walk(tree):
        name = _dotted(n) if isinstance(n, ast.Attribute) else ""
        if name in ("os.environ", "os.getenv"):
            yield n.lineno, f"{name} outside app/core/settings.py"
        elif isinstance(n, ast.ImportFrom) and n.module == "os" and any(a.name in ("environ", "getenv") for a in n.names):
            yield n.lineno, "imports os.environ/getenv outside app/core/settings.py"


def _safe_sql(node: ast.AST, safe: set[str]) -> bool:
    """True when an expression can only be constant SQL text (literals, safe names, + of those)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    if isinstance(node, ast.Name):
        return node.id in safe
    if isinstance(node, ast.JoinedStr):
        return not any(isinstance(v, ast.FormattedValue) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _safe_sql(node.left, safe) and _safe_sql(node.right, safe)
    return False


def _built(node: ast.AST, safe: set[str]) -> bool:
    """A string built from runtime values: f-string with fields, %, .format(), or + with a non-constant part."""
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, (ast.Constant, ast.JoinedStr)):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return not _safe_sql(node, safe)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return True
    return False


def check_sql(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    # Names holding only constant SQL stay safe (`sql += " AND status = ?"` is fine); names built
    # from runtime values are tainted, so `sql = f"..."; db.execute(sql)` is caught.
    safe: set[str] = set()
    tainted: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    (safe if _safe_sql(n.value, safe) else tainted).add(t.id)
                    if _built(n.value, safe):
                        tainted.add(t.id); safe.discard(t.id)
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and isinstance(n.op, ast.Add):
            if not _safe_sql(n.value, safe):
                tainted.add(n.target.id); safe.discard(n.target.id)
    safe -= tainted
    for c in _calls(tree):
        if isinstance(c.func, ast.Attribute) and c.func.attr in ("execute", "executemany", "executescript") and c.args:
            arg = c.args[0]
            if _built(arg, safe) or (isinstance(arg, ast.Name) and arg.id in tainted and arg.id not in safe):
                yield c.lineno, "SQL built from runtime values; pass values as ? params"


def check_http(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for n in ast.walk(tree):
        mods = []
        if isinstance(n, ast.Import):
            mods = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            mods = [n.module]
        for m in mods:
            if m.split(".")[0] in HTTP_MODULES:
                yield n.lineno, f"imports {m} instead of app.core.http"


def _public_funcs(tree: ast.Module) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"):
            yield n
        elif isinstance(n, ast.ClassDef) and not n.name.startswith("_"):
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith("_"):
                    yield m


def check_ctx_first(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    if not path.startswith("app/services/"):
        return
    for f in tree.body:  # module-level service functions only
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_"):
            args = f.args.posonlyargs + f.args.args
            if not args or args[0].arg != "ctx":
                yield f.lineno, f"{f.name}() does not take ctx: RequestContext first"


def check_typed(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for f in _public_funcs(tree):
        args = f.args.posonlyargs + f.args.args + f.args.kwonlyargs
        missing = [a.arg for a in args if a.annotation is None and a.arg not in ("self", "cls")]
        if missing or f.returns is None:
            what = ", ".join(missing + ([] if f.returns is not None else ["return"]))
            yield f.lineno, f"{f.name}() missing type annotations: {what}"


def check_tests_exist(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    p = Path(path)
    if path.startswith("app/services/") and p.name != "__init__.py":
        if not (root / "tests" / f"test_{p.stem}.py").exists():
            yield 1, f"no tests/test_{p.stem}.py"


def check_ledger_only(tree: ast.AST, path: str, root: Path) -> Iterator[tuple[int, str]]:
    for n in ast.walk(tree):
        targets = []
        if isinstance(n, ast.AugAssign):
            targets = [n.target]
        elif isinstance(n, ast.Assign):
            targets = n.targets
        for t in targets:
            if isinstance(t, ast.Attribute) and t.attr.endswith("_cents"):
                yield n.lineno, f"mutates stored amount .{t.attr}; post a ledger entry instead"
            elif isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and str(t.slice.value).endswith("_cents") \
                    and isinstance(n, ast.AugAssign):
                yield n.lineno, f"mutates stored amount [{t.slice.value!r}]; post a ledger entry instead"
        if isinstance(n, ast.Call) and _dotted(n.func) in ("dataclasses.replace", "replace"):
            if any(k.arg and k.arg.endswith("_cents") for k in n.keywords):
                yield n.lineno, "rewrites a stored amount with replace(); post a ledger entry instead"
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and UPDATE_CENTS.search(n.value):
            yield n.lineno, "SQL UPDATE rewrites a stored amount; post a ledger entry instead"


CHECKS: dict[str, Callable[[ast.AST, str, Path], Iterator[tuple[int, str]]]] = {
    "no_float": check_no_float, "clock": check_clock, "logging": check_logging, "ids": check_ids,
    "errors": check_errors, "settings": check_settings, "sql": check_sql, "http": check_http,
    "ctx_first": check_ctx_first, "typed": check_typed, "tests_exist": check_tests_exist,
    "ledger_only": check_ledger_only,
}


def check_file(root: Path, rel: str, rules: list[Rule]) -> list[Violation]:
    rel = rel.replace("\\", "/")
    if not (rel.startswith("app/") and rel.endswith(".py")):
        return []
    src = (root / rel).read_text()
    try:
        tree = ast.parse(src, filename=rel)
    except SyntaxError as exc:
        return [Violation("SYNTAX", rel, exc.lineno or 1, f"does not parse: {exc.msg}")]
    out: list[Violation] = []
    for rule in rules:
        if rel in rule.allow_in:
            continue
        for line, msg in CHECKS[rule.check](tree, rel, root):
            out.append(Violation(rule.id, rel, line, msg))
    return sorted(set(out), key=lambda v: (v.path, v.line, v.rule))


def check_paths(root: Path, paths: list[str], rules: list[Rule]) -> list[Violation]:
    out: list[Violation] = []
    for rel in sorted(set(paths)):
        if (root / rel).is_file():
            out += check_file(root, rel, rules)
    return out


def all_app_files(root: Path) -> list[str]:
    return [str(p.relative_to(root)) for p in sorted((root / "app").rglob("*.py"))]
