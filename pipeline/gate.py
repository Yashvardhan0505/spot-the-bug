"""The quality gate: keeps a wrong answer only if changing exactly one line
fixes it, and no other single line could fix it instead.

    python -m pipeline.gate --runs data/runs/run-1.jsonl --fixer gemini:gemini-3.5-flash-lite --out data/gate

For each candidate in the run logs, in order:

1. Drop it without asking anyone if its code is too long for a round (over
   30 lines) or too short to be a puzzle (under 3 lines of real code), if every model failed its problem (the test itself is usually
   odd), or if a test expects text the prompt never showed (no model could
   have guessed "Found a match!").
2. Find a one-line fix and prove it in the sandbox: with that one line
   replaced, every test must pass. Every small edit of every line is tried
   first (delete it, swap an operator, shift a number by one). If none
   works, the fixer model suggests one, with one retry.
3. Look for a fix on any other line the same way: the small edits, then up to
   five of the fixer's attempts, three times. If one also passes every test, the puzzle has two right answers, so it is
   rejected. This finds most ambiguous puzzles, not provably all of them.

With --edits-only the fixer is asked only in step 3, which saves most of a
free daily limit. A candidate no small edit fixes is then left for a later
run without it.

Every decision becomes one JSON line in OUT/log.jsonl (resumable, like the
run log). Each survivor is written to OUT/snippets/ in the snippet format,
with a drafted task, bug type and explanation for human review (step 3).
"""

import argparse
import ast
import json
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator

from pipeline import problems as problem_sets
from pipeline.generate import CANDIDATE
from pipeline.models import PROVIDERS, load_env
from pipeline.runner import pull_images, run

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "schema" / "snippet.schema.json").read_text(encoding="utf-8"))
BUG_TYPES = SCHEMA["properties"]["secret"]["properties"]["bug_type"]["enum"]
MAX_LINES = SCHEMA["properties"]["public"]["properties"]["code"]["maxItems"]
PREFIX = {"python": "py", "javascript": "js"}
MIN_LINES = 3  # lines with real code on them; below that there is only one line worth clicking
WORKERS = 6  # sandbox runs at the same time
ROUNDS = 3  # how often to ask the fixer for a second fix; one round misses some
SWAPS = {
    "<": ["<=", ">", ">="], "<=": ["<", ">", ">="], ">": [">=", "<", "<="], ">=": [">", "<", "<="],
    "==": ["!="], "!=": ["=="], "===": ["!=="], "!==": ["==="], "+": ["-"], "-": ["+"], "*": ["/"], "/": ["*"],
    "//": ["/"], "+=": ["-="], "-=": ["+="], "and": ["or"], "or": ["and"], "min": ["max"], "max": ["min"],
    "True": ["False"], "False": ["True"], "true": ["false"], "false": ["true"], "break": ["continue"],
}

FIX_PROMPT = """This {language} code is meant to do the task below, but it fails a test.

Task: {task}

Code (numbered):
{numbered}

Tests:
{tests}

Error:
{error}

{ask}"""

FIX_REPLY = """

Reply with only a JSON object, no other text:
{{"line": <line number>, "fixed_line": "<the whole new line, with its indentation>", \
"bug_type": "<one of {bug_types}>", "task": "<the task in one plain sentence, under 150 characters>", \
"explanation": "<two or three plain sentences: what goes wrong, for which input, and why>"}}"""

FIRST_FIX = ("Fix it by replacing exactly one line with one statement (never join statements with ';'). "
             "The fix must be right for every input, not just these tests: never special-case test values.")
STRINGS = re.compile(r"""(['"`])(?:\\.|(?!\1).)*\1""")
# Asks for attempts, not for a yes or no: a model that says "no other fix" is often wrong, and the
# sandbox can test guesses.
OTHER_FIXES = """Replacing line {line} with `{fixed}` fixes it. A player might click another line instead. \
Give your best attempts, up to 5, at fixing it by replacing one OTHER line (never line {line}), each on a \
different line, even if you are not sure they work. Look hard at the return line and at conditions and loops. \
One statement per line. Don't recompute the whole answer in one line.{tried}

Reply with only a JSON object, no other text:
{{"fixes": [{{"line": <line number>, "fixed_line": "<the whole new line, with its indentation>"}}]}}"""


