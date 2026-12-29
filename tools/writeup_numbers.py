"""Prints the numbers for the write-up as Markdown, straight from the logs.

    python tools/writeup_numbers.py

Counts every attempt in data/runs/, what the gate decided about each wrong
answer, and the bug types of the approved snippets. Snippets made for the
game are left out: they say nothing about how models fail.
"""

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|---|" + "---:|" * (len(head) - 1),
                      *("| " + " | ".join(map(str, r)) + " |" for r in rows)])


def main():
    attempts = [r for p in sorted((ROOT / "data" / "runs").glob("*.jsonl")) for r in lines(p)]
    by_model = Counter((r["model"], r["result"]) for r in attempts)
    rows = []
    for model in sorted({m for m, _ in by_model}):
        n = sum(v for (m, _), v in by_model.items() if m == model)
        bad = by_model[(model, "wrong")] + by_model[(model, "timeout")]
        rows.append((model.split(":", 1)[1], n, bad, by_model[(model, "typo")], f"{100 * bad / n:.0f}%"))
    print(f"{len(attempts)} attempts\n")
    print(table(["Model", "Attempts", "Wrong answers", "Broken as written", "Share wrong"],
                sorted(rows, key=lambda r: -r[1])))

    decisions = lines(ROOT / "data" / "gate" / "log.jsonl")
    reasons = Counter("one line fixes it, and no other fix found" if d["verdict"] == "kept"
                      else re.sub(r" ?\(.*|:.*", "", d["reason"]) for d in decisions)
    print(f"\n{len(decisions)} wrong answers through the gate\n")
    print(table(["Decision", "Wrong answers"], reasons.most_common()))

    review = json.loads((ROOT / "data" / "review.json").read_text(encoding="utf-8")).values()
    approved = [r for r in review if "reject" not in r]
    print(f"\n{len(approved)} of {len(review)} drafts approved in review\n")
    print(table(["Bug type", "Snippets"], Counter(r["bug_type"] for r in approved).most_common()))


if __name__ == "__main__":
    main()
