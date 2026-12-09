"""Tests for the generation pipeline. No API keys or network needed; the
sandbox tests need Docker and are skipped without it (CI has it).

    python -m unittest discover tests
"""

import gzip
import io
import json
import random
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import generate as gen  # noqa: E402
from pipeline import models, problems  # noqa: E402
from pipeline.problems import Problem  # noqa: E402
from pipeline.runner import run  # noqa: E402

HAS_DOCKER = shutil.which("docker") is not None
ALL = problems.load()


def fenced(code, tag="python"):
    return f"Here you go:\n```{tag}\n{code}\n```\n"


ADD = Problem(id="t-add", source="T/1", license="original", language="python", entry_point="add",
              prompt="add two numbers", tests=("assert add(2, 3) == 5", "assert add(-1, 1) == 0"))
ANSWERS = {  # fake models: prompt -> reply
    "fake:right": lambda p: fenced("def add(a, b):\n    return a + b"),
    "fake:wrong": lambda p: fenced("def add(a, b):\n    return a - b"),
    "fake:typo": lambda p: fenced("def add(a, b):\n    return a + c"),
    "fake:chatty": lambda p: "The answer is a + b.",
}


class ProblemsTest(unittest.TestCase):
    def test_counts(self):
        count = lambda s, l: sum(p.id.startswith(s) and p.language == l for p in ALL)  # noqa: E731
        self.assertEqual(count("humaneval-", "python"), 164)
        self.assertEqual(count("mbpp-", "python"), 974)
        self.assertGreater(count("humaneval-", "javascript"), 100)
        self.assertGreater(count("mbpp-", "javascript"), 800)

    def test_ids_are_unique_per_language(self):
        keys = [(p.id, p.language) for p in ALL]
        self.assertEqual(len(keys), len(set(keys)))

    def test_humaneval_runs_check_and_keeps_imports(self):
        p = next(p for p in ALL if p.id == "humaneval-0" and p.language == "python")
        self.assertEqual(p.tests[-1], "check(has_close_elements)")
        self.assertEqual(p.imports, ("from typing import List",))

    def test_tuples_become_arrays_in_javascript(self):
        p = next(p for p in ALL if p.id == "mbpp-2" and p.language == "javascript")
        self.assertEqual(p.tests[1], "assert.deepStrictEqual(similar_elements([3, 4, 5, 6], [5, 7, 4, 10]), [4, 5]);")
        self.assertIn(p.tests[1], p.prompt)  # the example shown is in JavaScript too

    def test_only_plain_checks_are_translated(self):
        cases = problems._assert_cases
        self.assertIsNotNone(cases(["assert f([1, 2]) == {'a': None}"], "f"))
        self.assertIsNone(cases(["assert set(f(1)) == {1}"], "f"))  # not a direct call
        self.assertIsNone(cases(["assert f(1) == {1, 2}"], "f"))  # sets have no JSON form
        self.assertIsNone(cases(["assert abs(f(1) - 2.5) < 1e-6"], "f"))  # not ==
        self.assertIsNone(cases(["assert f(2**60) == 1"], "f"))  # not a literal
        self.assertIsNone(cases(["assert f(18014398509481985) == 1"], "f"))  # past 2**53
        self.assertIsNone(cases(["assert f(-0.0) == 0"], "f"))  # -0 isn't 0 in deepStrictEqual


class ExtractCodeTest(unittest.TestCase):
    def test_takes_the_first_block_in_the_language(self):
        reply = "```bash\npip install x\n```\n```python\ndef f():\n    return 1\n```"
        self.assertEqual(models.extract_code(reply, "python"), ["def f():", "    return 1"])

    def test_untagged_block_counts(self):
        self.assertEqual(models.extract_code("```\nx = 1\n```", "javascript"), ["x = 1"])

    def test_no_block_is_no_answer(self):
        self.assertIsNone(models.extract_code("def f(): return 1", "python"))
        self.assertIsNone(models.extract_code("```js\nlet x\n```", "python"))


class GenerateTest(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp()) / "run.jsonl"
        self.addCleanup(shutil.rmtree, self.out.parent)

    def records(self):
        return [json.loads(l) for l in self.out.read_text(encoding="utf-8").splitlines()]

    def test_logs_every_attempt_with_its_result(self):
        found = gen.generate([ADD], ANSWERS, self.out, sandbox=False, log=lambda m: None)
        results = {r["model"]: r["result"] for r in self.records()}
        self.assertEqual(results, {"fake:right": "pass", "fake:wrong": "wrong",
                                   "fake:typo": "typo", "fake:chatty": "no-code"})
        self.assertEqual(found, 1)  # only the wrong answer is a candidate
        r = next(r for r in self.records() if r["model"] == "fake:wrong")
        self.assertEqual(r["code"], ["def add(a, b):", "    return a - b"])
        self.assertIn("AssertionError", r["output"])

    def test_resume_skips_what_is_logged(self):
        gen.generate([ADD], {"fake:wrong": ANSWERS["fake:wrong"]}, self.out, sandbox=False, log=lambda m: None)
        asked = mock.Mock(side_effect=ANSWERS["fake:wrong"])
        found = gen.generate([ADD], {"fake:wrong": asked}, self.out, sandbox=False, log=lambda m: None)
        asked.assert_not_called()
        self.assertEqual((found, len(self.records())), (1, 1))

    def test_stops_at_target(self):
        many = [Problem(**{**ADD.__dict__, "id": f"t-add-{i}"}) for i in range(5)]
        found = gen.generate(many, {"fake:wrong": ANSWERS["fake:wrong"]}, self.out, target=2,
                             sandbox=False, log=lambda m: None)
        self.assertEqual((found, len(self.records())), (2, 2))

    def test_failing_model_is_dropped_others_go_on(self):
        down = mock.Mock(side_effect=RuntimeError("429 daily limit"))
        many = [Problem(**{**ADD.__dict__, "id": f"t-add-{i}"}) for i in range(5)]
        gen.generate(many, {"fake:down": down, "fake:wrong": ANSWERS["fake:wrong"]}, self.out,
                     sandbox=False, log=lambda m: None)
        self.assertEqual(down.call_count, gen.MAX_FAILURES)
        self.assertEqual(len(self.records()), 5)  # nothing logged for the failures, so a resume retries them

    def test_summary_counts(self):
        gen.generate([ADD], ANSWERS, self.out, sandbox=False, log=lambda m: None)
        table = gen.summary(self.out)
        self.assertIn("| fake:wrong | python | 1 | 0 | 1 | 0 | 0 | 0 | 1 |", table)


