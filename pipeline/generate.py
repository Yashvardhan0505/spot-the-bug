"""Asks models to solve problems, runs the hidden tests in the sandbox, and
logs every attempt.

    python -m pipeline.generate --models groq:openai/gpt-oss-20b gemini:gemini-3.1-flash-lite \\
        --out data/runs/run-1.jsonl --target 200
    python -m pipeline.generate --summary data/runs/run-1.jsonl

Each attempt becomes one JSON line in --out. Running again with the same
--out skips attempts already logged, so a run stopped by a daily limit just
continues. A wrong answer (a failed test, a runtime error or a timeout) is a
bug candidate for step 2. Typos and replies with no code are logged too, for
the write-up, but they aren't candidates.
"""

import argparse
import json
import random
import sys
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from pipeline import problems as problem_sets
from pipeline.models import PROVIDERS, extract_code, load_env
from pipeline.runner import pull_images, run

CANDIDATE = {"wrong", "timeout"}
RESULTS = ("pass", "wrong", "timeout", "typo", "no-code")
MAX_FAILURES = 3  # a model that fails this many times in a row (usually a daily limit) is dropped


def attempt(problem, model, ask, temperature, sandbox=True):
    """Asks one model one problem and runs the tests on its answer. Returns the log record."""
    reply = ask(problem.prompt)
    code = extract_code(reply, problem.language)
    if code is None:
        result, output = "no-code", ""
    else:
        result, output = run(problem.language, [*problem.imports, *code, *problem.tests], sandbox=sandbox)
    return {
        "problem": problem.id, "source": problem.source, "license": problem.license,
        "language": problem.language, "model": model, "temperature": temperature,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "prompt": problem.prompt, "reply": reply, "code": code,
        "result": result, "output": output[-2000:],
    }


def generate(problems, models, out, *, target=None, temperature=0.7, sandbox=True, log=print):
    """Runs every (problem, model) pair not yet in out, appending one line each.
    models maps a name to a function prompt -> reply. Stops early once out
    holds target candidates. Returns the number of candidates in out."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done, candidates = set(), 0
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done.add((r["model"], r["problem"], r["language"]))
            candidates += r["result"] in CANDIDATE
    lock, stop, errors = threading.Lock(), threading.Event(), []
    if target and candidates >= target:
        stop.set()

    def work(model, ask):
        # One thread per model, so a model that is slow or waiting out a limit never stalls the others.
        nonlocal candidates
        failures = 0
        for problem in problems:
            if stop.is_set():
                return
            if (model, problem.id, problem.language) in done:
                continue
            try:
                record = attempt(problem, model, ask, temperature, sandbox)
            except RuntimeError as e:
                failures += 1
                log(f"{model}: {e}" + (" (dropping this model)" if failures >= MAX_FAILURES else ""))
                if failures >= MAX_FAILURES:
                    return
                continue
            except Exception as e:  # e.g. the sandbox broke: stop everything, the run can be resumed
                errors.append(e)
                stop.set()
                return
            failures = 0
            with lock:
                if stop.is_set():  # the run ended while this answer was coming in
                    return
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                candidates += record["result"] in CANDIDATE
                log(f"{record['result']:8} {model} {problem.id} {problem.language}  ({candidates} candidates)")
                if target and candidates >= target:
                    stop.set()

    with out.open("a", encoding="utf-8", newline="\n") as f:
        # Daemon threads: once the target is reached, don't wait for answers still on their way.
        threads = [threading.Thread(target=work, args=item, daemon=True) for item in models.items()]
        for t in threads:
            t.start()
        while not stop.is_set() and any(t.is_alive() for t in threads):
            stop.wait(0.2)
    if errors:
        raise errors[0]
    log(f"reached {candidates} candidates" if target and candidates >= target
        else "every model is done or failing; run again later to continue")
    return candidates


def summary(path):
    """A table of results per model and language."""
    counts = Counter()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        counts[(r["model"], r["language"], r["result"])] += 1
    groups = sorted({(m, l) for m, l, _ in counts})
    rows = ["| Model | Language | Attempts | " + " | ".join(RESULTS) + " | Candidates |",
            "|---|---|---:|" + "---:|" * len(RESULTS) + "---:|"]
    for m, l in groups:
        n = [counts[(m, l, r)] for r in RESULTS]
        rows.append(f"| {m} | {l} | {sum(n)} | " + " | ".join(map(str, n)) +
                    f" | {sum(counts[(m, l, r)] for r in CANDIDATE)} |")
    return "\n".join(rows)


def model_functions(names, temperature):
    """{"groq:openai/gpt-oss-20b": prompt -> reply}. One client per model: free limits are
    per model, and each model runs in its own thread."""
    functions = {}
    for name in names:
        provider, sep, model = name.partition(":")
        if not sep or provider not in PROVIDERS:
            raise SystemExit(f"{name!r}: write models as provider:model, provider one of {sorted(PROVIDERS)}")
        functions[name] = lambda prompt, c=PROVIDERS[provider](), m=model: c.ask(m, prompt, temperature)
    return functions


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--models", nargs="+", help="provider:model names; list them with python -m pipeline.models")
    p.add_argument("--out", type=Path, help="the run's log file, e.g. data/runs/run-1.jsonl")
    p.add_argument("--target", type=int, help="stop once the log holds this many candidates")
    p.add_argument("--sets", nargs="+", default=["humaneval", "mbpp"], choices=["humaneval", "mbpp"])
    p.add_argument("--languages", nargs="+", default=["python", "javascript"], choices=["python", "javascript"])
    p.add_argument("--temperature", type=float, default=0.7)
    p.add_argument("--seed", type=int, default=1, help="problem order; keep it the same when resuming")
    p.add_argument("--summary", type=Path, metavar="LOG", help="only print the results table of a log")
    args = p.parse_args(argv)
    if args.summary:
        print(summary(args.summary))
        return 0
    if not args.models or not args.out:
        p.error("--models and --out are needed (or --summary LOG)")
    load_env()
    models = model_functions(args.models, args.temperature)
    problems = problem_sets.load(args.sets, args.languages)
    random.Random(args.seed).shuffle(problems)  # mix sets and languages; same order on every resume
    pull_images(args.languages)
    found = generate(problems, models, args.out, target=args.target, temperature=args.temperature)
    print(f"\n{found} candidates in {args.out}\n\n{summary(args.out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
