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
NO_OTHERS = [{"fixes": []}] * gate.ROUNDS
ONE_LINE_BUG = ["def add(a, b):", '    """Add two numbers."""', "    return a * a"]  # no small edit fixes it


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
        kept, entry = self.judge(ONE_LINE_BUG, FIX, *NO_OTHERS)
        self.assertEqual((kept, entry["verdict"], entry["line"]), (1, "kept", 3))
        s = json.loads((self.out / "snippets" / "py-t-add-writer.json").read_text(encoding="utf-8"))
        self.assertEqual(list(Draft202012Validator(gate.SCHEMA).iter_errors(s)), [])
        self.assertEqual(s["secret"]["proof_test"], list(ADD.tests))

    def test_two_lines_that_can_fix_it_is_rejected(self):
        code = ["def add(a, b):", "    c = a * a", "    return c"]
        first = {**FIX, "line": 2, "fixed_line": "    c = a + b"}
        other = {**FIX, "line": 3, "fixed_line": "    return a + b"}
        no_good = {"line": 1, "fixed_line": "def add(b, a):"}  # every attempt is tried, not just the first
        kept, entry = self.judge(code, first, {"fixes": [no_good]}, {"fixes": [no_good, other]})  # found in round 2
        self.assertEqual((kept, entry["verdict"]), (0, "rejected"))
        self.assertIn("or line 3 `return a + b`", entry["reason"])

    def test_a_fix_that_fails_the_tests_gets_one_retry_then_rejects(self):
        wrong = {**FIX, "fixed_line": "    return a * b"}
        kept, entry = self.judge(ONE_LINE_BUG, wrong, wrong)
        self.assertEqual(entry["reason"], "no one-line fix found that passes every test")
        kept, entry = gate.gate([record(ONE_LINE_BUG, model="fake:other")], [ADD], fixer(wrong, FIX, *NO_OTHERS),
                                self.out, sandbox=False, log=lambda m: None), None
        self.assertEqual(kept, 1)  # the retry found it

    def test_an_unusable_first_reply_gets_the_retry_too(self):
        joined = {**FIX, "fixed_line": "    c = 1; return a + b"}
        kept, _ = self.judge(ONE_LINE_BUG, joined, FIX, *NO_OTHERS)
        self.assertEqual(kept, 1)

    def test_unusable_replies_are_rejected_not_crashed(self):
        for reply in ("no json here", {"line": 99, "fixed_line": "x"}, {"line": 3, "fixed_line": "    return a * a"},
                      {"line": 3, "fixed_line": "    c = 1; return a + b"}):  # two statements on one line
            self.assertFalse(gate.usable(gate.parse_reply(json.dumps(reply)), ONE_LINE_BUG))
        self.assertTrue(gate.usable(FIX, ONE_LINE_BUG))

    def test_text_the_prompt_never_showed_is_dropped_without_asking(self):
        texts = Problem(**{**ADD.__dict__, "tests": ('assert add(1, 1) == "Found a match!"',)})
        kept = gate.gate([record(ONE_LINE_BUG)], [texts], fixer(), self.out, sandbox=False, log=lambda m: None)
        entry = json.loads((self.out / "log.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(kept, 0)
        self.assertIn("Found a match!", entry["reason"])

    def test_text_built_from_the_input_is_fair(self):
        def text(test):
            return gate.unguessable_text(Problem(**{**ADD.__dict__, "tests": (test,)}), "a prompt")
        self.assertIsNone(text('assert f(["We", "are"], "Developers") == ("We", "are", "Developers")'))
        self.assertIsNone(text('assert f("told me about this ok", 4) == "me about ok"'))
        self.assertEqual(text('assert f("abc") == "None"'), "None")
        self.assertEqual(text('assert f(5, 7, 9) == ("no real solution", -131)'), "no real solution")

    def test_a_problem_every_model_failed_is_dropped(self):
        records = [record(ONE_LINE_BUG, model=f"fake:m{i}") for i in range(3)]
        kept, entry = self.judge(ONE_LINE_BUG, records=records)
        self.assertEqual((kept, entry["verdict"]), (0, "rejected"))
        self.assertIn("every model failed", entry["reason"])

    def test_too_long_code_is_dropped(self):
        kept, entry = self.judge(["x = 1"] * 31)
        self.assertIn("too long", entry["reason"])

    def test_small_edits(self):
        self.assertEqual(gate.small_edits("    if n <= 10:", "python"),
                         ["    pass", "    if n < 10:", "    if n > 10:", "    if n >= 10:", "    if n <= 11:", "    if n <= 9:"])
        self.assertIn("", gate.small_edits("  x -= 1;", "javascript"))
        self.assertIn("  x += 1;", gate.small_edits("  x -= 1;", "javascript"))

    def test_a_small_edit_is_found_without_asking_for_a_fix(self):
        kept, entry = self.judge(["def add(a, b):", "    c = b", "    return a - c"], *NO_OTHERS)
        self.assertEqual((kept, entry["line"], entry["fixed_line"]), (1, 3, "    return a + c"))
        s = json.loads(next((self.out / "snippets").glob("*.json")).read_text(encoding="utf-8"))
        self.assertEqual(list(Draft202012Validator(gate.SCHEMA).iter_errors(s)), [])

    def test_small_edits_on_two_lines_are_two_right_answers(self):
        kept, entry = self.judge(["def add(a, b):", "    b = -b", "    return a + b"])  # asking would crash
        self.assertEqual(kept, 0)
        self.assertIn("or line 3 `return a - b`", entry["reason"])

    def test_edits_only_leaves_the_rest_for_later(self):
        kept = gate.gate([record(ONE_LINE_BUG)], [ADD], fixer(), self.out, sandbox=False, edits_only=True, log=lambda m: None)
        self.assertEqual((kept, (self.out / "log.jsonl").read_text(encoding="utf-8")), (0, ""))
        self.assertEqual((self.out / "later.jsonl").read_text(encoding="utf-8").count("t-add"), 1)
        kept, _ = self.judge(ONE_LINE_BUG, FIX, *NO_OTHERS)  # a normal run still judges it
        self.assertEqual(kept, 1)

    def test_example_calls_after_the_functions_are_removed(self):
        code = ["def f(x):", "    print(x)", "", "# Test", "print(f(1))"]
        self.assertEqual(gate.without_examples(code), code[:2])
        self.assertEqual(gate.without_examples(["function f() {", "}", "console.log(f(1));"]), ["function f() {", "}"])

    def test_code_with_one_real_line_is_dropped_in_both_languages(self):
        for code in (["def add(a, b):", "    return a - b"], ["function add(a, b) {", "  return a - b;", "}"]):
            self.assertIn("too short", gate.drop_reason(record(code), ADD, ADD, set()))

    def test_resume_skips_what_is_judged(self):
        self.judge(ONE_LINE_BUG, FIX, *NO_OTHERS)
        kept, _ = self.judge(ONE_LINE_BUG)  # a fixer with no replies would fail if asked
        self.assertEqual(kept, 1)


if __name__ == "__main__":
    unittest.main()