def unguessable_text(problem, prompt):
    """A text one of the problem's Python tests expects that no model could know, e.g. "Found a match!", or
    None. Text in the prompt, or built from words in the test's own input, is fair."""
    for line in problem.tests:
        try:
            test = ast.parse(line).body[0].test
            given = " ".join(ast.unparse(a) for a in test.left.args)
            expected = ast.parse(ast.unparse(test.comparators[0]))
        except (SyntaxError, IndexError, AttributeError):
            continue  # not a plain `assert f(...) == value`
        for node in ast.walk(expected):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value not in prompt:
                if not all(word in given for word in re.findall(r"\w+", node.value)):
                    return node.value
    return None


def drop_reason(record, problem, python_twin, all_failed):
    """Why a candidate is dropped before any fixer is asked, or None."""
    code = [*problem.imports, *record["code"]]
    if len(code) > MAX_LINES:
        return f"too long for a round ({len(code)} lines)"
    if sum(bool(line.strip(" \t{}();")) for line in code) < MIN_LINES:
        return "too short: there is only one line worth clicking"
    if (record["problem"], record["language"]) in all_failed:
        return "every model failed this problem, so its test is suspect"
    if problem.source.startswith("MBPP"):
        text = unguessable_text(python_twin, record["prompt"])
        if text is not None:
            return f"a test expects text the prompt never showed: {text!r}"
    return None


def parse_reply(reply):
    """The JSON object in a reply, or {}."""
    match = re.search(r"\{.*\}", reply or "", re.DOTALL)
    try:
        return json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        return {}


def usable(fix, code):
    """True if fix replaces exactly one line of code with one different statement."""
    if not isinstance(fix, dict) or not isinstance(fix.get("line"), int) or not isinstance(fix.get("fixed_line"), str):
        return False
    if not 1 <= fix["line"] <= len(code) or "\n" in fix["fixed_line"] or fix["fixed_line"] == code[fix["line"] - 1]:
        return False
    # Two statements squeezed onto one line with ';' is not a one-line fix (JavaScript ends lines with
    # one ';', and a for loop has two).
    bare = STRINGS.sub("", fix["fixed_line"]).rstrip().rstrip(";")
    return ";" not in bare or bool(re.match(r"\s*(\}\s*)?for\s*\(", bare))


def judge(record, problem, ask, sandbox=True, edits_only=False):
    """Returns (verdict, details): ("kept", fix), ("rejected", reason), or ("later", None) if edits_only found nothing."""
    fix = small_fix(record, problem, sandbox)
    if fix is None and edits_only:
        return "later", None
    fix = fix or suggested_fix(record, problem, ask, sandbox)
    if fix is None:
        return "rejected", "no one-line fix found that passes every test"
    other = second_fix(record, problem, fix, ask, sandbox)
    if other:
        return "rejected", (f"two right answers: line {fix['line']} `{fix['fixed_line'].strip()}` "
                            f"or line {other['line']} `{other['fixed_line'].strip()}`")
    return "kept", fix


def suggested_fix(record, problem, ask, sandbox):
    """The fixer model's one-line fix if it passes every test, or None after one retry."""
    code, hint = [*problem.imports, *record["code"]], ""
    for _ in range(2):  # the retry is told what was wrong with the first reply
        fix = parse_reply(ask(question(record, problem, FIRST_FIX + hint + FIX_REPLY.format(bug_types=", ".join(BUG_TYPES)))))
        if not usable(fix, code):
            hint = " Your last reply was not a usable one-line fix."
        elif passes(record, problem, fix, sandbox):
            return fix
        else:
            hint = f" Replacing line {fix['line']} with `{fix['fixed_line']}` did not pass the tests."
    return None


def small_edits(line, language):
    """Every small edit of a line: delete it, swap one operator or word, or shift one number by one."""
    indent = line[: len(line) - len(line.lstrip())]
    edits = [indent + "pass" if language == "python" else ""]
    for m in re.finditer(r"===|!==|==|!=|<=|>=|=>|->|//|\*\*|\+\+|--|\+=|-=|<|>|\+|-|\*|/|\b(?:\d+|\w+)\b", line):
        token = m.group(0)
        swaps = [str(int(token) + 1), str(int(token) - 1)] if token.isdecimal() else SWAPS.get(token, [])
        edits += [line[: m.start()] + new + line[m.end():] for new in swaps]
    return [e for e in dict.fromkeys(edits) if e.strip() != line.strip()]


