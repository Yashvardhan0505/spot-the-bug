"""The checker must reject every kind of bad snippet, not just pass good ones.

    python -m unittest discover tests
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_snippets  # noqa: E402
from check_snippets import SCHEMA, Draft202012Validator, check  # noqa: E402


def load(name):
    return json.loads((ROOT / "snippets" / f"{name}.json").read_text(encoding="utf-8"))


GOOD, GOOD_JS = load("py-tail-lines"), load("js-median")
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))


class CheckTest(unittest.TestCase):
    def problems(self, change, name=None, base=GOOD):
        """Writes base, edited by change, to a temp file and checks it."""
        snippet = copy.deepcopy(base)
        change(snippet)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{name or base['id']}.json"
            path.write_text(json.dumps(snippet, ensure_ascii=False), encoding="utf-8")
            return check(path, VALIDATOR)

    def assertRejected(self, problems, words):
        self.assertTrue(problems, "the checker accepted a bad snippet")
        self.assertIn(words, " ".join(problems))

    def test_good_snippet_passes(self):
        self.assertEqual(self.problems(lambda s: None), [])

    def test_ai_written_code_only_runs_in_the_sandbox(self):
        def ai_written(s):
            s["secret"]["source"]["model"] = "groq:allam-2-7b"
        with mock.patch.object(check_snippets, "run", return_value=("pass", "")) as run:
            self.problems(ai_written)
        self.assertTrue(run.call_args_list)
        self.assertTrue(all(c.kwargs["sandbox"] for c in run.call_args_list))

    def test_test_that_passes_on_the_bug_proves_nothing(self):
        def weak_test(s):
            s["secret"]["proof_test"] = ['assert tail("a\\nb\\nc", 2) == ["b", "c"]']
        self.assertRejected(self.problems(weak_test), "proves no bug")

    def test_fix_must_pass(self):
        def bad_fix(s):
            s["secret"]["fixed_line"] = "    return lines[-n:] + []"
        self.assertRejected(self.problems(bad_fix), "still fails with the fix")

    def test_typo_is_not_a_bug(self):
        def typo(s):
            s["public"]["code"][3] = "    return line[-n:]"  # NameError: broken as written
        self.assertRejected(self.problems(typo), "fails with a typo, not a bug")

    def test_typo_is_caught_next_to_accented_text(self):
        # On Windows, error output with an accent used to be unreadable, which hid the typo.
        def typo(s):
            s["public"]["code"][3] = "    return line[-n:]  # café"
        self.assertRejected(self.problems(typo), "fails with a typo, not a bug")

    def test_javascript_typo_is_not_a_bug(self):
        def typo(s):
            s["public"]["code"][2] = "  const sorted = [...value].sort();"  # ReferenceError
        self.assertRejected(self.problems(typo, base=GOOD_JS), "fails with a typo, not a bug")

    def test_runtime_error_is_a_real_bug(self):
        def index_error(s):
            # Right for n <= len(lines); IndexError when n is bigger: a real edge-case bug.
            s["public"]["code"][3] = "    return [lines[i] for i in range(len(lines) - n, len(lines))]"
        self.assertEqual(self.problems(index_error), [])

    def test_hang_counts_as_wrong_not_as_stuck(self):
        def hang(s):
            s["public"]["code"][3] = "    while True: pass"
        with mock.patch.object(check_snippets, "TIMEOUT", 1):  # don't wait the full 10 s
            self.assertEqual(self.problems(hang), [])

    def test_fix_must_change_the_line(self):
        def same(s):
            s["secret"]["fixed_line"] = s["public"]["code"][3]
        self.assertRejected(self.problems(same), "same as the faulty line")

    def test_faulty_line_must_exist(self):
        self.assertRejected(self.problems(lambda s: s["secret"].update(faulty_line=99)), "past the last line")

    def test_id_must_match_file_name(self):
        self.assertRejected(self.problems(lambda s: None, name="py-other"), "does not match the file name")

    def test_id_prefix_matches_language(self):
        def js_id(s):
            s["id"] = "js-tail-lines"
        self.assertRejected(self.problems(js_id, name="js-tail-lines"), "must start with 'py-'")

    def test_schema_rejects_unknown_bug_type(self):
        self.assertRejected(self.problems(lambda s: s["secret"].update(bug_type="typo")), "bug_type")

    def test_schema_keeps_answers_out_of_public(self):
        self.assertRejected(self.problems(lambda s: s["public"].update(faulty_line=4)), "Additional properties")


if __name__ == "__main__":
    unittest.main()
