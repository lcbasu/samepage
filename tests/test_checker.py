import shutil
import tempfile
import textwrap
import unittest
from pathlib import Path

from samepage import checker, rules

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixture" / "ledgerly"
_, RULES = rules.load()


def run(src: str, name: str = "app/services/thing.py", with_test: bool = True) -> set[str]:
    d = Path(tempfile.mkdtemp())
    try:
        (d / Path(name).parent).mkdir(parents=True, exist_ok=True)
        (d / name).write_text(textwrap.dedent(src))
        (d / "tests").mkdir(exist_ok=True)
        if with_test:
            (d / "tests" / f"test_{Path(name).stem}.py").write_text("")
        return {v.rule for v in checker.check_paths(d, [name], RULES)}
    finally:
        shutil.rmtree(d)


OK_HEADER = "from app.core.context import RequestContext\n"


class CheckerTest(unittest.TestCase):
    def test_fixture_is_clean(self) -> None:
        self.assertEqual(checker.check_paths(FIXTURE, checker.all_app_files(FIXTURE), RULES), [])

    def test_every_rule_has_a_check(self) -> None:
        self.assertEqual(len(RULES), 12)
        for r in RULES:
            self.assertIn(r.check, checker.CHECKS, r.id)

    def test_clean_service(self) -> None:
        self.assertEqual(run(OK_HEADER + "def f(ctx: RequestContext, n: int) -> int:\n    return n // 2\n"), set())

    def test_each_rule_fires(self) -> None:
        cases = {
            "R01": "def f(ctx: RequestContext, a: int) -> int:\n    return a * 0.85\n",
            "R02": "from datetime import datetime\ndef f(ctx: RequestContext) -> object:\n    return datetime.now()\n",
            "R03": "def f(ctx: RequestContext) -> None:\n    print('hi')\n",
            "R04": "import uuid\ndef f(ctx: RequestContext) -> str:\n    return str(uuid.uuid4())\n",
            "R05": "def f(ctx: RequestContext) -> None:\n    raise ValueError('no')\n",
            "R06": "import os\ndef f(ctx: RequestContext) -> str:\n    return os.environ['X']\n",
            "R07": "from app.core import db\ndef f(ctx: RequestContext, s: str) -> object:\n    return db.execute(f\"SELECT * FROM t WHERE s = '{s}'\")\n",
            "R08": "import requests\ndef f(ctx: RequestContext) -> object:\n    return requests.get('x')\n",
            "R09": "def f(order_id: str) -> str:\n    return order_id\n",
            "R10": "def f(ctx, n):\n    return n\n",
            "R12": "def f(ctx: RequestContext, o: object, n: int) -> None:\n    o.amount_cents -= n\n",
        }
        for rid, src in cases.items():
            with self.subTest(rid):
                self.assertIn(rid, run(OK_HEADER + src))

    def test_missing_tests_is_r11(self) -> None:
        self.assertIn("R11", run(OK_HEADER + "def f(ctx: RequestContext) -> None:\n    pass\n", with_test=False))

    def test_sql_built_from_constants_is_fine(self) -> None:
        src = OK_HEADER + textwrap.dedent('''
            from app.core import db
            def f(ctx: RequestContext, status: str | None) -> object:
                sql = "SELECT * FROM orders WHERE 1 = 1"
                params: list = []
                if status:
                    sql += " AND status = ?"
                    params.append(status)
                return db.execute(sql, tuple(params))
        ''')
        self.assertEqual(run(src), set())

    def test_sql_tainted_name_is_caught(self) -> None:
        src = OK_HEADER + textwrap.dedent('''
            from app.core import db
            def f(ctx: RequestContext, status: str) -> object:
                sql = "SELECT * FROM orders WHERE status = '" + status + "'"
                return db.execute(sql)
        ''')
        self.assertIn("R07", run(src))

    def test_update_amount_sql_is_r12(self) -> None:
        src = OK_HEADER + "from app.core import db\ndef f(ctx: RequestContext, i: str) -> None:\n    db.execute('UPDATE orders SET amount_cents = 0 WHERE id = ?', (i,))\n"
        self.assertIn("R12", run(src))

    def test_allow_in_core(self) -> None:
        self.assertNotIn("R02", run("from datetime import datetime, timezone\ndef now() -> object:\n    return datetime.now(timezone.utc)\n",
                                    name="app/core/clock.py"))

    def test_non_app_files_ignored(self) -> None:
        self.assertEqual(run("print(1.5)\n", name="scripts/x.py"), set())


if __name__ == "__main__":
    unittest.main()