def small_fix(record, problem, sandbox, skip=None):
    """The first small edit, on any line but skip, that makes every test pass; or None."""
    code = [*problem.imports, *record["code"]]
    edits = [{"line": n, "fixed_line": e} for n, line in enumerate(code, 1) if n != skip and line.strip()
             for e in small_edits(line, record["language"])]
    with ThreadPoolExecutor(WORKERS) as pool:
        for start in range(0, len(edits), WORKERS):  # in batches, so a find stops the rest
            batch = edits[start:start + WORKERS]
            for edit, passed in zip(batch, list(pool.map(lambda e: passes(record, problem, e, sandbox, timeout=3), batch))):
                if passed:
                    return edit
    return None


def second_fix(record, problem, fix, ask, sandbox=True):
    """A fix on another line that passes every test too, or None if neither the small edits of every other
    line nor ROUNDS rounds of the fixer's attempts find one."""
    code, tried = [*problem.imports, *record["code"]], []
    edit = small_fix(record, problem, sandbox, skip=fix["line"])
    if edit:
        return edit
    for _ in range(ROUNDS):
        text = OTHER_FIXES.format(line=fix["line"], fixed=fix["fixed_line"], tried="".join(
            f"\nAlready tried, fails: line {t['line']} `{t['fixed_line']}`" for t in tried))
        others = parse_reply(ask(question(record, problem, text))).get("fixes")
        for other in others[:5] if isinstance(others, list) else []:
            if usable(other, code) and other["line"] != fix["line"] and other not in tried:
                if passes(record, problem, other, sandbox):
                    return other
                tried.append(other)
    return None


def question(record, problem, text):
    # MBPP: the first line. HumanEval: the whole stub with its docstring, minus the "reply with code" line.
    prompt = record["prompt"]
    task = prompt.rsplit("\n\n", 1)[0] if problem.source.startswith("HumanEval") else prompt.split("\n")[0]
    return FIX_PROMPT.format(
        language=record["language"].capitalize(), task=task, error=record["output"][-1500:] or "(none)", ask=text,
        numbered="\n".join(f"{i:>2} | {line}" for i, line in enumerate([*problem.imports, *record["code"]], 1)),
        tests="\n".join(problem.tests))


def passes(record, problem, fix, sandbox, timeout=10):
    """True if every test passes once fix replaces its line."""
    code = [*problem.imports, *record["code"]]
    fixed = code[: fix["line"] - 1] + [fix["fixed_line"]] + code[fix["line"]:]
    return run(record["language"], fixed + list(problem.tests), sandbox=sandbox, timeout=timeout)[0] == "pass"


def without_examples(code):
    """The code without the example calls some models add after their functions; they are not part of the answer."""
    while code and re.fullmatch(r"|(print|console\.log)\(.*\);?|(//|#).*", code[-1]):
        code = code[:-1]
    return code


def snippet(record, problem, fix):
    """The survivor in the snippet format; task, bug type and explanation are drafts for step 3."""
    model = re.sub(r"[^a-z0-9]+", "-", record["model"].split(":", 1)[-1].split("/")[-1].lower()).strip("-")
    sid = f"{PREFIX[record['language']]}-{record['problem']}-{model}"
    return {
        "id": sid,
        "public": {"language": record["language"], "task": str(fix.get("task") or record["prompt"].split("\n")[0])[:200],
                   "difficulty": "medium",  # a reviewer sets it in step 3
                   "code": [*problem.imports, *record["code"]]},
        "secret": {
            "faulty_line": fix["line"], "fixed_line": fix["fixed_line"],
            "bug_type": fix.get("bug_type") if fix.get("bug_type") in BUG_TYPES else "logic",
            "explanation": str(fix.get("explanation") or "To be written in review.")[:600],
            "proof_test": list(problem.tests),
            "source": {"problem": problem.source, "license": problem.license, "model": record["model"],
                       "date": record["date"]},
        },
    }


