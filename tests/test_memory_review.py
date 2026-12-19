import subprocess
import tempfile
import unittest
from pathlib import Path

from samepage import memory, review, rules
from samepage.cli import main
from samepage.meko import FakeMeko

ROOT = Path(__file__).resolve().parent.parent
_, RULES = rules.load()


class MemoryTest(unittest.TestCase):
    def test_seed_uploads_adrs_and_promotes_rules(self) -> None:
        m = FakeMeko()
        m.start("seed", datapack="ledgerly-team")
        out = memory.seed(m, RULES, ROOT / "datapack" / "adr")
        self.assertEqual(len(out["knowledge_files"]), 5)
        self.assertEqual(len(out["rule_memories"]), 12)  # index + 11 accepted rules; R12 is learned, not seeded
        self.assertFalse(any("[R12]" in mm["memory"] for mm in m.memories))
        self.assertIn("memory_promote", [c[0] for c in m.calls])

    def test_decide_saves_memory_and_trace(self) -> None:
        m = FakeMeko()
        m.start("session", datapack="ledgerly-team")
        out = memory.decide(m, "Money movements are ledger entries.", because="audit trail",
                            said_by="Priya", agent="claude-code", rule_id="R12")
        self.assertTrue(out["memory_id"])
        turn = m.conversations[m.conversation_id]["turns"][0]
        self.assertIn("Priya", turn["reasoning"])
        self.assertEqual(m.memories[0]["metadata"]["taught_by"], "claude-code")

    def test_recall_returns_decision_from_other_agent(self) -> None:
        m = FakeMeko()
        m.start("a", datapack="ledgerly-team")
        memory.decide(m, "refunds are ledger entries, never mutate amount_cents", because="audit",
                      said_by="Priya", agent="claude-code", rule_id="R12")
        hits = memory.recall(m, "partial refunds")
        self.assertEqual(hits[0]["kind"], "decision")
        self.assertEqual(hits[0]["taught_by"], "claude-code")


class ReviewTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(self.dir)], check=True)
        (self.dir / "app" / "services").mkdir(parents=True)
        (self.dir / "tests").mkdir()
        (self.dir / "app" / "services" / "refunds.py").write_text(
            "def refund(order) -> None:\n    order.amount_cents -= 100\n")

    def test_review_cites_memory_and_records_trace(self) -> None:
        m = FakeMeko()
        m.start("review", datapack="ledgerly-team")
        memory.decide(m, "R12 Money moves are ledger entries: never mutate amount_cents", because="audit",
                      said_by="Priya", agent="claude-code", rule_id="R12")
        rv = review.review(self.dir, RULES, m)
        ids = {f.rule.id for f in rv.findings}
        self.assertTrue({"R09", "R10", "R11", "R12"} <= ids, ids)
        r12 = next(f for f in rv.findings if f.rule.id == "R12")
        self.assertEqual(r12.citations[0]["taught_by"], "claude-code")
        self.assertEqual(rv.trace["verdict"], "request_changes")
        md = rv.markdown()
        self.assertIn("R12", md)
        self.assertIn("Memory used", md)
        self.assertIn("Decision trace", md)

    def test_offline_review(self) -> None:
        rv = review.review(self.dir, RULES, None)
        self.assertFalse(rv.ok)
        self.assertIn("Offline review", rv.markdown())

    def test_cli_review_offline_strict_exit_code(self) -> None:
        self.assertEqual(main(["review", "--root", str(self.dir), "--offline", "--strict"]), 1)
        self.assertEqual(main(["review", "--root", str(self.dir), "--offline"]), 0)


if __name__ == "__main__":
    unittest.main()
