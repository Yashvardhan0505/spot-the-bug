# Spot the Bug: design

A web game: the player sees a short piece of AI-written code with one hidden
bug, clicks the faulty line and names the kind of bug. Behind the game is a
pipeline that asks AI models to solve small coding problems, runs hidden
tests on their answers and keeps the wrong answers as bug candidates.

## Goals

- Every bug is **proven**: a test fails on the code as shown and passes once
  the faulty line is replaced by the fix. No snippet relies on opinion.
- Every snippet has **exactly one faulty line**, so "click the bug" has one
  right answer.
- The answers **never reach the browser**: the server sends only the code.
- Every candidate the pipeline makes, kept or rejected, is **logged**, so the
  write-up on how AI code fails can cite real numbers.

## Bug types

A player picks one of these after clicking a line. Each snippet has exactly
one.

| Type | Means | Example |
|---|---|---|
| `off-by-one` | A count, index or range is one too high or too low | `range(len(xs) - 1)` skips the last item |
| `edge-case` | Correct for normal input, wrong for empty, zero, negative, single-item or boundary input | `xs[-n:]` returns the whole list when `n` is 0 |
| `logic` | The condition or calculation itself is wrong for normal input | `and` where the rule needs `or` |
| `wrong-api` | A library function is used as if it did something it doesn't | JavaScript's `sort()` sorts numbers as text |
| `security` | Input can make the code do something unsafe: escape a folder, inject a query, bypass a check | A path check with `startsWith` that lets `../` through |
| `performance` | Correct results, but far too slow for realistic input | A list lookup inside a loop where a set was needed |

When a bug fits two types, pick the one a reviewer would name first. If
reviewers would disagree, the snippet is too ambiguous for the game.

A `performance` bug is proven with a time limit and a big margin: the proof
test uses an input where the fix takes well under a second and the bug
takes far longer, so the test never fails by chance on a slow machine.

## Snippet format

One JSON file per snippet in `snippets/`, checked against
[`schema/snippet.schema.json`](../schema/snippet.schema.json). Each file has
two parts:

- **`public`**: what the browser may see: the language, a one-line task
  description and the code.
- **`secret`**: what only the server knows: which line is wrong, the fixed
  line, the bug type, the explanation, the proof test, and where the
  snippet came from.

The split is in the file itself, so the server can only ever send
`public`. Leaking an answer would take deliberate code, not a mistake.

| Field | Meaning |
|---|---|
| `id` | Same as the file name, e.g. `py-chunk-list` |
| `public.language` | `python` or `javascript` |
| `public.task` | What the code is meant to do, in one sentence |
| `public.code` | The code, one string per line (so line numbers are exact and diffs are readable) |
| `secret.faulty_line` | Line number of the bug, counting from 1 |
| `secret.fixed_line` | The whole line that replaces it, with indentation |
| `secret.bug_type` | One of the six types above |
| `secret.explanation` | Two or three sentences for the player: what is wrong and why |
| `secret.proof_test` | Lines of code run after `public.code`; an assertion fails if the code is wrong |
| `secret.source.problem` | Where the task came from: `hand-written`, or a problem set and its ID (`HumanEval/12`) |
| `secret.source.license` | The problem's license, e.g. `MIT`, so credits are kept |
| `secret.source.model` | The AI model that wrote the code, e.g. `gemini-2.5-flash`, or `hand-written` |
| `secret.source.date` | When the code was written or generated, `YYYY-MM-DD` |

## What the checker proves

`tools/check_snippets.py` runs on every push, for every snippet:

1. The file matches the schema, and its `id` matches its file name.
2. `faulty_line` exists, and `fixed_line` really changes it.
3. The code as shown **fails** its proof test: a wrong answer, a runtime
   error such as an `IndexError` on an empty list, or running out of time.
   Code that is broken as written doesn't count: a syntax error, or a name
   that doesn't exist (`NameError`, JavaScript's `ReferenceError`), is a typo,
   not a bug worth finding.
4. The code with the faulty line replaced by `fixed_line` **passes** it.

Steps 3 and 4 together prove the bug is real and that changing this line
fixes it. They don't prove that no other single-line change would also work:
in `py-tail-lines`, changing line 3 to
`lines = text.splitlines() if n else []` passes the test too. Whether the
marked line is the one a reader would blame is judged in human review
(step 3), which rejects snippets where it isn't clear.

Each run has a time limit, so a snippet that hangs is a failure, not a stuck
build.

shortcut: snippets run directly on the machine, with only a time limit;
that is fine for hand-written ones, but AI-written code must run in a
container with no network before the pipeline (step 1) runs any.

## Not in step 0

The generation pipeline (step 1), the automatic quality gate (step 2), the
game (step 4) and the server (step 5) come later. The format above is what
they all share.
