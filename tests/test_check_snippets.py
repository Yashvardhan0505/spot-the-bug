"""The checker must reject every kind of bad snippet, not just pass good ones.

    python -m unittest discover tests
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from check_snippets import SCHEMA, Draft202012Validator, check  # noqa: E402

GOOD = json.loads((ROOT / "snippets" / "py-tail-lines.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))


class CheckTest(unittest.TestCase):
    def problems(self, change, name="py-tail-lines"):
        """Writes GOOD, edited by change, to a temp file and checks it."""
        snippet = copy.deepcopy(GOOD)
        change(snippet)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{name}.json"
            path.write_text(json.dumps(snippet), encoding="utf-8")
            return check(path, VALIDATOR)

    def assertRejected(self, problems, words):
        self.assertTrue(problems, "the checker accepted a bad snippet")
        self.assertIn(words, " ".join(problems))

    def test_good_snippet_passes(self):
        self.assertEqual(self.problems(lambda s: None), [])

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

    def test_runtime_error_is_a_real_bug(self):
        def index_error(s):
            # Right for n <= len(lines); IndexError when n is bigger: a real edge-case bug.
            s["public"]["code"][3] = "    return [lines[i] for i in range(len(lines) - n, len(lines))]"
        self.assertEqual(self.problems(index_error), [])

    def test_hang_counts_as_wrong_not_as_stuck(self):
        def hang(s):
            s["public"]["code"][3] = "    while True: pass"
        problems = self.problems(hang)
        self.assertNotIn("proves no bug", " ".join(problems))
        self.assertNotIn("typo", " ".join(problems))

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
