import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from apply_review import apply  # noqa: E402

DRAFT = {"id": "py-a", "public": {"language": "python", "task": "draft", "difficulty": "medium", "code": ["x"]},
         "secret": {"bug_type": "logic", "explanation": "draft", "faulty_line": 1}}
APPROVE = {"difficulty": "easy", "bug_type": "edge-case", "task": "Better task", "explanation": "Better words"}


class ApplyReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.drafts, self.out = Path(tmp.name) / "drafts", Path(tmp.name) / "out"
        self.drafts.mkdir()
        self.out.mkdir()
        (self.drafts / "py-a.json").write_text(json.dumps(DRAFT), encoding="utf-8")

    def test_an_approval_uses_the_reviewed_wording_and_keeps_the_proof(self):
        self.assertEqual(apply(self.drafts, {"py-a": APPROVE}, self.out), (["py-a"], []))
        s = json.loads((self.out / "py-a.json").read_text(encoding="utf-8"))
        self.assertEqual((s["public"]["task"], s["public"]["difficulty"]), ("Better task", "easy"))
        self.assertEqual((s["secret"]["bug_type"], s["secret"]["faulty_line"]), ("edge-case", 1))

    def test_the_reviewer_can_write_a_better_fix(self):
        apply(self.drafts, {"py-a": {**APPROVE, "fixed_line": "    return b"}}, self.out)
        s = json.loads(next(self.out.glob("*.json")).read_text(encoding="utf-8"))
        self.assertEqual(s["secret"]["fixed_line"], "    return b")

    def test_a_rejection_removes_a_snippet_approved_earlier(self):
        apply(self.drafts, {"py-a": APPROVE}, self.out)
        self.assertEqual(apply(self.drafts, {"py-a": {"reject": "unfair"}}, self.out), ([], []))
        self.assertEqual(list(self.out.glob("*")), [])

    def test_missing_unknown_and_half_filled_decisions_are_reported(self):
        self.assertEqual(apply(self.drafts, {}, self.out), ([], ["py-a"]))
        with self.assertRaises(SystemExit):
            apply(self.drafts, {"py-typo": {"reject": "x"}}, self.out)
        with self.assertRaises(SystemExit):
            apply(self.drafts, {"py-a": {"difficulty": "easy"}}, self.out)


if __name__ == "__main__":
    unittest.main()