def all_failed_problems(records, at_least=3):
    """(problem, language) pairs that at least 3 models tried and none got right."""
    results = defaultdict(list)
    for r in records:
        results[(r["problem"], r["language"])].append(r["result"] in CANDIDATE)
    return {k for k, v in results.items() if len(v) >= at_least and all(v)}


def gate(records, problems, ask, out, *, sandbox=True, edits_only=False, log=print):
    """Judges every candidate in records not yet in out/log.jsonl. Returns how many are kept in total."""
    out = Path(out)
    (out / "snippets").mkdir(parents=True, exist_ok=True)
    log_path = out / "log.jsonl"
    done = {}
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            done[(d["model"], d["problem"], d["language"])] = d["verdict"]
    by_key = {(p.id, p.language): p for p in problems}
    later_path = out / "later.jsonl"  # candidates an --edits-only run already found no small fix for
    later = set(map(tuple, map(json.loads, later_path.read_text(encoding="utf-8").splitlines()))) if later_path.exists() else set()
    all_failed = all_failed_problems(records)
    validator = Draft202012Validator(SCHEMA)
    kept = sum(v == "kept" for v in done.values())
    with log_path.open("a", encoding="utf-8", newline="\n") as f:
        for r in records:
            key = (r["model"], r["problem"], r["language"])
            if r["result"] not in CANDIDATE or key in done or (edits_only and key in later) or not r["code"]:
                continue
            r = {**r, "code": without_examples(r["code"])}
            problem = by_key[(r["problem"], r["language"])]
            reason = drop_reason(r, problem, by_key[(r["problem"], "python")], all_failed)
            verdict, details = ("rejected", reason) if reason else judge(r, problem, ask, sandbox, edits_only)
            if verdict == "later":
                with later_path.open("a", encoding="utf-8", newline="\n") as g:
                    g.write(json.dumps(key) + "\n")
                continue
            entry = {"model": r["model"], "problem": r["problem"], "language": r["language"], "verdict": verdict,
                     "date": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
            if verdict == "kept":
                s = snippet(r, problem, details)
                errors = [e.message for e in validator.iter_errors(s)]
                if errors:
                    entry.update(verdict="rejected", reason=f"draft snippet is invalid: {errors[0]}")
                else:
                    (out / "snippets" / f"{s['id']}.json").write_text(
                        json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
                    entry.update(snippet=s["id"], line=details["line"], fixed_line=details["fixed_line"])
                    kept += 1
            else:
                entry["reason"] = details
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            f.flush()
            done[key] = entry["verdict"]
            log(f"{entry['verdict']:8} {r['model']} {r['problem']} {r['language']}  "
                f"{entry.get('reason', '')}  ({kept} kept)")
    return kept


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--runs", nargs="+", type=Path, required=True, help="run logs from pipeline.generate")
    p.add_argument("--fixer", required=True, help="provider:model that suggests fixes, e.g. gemini:gemini-3.5-flash-lite")
    p.add_argument("--out", type=Path, required=True, help="folder for log.jsonl and snippets/, e.g. data/gate")
    p.add_argument("--thinking", choices=["low", "high"], help="Gemini thinking level (default: the model's own)")
    p.add_argument("--edits-only", action="store_true", help="judge only candidates a small edit can fix")
    args = p.parse_args(argv)
    load_env()
    provider, _, model = args.fixer.partition(":")
    client = PROVIDERS[provider]()
    client.thinking = args.thinking  # some models think for minutes by default; the sandbox checks every fix
    ask = lambda prompt: client.ask(model, prompt, 0.2)  # noqa: E731
    records = [json.loads(l) for path in args.runs for l in path.read_text(encoding="utf-8").splitlines()]
    pull_images({r["language"] for r in records})
    try:
        kept = gate(records, problem_sets.load(), ask, args.out, edits_only=args.edits_only)
    except RuntimeError as e:  # a rate limit or outage: everything so far is logged, so just run again later
        print(f"stopped: {e}\nrun the same command again later to continue")
        return 1
    print(f"\n{kept} kept; snippets in {args.out / 'snippets'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
