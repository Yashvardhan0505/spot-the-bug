"""Tests for the quality gate, with fake fixer models. No keys, network or Docker needed.

    python -m unittest discover tests
"""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator  # noqa: E402

from pipeline import gate  # noqa: E402
from pipeline.problems import Problem  # noqa: E402

ADD = Problem(id="t-add", source="MBPP/0", license="original", language="python", entry_point="add",
              prompt="", tests=("assert add(2, 3) == 5", "assert add(-1, 1) == 0"))


def record(code, problem="t-add", model="fake:writer", prompt="Write add.\nassert add(2, 3) == 5"):
    return {"problem": problem, "language": "python", "model": model, "date": "2026-12-21", "prompt": prompt,
            "code": code, "result": "wrong", "output": "AssertionError"}


def fixer(*replies):
    """A fake fixer model that gives these replies in order."""
    replies = list(replies)
    return lambda prompt: json.dumps(replies.pop(0))


FIX = {"line": 3, "fixed_line": "    return a + b", "bug_type": "logic",
       "task": "Add two numbers.", "explanation": "It subtracts instead of adding, so add(2, 3) gives -1."}
ONE_LINE_BUG = ["def add(a, b):", '    """Add two numbers."""', "    return a - b"]


class GateTest(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.out)

    def judge(self, code, *replies, records=None):
        records = records or [record(code)]
        kept = gate.gate(records, [ADD], fixer(*replies), self.out, sandbox=False, log=lambda m: None)
        entries = [json.loads(l) for l in (self.out / "log.jsonl").read_text(encoding="utf-8").splitlines()]
        return kept, entries[-1] if entries else None

    def test_one_line_fix_is_kept_as_a_valid_snippet(self):
        kept, entry = self.judge(ONE_LINE_BUG, FIX, {"line": None})
        self.assertEqual((kept, entry["verdict"], entry["line"]), (1, "kept", 3))
        s = json.loads((self.out / "snippets" / "py-t-add-writer.json").read_text(encoding="utf-8"))
        self.assertEqual(list(Draft202012Validator(gate.SCHEMA).iter_errors(s)), [])
        self.assertEqual(s["secret"]["proof_test"], list(ADD.tests))

    def test_two_lines_that_can_fix_it_is_rejected(self):
        code = ["def add(a, b):", "    c = a - b", "    return c"]
        first = {**FIX, "line": 2, "fixed_line": "    c = a + b"}
        other = {**FIX, "line": 3, "fixed_line": "    return a + b"}
        kept, entry = self.judge(code, first, other)
        self.assertEqual((kept, entry["verdict"]), (0, "rejected"))
        self.assertIn("line 3 can fix it too", entry["reason"])

    def test_a_fix_that_fails_the_tests_gets_one_retry_then_rejects(self):
        wrong = {**FIX, "fixed_line": "    return a * b"}
        kept, entry = self.judge(ONE_LINE_BUG, wrong, wrong)
        self.assertEqual(entry["reason"], "no one-line fix found that passes every test")
        kept, entry = gate.gate([record(ONE_LINE_BUG, model="fake:other")], [ADD], fixer(wrong, FIX, {"line": None}),
                                self.out, sandbox=False, log=lambda m: None), None
        self.assertEqual(kept, 1)  # the retry found it

    def test_unusable_replies_are_rejected_not_crashed(self):
        for reply in ("no json here", {"line": 99, "fixed_line": "x"}, {"line": 3, "fixed_line": "    return a - b"},
                      {"line": 3, "fixed_line": "    c = 1; return a + b"}):  # two statements on one line
            self.assertIsNone(gate.parse_fix(json.dumps(reply), ONE_LINE_BUG))

    def test_text_the_prompt_never_showed_is_dropped_without_asking(self):
        texts = Problem(**{**ADD.__dict__, "tests": ('assert add(1, 1) == "Found a match!"',)})
        kept = gate.gate([record(ONE_LINE_BUG)], [texts], fixer(), self.out, sandbox=False, log=lambda m: None)
        entry = json.loads((self.out / "log.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(kept, 0)
        self.assertIn("Found a match!", entry["reason"])

    def test_a_problem_every_model_failed_is_dropped(self):
        records = [record(ONE_LINE_BUG, model=f"fake:m{i}") for i in range(3)]
        kept, entry = self.judge(ONE_LINE_BUG, records=records)
        self.assertEqual((kept, entry["verdict"]), (0, "rejected"))
        self.assertIn("every model failed", entry["reason"])

    def test_too_long_code_is_dropped(self):
        kept, entry = self.judge(["x = 1"] * 31)
        self.assertIn("too long", entry["reason"])

    def test_resume_skips_what_is_judged(self):
        self.judge(ONE_LINE_BUG, FIX, {"line": None})
        kept, _ = self.judge(ONE_LINE_BUG)  # a fixer with no replies would fail if asked
        self.assertEqual(kept, 1)


if __name__ == "__main__":
    unittest.main()
