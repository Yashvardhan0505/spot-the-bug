"""The quality gate: keeps a wrong answer only if changing exactly one line
fixes it, and no other single line could fix it instead.

    python -m pipeline.gate --runs data/runs/run-1.jsonl --fixer gemini:gemini-3.5-flash --out data/gate

For each candidate in the run logs, in order:

1. Drop it without asking anyone if its code is too long for a round (over
   30 lines), if every model failed its problem (the test itself is usually
   odd), or if a test expects text the prompt never showed (no model could
   have guessed "Found a match!").
2. Ask the fixer model for a one-line fix and prove it in the sandbox: with
   that one line replaced, every test must pass. One retry, told why the
   first fix failed.
3. Ask for a fix on any other line. If one also passes every test, the
   puzzle has two right answers, so it is rejected.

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

FIX_PROMPT = """This {language} code is meant to do the task below, but it fails a test.

Task: {task}

Code (numbered):
{numbered}

Tests:
{tests}

Error:
{error}

{ask}

Reply with only a JSON object, no other text:
{{"line": <line number>, "fixed_line": "<the whole new line, with its indentation>", \
"bug_type": "<one of {bug_types}>", "task": "<the task in one plain sentence, under 150 characters>", \
"explanation": "<two or three plain sentences: what goes wrong, for which input, and why>"}}"""

FIRST_FIX = ("Fix it by replacing exactly one line with one statement (never join statements with ';'). "
             "The fix must be right for every input, not just these tests: never special-case test values.")
STRINGS = re.compile(r"""(['"`])(?:\\.|(?!\1).)*\1""")
OTHER_FIX = ("Replacing line {line} with `{fixed}` fixes it. Is there a different one-line fix that "
             "does not touch line {line}? If there is none, reply {{\"line\": null}}.")


def expected_texts(problem):
    """The strings a problem's tests expect, e.g. "Found a match!" (Python tests only)."""
    texts = set()

    def walk(v):
        if isinstance(v, str):
            texts.add(v)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)

    for line in problem.tests:
        try:
            node = ast.parse(line).body[0]
            if isinstance(node, ast.Assert) and isinstance(node.test, ast.Compare):
                walk(ast.literal_eval(node.test.comparators[0]))
        except (SyntaxError, IndexError, ValueError, TypeError):
            pass
    return texts


def drop_reason(record, problem, python_twin, all_failed):
    """Why a candidate is dropped before any fixer is asked, or None."""
    code = [*problem.imports, *record["code"]]
    if len(code) > MAX_LINES:
        return f"too long for a round ({len(code)} lines)"
    if (record["problem"], record["language"]) in all_failed:
        return "every model failed this problem, so its test is suspect"
    if problem.source.startswith("MBPP"):
        unseen = [t for t in expected_texts(python_twin) if t not in record["prompt"]]
        if unseen:
            return f"a test expects text the prompt never showed: {unseen[0]!r}"
    return None


def parse_fix(reply, code):
    """The {"line", "fixed_line", ...} object in a reply, or None if it is not a usable one-line fix."""
    match = re.search(r"\{.*\}", reply or "", re.DOTALL)
    try:
        fix = json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        return None
    if not isinstance(fix, dict) or not isinstance(fix.get("line"), int) or not isinstance(fix.get("fixed_line"), str):
        return None
    if not 1 <= fix["line"] <= len(code) or "\n" in fix["fixed_line"] or fix["fixed_line"] == code[fix["line"] - 1]:
        return None
    # Two statements squeezed onto one line with ';' is not a one-line fix (JavaScript ends lines with
    # one ';', and a for loop has two).
    bare = STRINGS.sub("", fix["fixed_line"]).rstrip().rstrip(";")
    if ";" in bare and not re.match(r"\s*(\}\s*)?for\s*\(", bare):
        return None
    return fix


def try_fix(ask, language, task, code, tests, error, instruction, sandbox):
    """Asks for a one-line fix and runs the tests on it. Returns (fix, passed)."""
    prompt = FIX_PROMPT.format(
        language=language.capitalize(), task=task, error=error[-1500:] or "(none)", ask=instruction,
        numbered="\n".join(f"{i:>2} | {line}" for i, line in enumerate(code, 1)),
        tests="\n".join(tests), bug_types=", ".join(BUG_TYPES))
    fix = parse_fix(ask(prompt), code)
    if fix is None:
        return None, False
    fixed = code[: fix["line"] - 1] + [fix["fixed_line"]] + code[fix["line"]:]
    return fix, run(language, fixed + list(tests), sandbox=sandbox)[0] == "pass"


def judge(record, problem, ask, sandbox=True):
    """Returns (verdict, details): ("kept", fix) or ("rejected", reason)."""
    code, tests, language = [*problem.imports, *record["code"]], list(problem.tests), record["language"]
    # MBPP: the first line. HumanEval: the whole stub with its docstring, minus the "reply with code" line.
    prompt = record["prompt"]
    task = prompt.rsplit("\n\n", 1)[0] if problem.source.startswith("HumanEval") else prompt.split("\n")[0]
    fix, passed = try_fix(ask, language, task, code, tests, record["output"], FIRST_FIX, sandbox)
    if fix and not passed:  # one retry, told the first fix didn't work
        retry = f"{FIRST_FIX} Replacing line {fix['line']} with `{fix['fixed_line']}` did not pass the tests."
        fix, passed = try_fix(ask, language, task, code, tests, record["output"], retry, sandbox)
    if not passed:
        return "rejected", "no one-line fix found that passes every test"
    other, other_passed = try_fix(ask, language, task, code, tests, record["output"],
                                  OTHER_FIX.format(line=fix["line"], fixed=fix["fixed_line"]), sandbox)
    if other_passed and other["line"] != fix["line"]:
        return "rejected", f"line {other['line']} can fix it too, so there are two right answers"
    return "kept", fix


def snippet(record, problem, fix):
    """The survivor in the snippet format; task, bug type and explanation are drafts for step 3."""
    model = re.sub(r"[^a-z0-9]+", "-", record["model"].split(":")[-1].split("/")[-1].lower()).strip("-")
    sid = f"{PREFIX[record['language']]}-{record['problem']}-{model}"
    return {
        "id": sid,
        "public": {"language": record["language"], "task": str(fix.get("task", ""))[:200],
                   "code": [*problem.imports, *record["code"]]},
        "secret": {
            "faulty_line": fix["line"], "fixed_line": fix["fixed_line"],
            "bug_type": fix.get("bug_type") if fix.get("bug_type") in BUG_TYPES else "logic",
            "explanation": str(fix.get("explanation", ""))[:600],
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


def gate(records, problems, ask, out, *, sandbox=True, log=print):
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
    all_failed = all_failed_problems(records)
    validator = Draft202012Validator(SCHEMA)
    kept = sum(v == "kept" for v in done.values())
    with log_path.open("a", encoding="utf-8", newline="\n") as f:
        for r in records:
            key = (r["model"], r["problem"], r["language"])
            if r["result"] not in CANDIDATE or key in done:
                continue
            problem = by_key[(r["problem"], r["language"])]
            reason = drop_reason(r, problem, by_key[(r["problem"], "python")], all_failed)
            verdict, details = ("rejected", reason) if reason else judge(r, problem, ask, sandbox)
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
    p.add_argument("--fixer", required=True, help="provider:model that suggests fixes, e.g. gemini:gemini-3.5-flash")
    p.add_argument("--out", type=Path, required=True, help="folder for log.jsonl and snippets/, e.g. data/gate")
    p.add_argument("--thinking", choices=["low", "high"], help="Gemini thinking level (default: the model's own)")
    args = p.parse_args(argv)
    load_env()
    provider, _, model = args.fixer.partition(":")
    client = PROVIDERS[provider]()
    client.thinking = args.thinking  # some models think for minutes by default; the sandbox checks every fix
    ask = lambda prompt: client.ask(model, prompt, 0.2)  # noqa: E731
    records = [json.loads(l) for path in args.runs for l in path.read_text(encoding="utf-8").splitlines()]
    pull_images({r["language"] for r in records})
    try:
        kept = gate(records, problem_sets.load(), ask, args.out)
    except RuntimeError as e:  # a rate limit or outage: everything so far is logged, so just run again later
        print(f"stopped: {e}\nrun the same command again later to continue")
        return 1
    print(f"\n{kept} kept; snippets in {args.out / 'snippets'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
