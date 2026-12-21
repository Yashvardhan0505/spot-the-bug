"""Checks snippet files (see docs/DESIGN.md, "What the checker proves").

    python tools/check_snippets.py                       # every file in snippets/
    python tools/check_snippets.py snippets/py-x.json    # just these

For each snippet: it matches the schema, its id matches its file name, the
proof test fails on the code as shown (with a wrong answer or a runtime
error, not a typo), and passes once the faulty line is replaced by the fix.
Exits 1 if any snippet has a problem.
"""

import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.runner import run  # noqa: E402  (one place decides typo vs real bug)

SCHEMA = ROOT / "schema" / "snippet.schema.json"
TIMEOUT = 10  # seconds per run; a hang counts as a failure, never a stuck build
PREFIX = {"python": "py-", "javascript": "js-"}


def last_line(output):
    return output.splitlines()[-1] if output else "(no output)"


def check(path, validator):
    """Returns the problems with one snippet file; an empty list means it is good."""
    try:
        snippet = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return [f"cannot read it as JSON: {e}"]
    errors = sorted(validator.iter_errors(snippet), key=lambda e: list(e.path))
    if errors:
        return [f"{'/'.join(map(str, e.path)) or 'top level'}: {e.message}" for e in errors]

    public, secret = snippet["public"], snippet["secret"]
    language, code, n = public["language"], public["code"], secret["faulty_line"]
    if snippet["id"] != path.stem:
        return [f"id {snippet['id']!r} does not match the file name {path.stem!r}"]
    if not snippet["id"].startswith(PREFIX[language]):
        return [f"id must start with {PREFIX[language]!r} for {language}"]
    if n > len(code):
        return [f"faulty_line {n} is past the last line ({len(code)})"]
    if code[n - 1] == secret["fixed_line"]:
        return ["fixed_line is the same as the faulty line"]

    problems = []
    # AI-written code only ever runs in the Docker sandbox; hand-written snippets may run directly.
    sandbox = secret["source"]["model"] != "hand-written"
    result, output = run(language, code + secret["proof_test"], sandbox=sandbox, timeout=TIMEOUT)
    if result == "pass":
        problems.append("the proof test passes on the code as shown, so it proves no bug")
    elif result == "typo":
        problems.append(f"the code as shown fails with a typo, not a bug: {last_line(output)}")
    fixed = code[: n - 1] + [secret["fixed_line"]] + code[n:]
    result, output = run(language, fixed + secret["proof_test"], sandbox=sandbox, timeout=TIMEOUT)
    if result != "pass":
        problems.append(f"the proof test still fails with the fix: {last_line(output)}")
    return problems


def main(args):
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    paths = [Path(a) for a in args] or sorted((ROOT / "snippets").glob("*.json"))
    if not paths:
        print("no snippets found")
        return 1
    bad = 0
    for path in paths:
        problems = check(path, validator)
        print(f"{'FAIL' if problems else 'ok  '} {path.name}")
        for p in problems:
            print(f"     {p}")
        bad += bool(problems)
    print(f"\n{len(paths) - bad} of {len(paths)} snippets pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
