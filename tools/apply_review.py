"""Turns reviewed drafts into game snippets.

    python tools/apply_review.py

data/review.json holds one decision per draft in data/gate/snippets/: either
{"reject": "why"} or the approved wording {"difficulty", "bug_type", "task",
"explanation"}, plus "fixed_line" if the reviewer writes a better fix. Approved drafts are written to snippets/; a rejected one is
removed from there. Exits 1 if a draft has no decision yet, and lists it.
Then run tools/check_snippets.py: an approval never skips the proof.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = {"difficulty", "bug_type", "task", "explanation"}


def apply(drafts, decisions, out):
    """Writes approved drafts to out. Returns (approved ids, ids with no decision)."""
    approved, undecided = [], []
    known = {p.stem for p in drafts.glob("*.json")}
    unknown = sorted(set(decisions) - known)
    if unknown:
        raise SystemExit(f"decisions for drafts that don't exist: {', '.join(unknown)}")
    for path in sorted(drafts.glob("*.json")):
        decision, target = decisions.get(path.stem), out / path.name
        if decision is None:
            undecided.append(path.stem)
        elif "reject" in decision:
            target.unlink(missing_ok=True)
        elif set(decision) - {"fixed_line"} != FIELDS:
            raise SystemExit(f"{path.stem}: an approval needs exactly {', '.join(sorted(FIELDS))}")
        else:
            s = json.loads(path.read_text(encoding="utf-8"))
            s["public"].update(task=decision["task"], difficulty=decision["difficulty"])
            s["secret"].update(bug_type=decision["bug_type"], explanation=decision["explanation"])
            if "fixed_line" in decision:
                s["secret"]["fixed_line"] = decision["fixed_line"]
            target.write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            approved.append(path.stem)
    return approved, undecided


def main():
    decisions = json.loads((ROOT / "data" / "review.json").read_text(encoding="utf-8"))
    approved, undecided = apply(ROOT / "data" / "gate" / "snippets", decisions, ROOT / "snippets")
    print(f"{len(approved)} approved, {len(decisions) - len(approved)} rejected, {len(undecided)} still to review")
    for name in undecided:
        print(f"  {name}")
    return 1 if undecided else 0


if __name__ == "__main__":
    sys.exit(main())
