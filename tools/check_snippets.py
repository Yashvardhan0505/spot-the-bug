"""Checks snippet files (see docs/DESIGN.md, "What the checker proves").

    python tools/check_snippets.py                       # every file in snippets/
    python tools/check_snippets.py snippets/py-x.json    # just these

For each snippet: it matches the schema, its id matches its file name, the
proof test fails on the code as shown (with a wrong answer or a runtime
error, not a typo), and passes once the faulty line is replaced by the fix.
Exits 1 if any snippet has a problem.
"""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema" / "snippet.schema.json"
TIMEOUT = 10  # seconds per run; a hang counts as a failure, never a stuck build
RUNNERS = {  # language -> (command, file extension)
    # -I ignores the user's Python setup; -X utf8 makes errors UTF-8 on Windows
    # too, or an accented character would hide which error it was.
    "python": ([sys.executable, "-I", "-X", "utf8"], ".py"),
    # .cjs is always CommonJS (require works), whatever package.json is above.
    "javascript": (["node"], ".cjs"),
}
PREFIX = {"python": "py-", "javascript": "js-"}


# Errors that mean the code is broken as written (a typo, a name that
# doesn't exist), not that it gives a wrong answer. Any other error, such as
# IndexError on an empty list, is a real bug the player can find.
TYPO = re.compile(r"^(SyntaxError|IndentationError|TabError|NameError|ReferenceError)\b", re.MULTILINE)


def run(language, lines):
    """Runs lines as one program. Returns "pass", "crash" (a typo-like error,
    see TYPO) or "wrong" (any other failure, including a timeout), and the
    program's error output."""
    command, ext = RUNNERS[language]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"snippet{ext}"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        # shortcut: no sandbox, only a time limit; fine for hand-written
        # snippets, but AI-written code must run in a container with no
        # network before the pipeline (step 1) uses this.
        try:
            # stdin closed: code that reads input gets nothing, instead of waiting for a keyboard.
            done = subprocess.run(command + [str(path)], cwd=tmp, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            return "wrong", f"timed out after {TIMEOUT} s"
    output = (done.stderr or done.stdout).strip()
    if done.returncode == 0:
        return "pass", output
    return ("crash" if TYPO.search(output) else "wrong"), output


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
    result, output = run(language, code + secret["proof_test"])
    if result == "pass":
        problems.append("the proof test passes on the code as shown, so it proves no bug")
    elif result == "crash":
        problems.append(f"the code as shown fails with a typo, not a bug: {last_line(output)}")
    fixed = code[: n - 1] + [secret["fixed_line"]] + code[n:]
    result, output = run(language, fixed + secret["proof_test"])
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
