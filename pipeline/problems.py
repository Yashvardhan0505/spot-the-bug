"""Loads the coding problems the models are asked to solve.

Every problem comes in Python, and in JavaScript when its tests are plain
input/output checks that can be translated: `assert f(1, [2]) == "x"`
becomes `assert.deepStrictEqual(f(1, [2]), "x")`. Each problem carries the
prompt the model sees and the hidden test lines run after its answer.
"""

import ast
import gzip
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "problems"
REPLY_FORMAT = "Reply with the complete code in one {fence} code block and nothing else: no explanation, no tests, no example calls."


@dataclass(frozen=True)
class Problem:
    id: str  # e.g. "humaneval-12" or "mbpp-11"
    source: str  # the original's own id, e.g. "HumanEval/12"
    license: str
    language: str  # "python" or "javascript"
    entry_point: str  # the function the tests call
    prompt: str  # what the model is asked
    tests: tuple[str, ...]  # lines run after the model's code
    imports: tuple[str, ...] = ()  # lines put before the model's code, e.g. "from typing import List"


def load(sets=("humaneval", "mbpp"), languages=("python", "javascript")):
    """Returns every problem from the given sets, in the given languages."""
    problems = []
    for name in sets:
        for raw in {"humaneval": _humaneval, "mbpp": _mbpp}[name]():
            problems += [p for p in raw if p.language in languages]
    return problems


def _humaneval():
    with gzip.open(DIR / "HumanEval.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            t = json.loads(line)
            number = t["task_id"].split("/")[1]
            name = t["entry_point"]
            common = dict(id=f"humaneval-{number}", source=t["task_id"], license="MIT", entry_point=name)
            imports = tuple(l for l in t["prompt"].splitlines() if l.startswith(("import ", "from ")))
            python = Problem(
                **common, language="python", imports=imports,
                prompt=f"Complete this Python function.\n\n{t['prompt'].strip()}\n\n{REPLY_FORMAT.format(fence='python')}",
                tests=tuple(t["test"].splitlines()) + (f"check({name})",))
            out = [python]
            cases = _humaneval_cases(t["test"])
            if cases is not None:
                out.append(Problem(
                    **common, language="javascript",
                    prompt=(f"Write a JavaScript function named `{name}` for the task below. It is described as a "
                            f"Python stub; keep the same name and the same parameters in the same order. Use plain "
                            f"JavaScript (Node.js) with no imports or exports.\n\n{t['prompt'].strip()}\n\n"
                            f"{REPLY_FORMAT.format(fence='javascript')}"),
                    tests=_js_tests(name, cases)))
            yield out


def _mbpp():
    with open(DIR / "mbpp.jsonl", encoding="utf-8") as f:
        for line in f:
            t = json.loads(line)
            tests = t["test_list"]
            name = _called_name(tests[0])
            if name is None:
                continue
            common = dict(id=f"mbpp-{t['task_id']}", source=f"MBPP/{t['task_id']}", license="Apache-2.0", entry_point=name)
            python = Problem(
                **common, language="python",
                # All tests are shown (as in the MBPP paper): a hidden one may expect exact text, such as
                # "Found a match!", that no model could guess.
                prompt=(f"{t['text']}\nWrite it as a Python function named `{name}`. It must pass these tests:\n"
                        + "\n".join(tests) + f"\n\n{REPLY_FORMAT.format(fence='python')}"),
                tests=tuple(t["test_setup_code"].splitlines()) + tuple(tests))
            out = [python]
            cases = None if t["test_setup_code"].strip() else _assert_cases(tests, name)
            if cases is not None:
                js_tests = _js_tests(name, cases)
                out.append(Problem(
                    **common, language="javascript",
                    prompt=(f"{re.sub(r'(?i)( in)? python\b', '', t['text'])}\nWrite it as a JavaScript function named `{name}`, in plain JavaScript "
                            f"(Node.js) with no imports or exports. Lists and tuples are arrays. It must pass these "
                            f"tests:\n" + "\n".join(js_tests[1:]) + f"\n\n{REPLY_FORMAT.format(fence='javascript')}"),
                    tests=js_tests))
            yield out


def _called_name(assert_line):
    """The function an MBPP test calls: `assert f(1) == 2` -> "f"."""
    try:
        node = ast.parse(assert_line).body[0]
    except SyntaxError:
        return None
    if isinstance(node, ast.Assert) and isinstance(node.test, ast.Compare):
        call = node.test.left
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
            return call.func.id
    return None


def _humaneval_cases(test_code):
    """The (args, expected) pairs of a HumanEval check(candidate), or None if
    any statement in it is more than `assert candidate(...) == literal`."""
    tree = ast.parse(test_code)
    checks = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "check"]
    if len(checks) != 1:
        return None
    body = [s for s in checks[0].body if not _is_noop(s)]
    return _cases(body, "candidate")


def _assert_cases(lines, name):
    try:
        body = [ast.parse(l).body[0] for l in lines]
    except (SyntaxError, IndexError):
        return None
    return _cases(body, name)


def _is_noop(statement):
    """`assert True, "..."` lines and bare strings, which some checks contain."""
    if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
        return True
    return isinstance(statement, ast.Assert) and isinstance(statement.test, ast.Constant) and statement.test.value is True


def _cases(statements, name):
    cases = []
    for s in statements:
        if not (isinstance(s, ast.Assert) and isinstance(s.test, ast.Compare)
                and len(s.test.ops) == 1 and isinstance(s.test.ops[0], ast.Eq)):
            return None
        call, expected = s.test.left, s.test.comparators[0]
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == name
                and not call.keywords):
            return None
        try:
            args = [ast.literal_eval(a) for a in call.args]
            value = ast.literal_eval(expected)
        except (ValueError, SyntaxError, TypeError):
            return None
        if not all(_plain(v) for v in args + [value]):
            return None
        cases.append((args, value))
    return cases or None


def _plain(v):
    """True if v means the same thing as JSON in JavaScript."""
    if v is None or isinstance(v, (bool, str)):
        return True
    if isinstance(v, int):
        return abs(v) <= 2**53  # JavaScript numbers are exact only up to here
    if isinstance(v, float):
        return math.isfinite(v) and v != 0.0 or v == 0.0 and math.copysign(1, v) > 0  # no -0.0
    if isinstance(v, (list, tuple)):
        return all(_plain(x) for x in v)
    if isinstance(v, dict):
        return all(isinstance(k, str) for k in v) and all(_plain(x) for x in v.values())
    return False  # sets, bytes, complex: no JSON equivalent


def _js_tests(name, cases):
    def js(v):
        return json.dumps(v, ensure_ascii=False)
    return ('const assert = require("node:assert");',) + tuple(
        f"assert.deepStrictEqual({name}({', '.join(js(a) for a in args)}), {js(expected)});" for args, expected in cases)