class ModelsTest(unittest.TestCase):
    def test_keys_go_in_headers_not_urls(self):
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k1", "GROQ_API_KEY": "k2"}):
            for cls, key in ((models.Gemini, "k1"), (models.Groq, "k2")):
                url, headers, _ = cls().request("m", "hi", 0.5)
                self.assertNotIn(key, url)
                self.assertIn(key, " ".join(headers.values()))

    def test_replies_are_parsed(self):
        self.assertEqual(models.Gemini.reply({"candidates": [{"content": {"parts": [{"text": "a"}, {"text": "b"}]}}]}), "ab")
        self.assertEqual(models.Groq.reply({"choices": [{"message": {"content": "c"}}]}), "c")

    def test_rate_limit_is_waited_out(self):
        limited = urllib.error.HTTPError("u", 429, "slow down", {"Retry-After": "1"}, io.BytesIO(b""))
        self.addCleanup(limited.close)
        ok = {"choices": [{"message": {"content": "done"}}]}
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": "k"}), \
                mock.patch.object(models, "_post", side_effect=[limited, ok]) as post, \
                mock.patch.object(models.time, "sleep") as sleep:
            self.assertEqual(models.Groq().ask("m", "hi", 0.5), "done")
        self.assertEqual(post.call_count, 2)
        sleep.assert_any_call(1.0)

    def test_bad_key_is_not_retried(self):
        forbidden = urllib.error.HTTPError("u", 401, "no", {}, io.BytesIO(b"invalid key"))
        self.addCleanup(forbidden.close)
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": "k"}), \
                mock.patch.object(models, "_post", side_effect=forbidden) as post:
            with self.assertRaises(RuntimeError):
                models.Groq().ask("m", "hi", 0.5)
        self.assertEqual(post.call_count, 1)

    def test_missing_key_says_where_to_put_it(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, r"\.env"):
                models.Groq()


@unittest.skipUnless(HAS_DOCKER, "needs Docker")
class SandboxTest(unittest.TestCase):
    def test_results(self):
        self.assertEqual(run("python", ["assert 1 + 1 == 2"], sandbox=True)[0], "pass")
        self.assertEqual(run("python", ["assert 1 + 1 == 3"], sandbox=True)[0], "wrong")
        self.assertEqual(run("python", ["print(x)"], sandbox=True)[0], "typo")
        self.assertEqual(run("javascript", ["require('node:assert').strictEqual(1, 2)"], sandbox=True)[0], "wrong")
        self.assertEqual(run("python", ["while True: pass"], sandbox=True, timeout=1)[0], "timeout")

    def test_no_network(self):
        code = ["import socket", "socket.create_connection(('1.1.1.1', 53), timeout=3)"]
        result, output = run("python", code, sandbox=True)
        self.assertEqual(result, "wrong")
        self.assertRegex(output, "unreachable|resolution|OSError")

    def test_cannot_write_files(self):
        result, output = run("python", ["open('/work/x', 'w')"], sandbox=True)
        self.assertEqual(result, "wrong")
        self.assertIn("Read-only file system", output)

    def test_reference_solutions_pass_our_tests(self):
        """A correct answer must pass, or every failure would be a false 'bug'."""
        sample = random.Random(7).sample(range(164), 10)
        with gzip.open(ROOT / "problems" / "HumanEval.jsonl.gz", "rt", encoding="utf-8") as f:
            humaneval = [json.loads(l) for l in f]
        by_id = {(p.id, p.language): p for p in ALL}
        for i in sample:
            t = humaneval[i]
            p = by_id[(f"humaneval-{i}", "python")]
            code = (t["prompt"] + t["canonical_solution"]).splitlines()
            self.assertEqual(run("python", code + list(p.tests), sandbox=True)[0], "pass", p.id)
        mbpp = [json.loads(l) for l in (ROOT / "problems" / "mbpp.jsonl").read_text(encoding="utf-8").splitlines()]
        for t in random.Random(7).sample(mbpp, 10):
            p = by_id[(f"mbpp-{t['task_id']}", "python")]
            self.assertEqual(run("python", t["code"].splitlines() + list(p.tests), sandbox=True)[0], "pass", p.id)
        js = {  # hand-written JavaScript answers for translated tests
            "mbpp-2": "function similar_elements(a, b) { return a.filter(x => b.includes(x)).sort((x, y) => x - y); }",
            "humaneval-0": ("function has_close_elements(numbers, threshold) { return numbers.some((a, i) => "
                            "numbers.some((b, j) => i !== j && Math.abs(a - b) < threshold)); }"),
        }
        for pid, code in js.items():
            p = by_id[(pid, "javascript")]
            self.assertEqual(run("javascript", [code, *p.tests], sandbox=True)[0], "pass", pid)


if __name__ == "__main__":
    unittest.main()
