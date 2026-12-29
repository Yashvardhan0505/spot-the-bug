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
| `public.difficulty` | `easy`, `medium` or `hard`, set in review |
| `public.code` | The code, one string per line (so line numbers are exact and diffs are readable) |
| `secret.faulty_line` | Line number of the bug, counting from 1 |
| `secret.fixed_line` | The whole line that replaces it, with indentation |
| `secret.bug_type` | One of the six types above |
| `secret.explanation` | Two or three sentences for the player: what is wrong and why |
| `secret.proof_test` | Lines of code run after `public.code`; an assertion fails if the code is wrong |
| `secret.source.problem` | Where the task came from: `hand-written`, or a problem set and its ID (`HumanEval/12`) |
| `secret.source.license` | The problem's license, e.g. `MIT`, so credits are kept |
| `secret.source.model` | The AI model that wrote the code, e.g. `gemini-2.5-flash`, or `hand-written`: made for the game, not a model's answer from the pipeline |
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

The checker runs the hand-written snippets in `snippets/` directly on the
machine. Anything an AI model wrote runs only in the sandbox (below).

## The generation pipeline (step 1)

`python -m pipeline.generate` gives coding problems to AI models, runs the
hidden tests on each answer in a sandbox, and logs every attempt.

**Problems.** HumanEval (164) and MBPP (974), both with tests, credited in
[`problems/CREDITS.md`](../problems/CREDITS.md). Every problem is asked in
Python. It is also asked in JavaScript when its tests are plain input and
output checks: the pipeline turns each `assert f(args) == expected` into
`assert.deepStrictEqual(f(args), expected)`, using only values that mean the
same in both languages (no sets, no integers past 2^53, no -0.0). That covers
1,082 of the 1,138. A few tasks lean on Python behaviour, such as `round()`
rounding halves to even, so a JavaScript answer can fail a test that only
Python's rules pass. Human review (step 3) catches those.

**Models.** Free tiers of Google AI Studio (Gemini and Gemma) and Groq (open
models such as gpt-oss and ALLaM), called over plain HTTPS, and models on
your own computer through Ollama, which have no daily limit. Keys come from
`.env`, which git ignores, and travel in headers, never in URLs. The free
limits are per model and small: Groq allows 100 requests a day per model,
and Gemini's lite models a few hundred. So each model runs in its own thread
and paces itself; a short "slow down" is waited out, while a limit that asks
for more than two minutes is treated as the day's limit and drops that model
until the next run. Thinking models (Gemma) send their reasoning as separate
"thought" parts, which are ignored: only the final answer is graded.

**Prompts.** A problem's prompt shows its tests, all of them for MBPP (as in
the MBPP paper). Showing only one let hidden tests expect exact text, such as
`"Found a match!"`, that no model could guess, which would make an unfair
puzzle.

**Sandbox.** Every answer runs in a fresh Docker container: no network,
read-only files, an unprivileged user, no extra privileges, 256 MB of memory,
64 processes, one CPU, and a 10-second limit. Tests in CI prove each of these
(no network, can't write, a hang is a timeout) and prove that the problem
sets' own reference solutions pass our tests, so a failure means a wrong
answer, not a broken harness.

**Results.** Each attempt ends as one of:

| Result | Means | Candidate? |
|---|---|---|
| `pass` | Every hidden test passed | No |
| `wrong` | A test failed, or a runtime error such as `IndexError` | **Yes** |
| `timeout` | Still running after 10 seconds | **Yes** (a possible `performance` bug) |
| `typo` | Broken as written: a syntax error or an unknown name | No, but logged |
| `no-code` | The reply had no code block | No, but logged |

**The log.** Every attempt, whatever its result, becomes one JSON line in
`data/runs/`: the problem and its license, the model, the date, the prompt,
the full reply, the code, the result and the error output. Running again
with the same log skips what's done, so a run stopped by a daily limit
continues where it stopped. The log is the evidence for the write-up on what
AI code gets wrong, and the input to step 2.

## The quality gate (step 2)

`python -m pipeline.gate` turns wrong answers into draft snippets. A player
gets one click, so a snippet is fair only if one line is wrong and no other
line would do. For each candidate, in order:

1. **Dropped unasked** if:
   - its code is over 30 lines, or has under 3 lines of real code (then there
     is only one line worth clicking);
   - at least three models tried its problem and all failed: the test is
     usually odd (`mbpp-415` wants a pair in one exact order the task never
     asks for);
   - a test expects text no model could know, such as `"Found a match!"`,
     that is neither in the prompt nor built from the test's own input. Run 1
     has these because its MBPP prompts showed only one test.
2. **One line must fix it.** The sandbox first tries every small edit of every
   line: delete it, swap an operator, shift a number by one. That needs no AI
   and finds fixes a model missed. If none passes every test, a model suggests
   a replacement for one line. It gets one retry. Two statements
   joined with `;` don't count as one line.
3. **No other line may fix it.** Two searches, both run in the sandbox:
   - the same small edits, on every other line. This gives the same answer
     every time;
   - the model's own attempts on other lines, up to five, three times over.
     These can find bigger rewrites, but vary from run to run: three rounds
     missed a second fix (`continue` to `pass`) that the small edits catch.

The model only suggests; the sandbox decides. The gate doesn't prove that no
other fix exists, only that these searches found none, and a fix is only as
good as the tests it passes. Human review (step 3) judges both.

Every decision and its reason goes to `data/gate/log.jsonl`; running the same
command again continues where it stopped. Survivors go to
`data/gate/snippets/` in the snippet format, with a drafted task, bug type
and explanation. They are drafts: only step 3 moves one into `snippets/`.

## Review (step 3)

Tests can't judge fairness, so every draft gets a decision in
[`data/review.json`](../data/review.json): approved, with the final task, bug
type, difficulty and explanation, or rejected with the reason.
`python tools/apply_review.py` turns the approved ones into `snippets/`, and
the checker proves them again.

A draft is rejected when:

- the model did what the task said and the test wanted something else
  (`mbpp-443` wants the smallest number for "largest negative number");
- the fixed code still has a bug the tests miss;
- a reader could fairly blame another line, or the fix isn't one they would
  write there.

The review may reword the task so that it says what the tests check. **The
decisions so far are an AI-assisted first pass.** The maintainer's own
review, which can overrule any of them, is still to come.

The problem sets never produce `security` or `performance` bugs, so those
come from examples made for the game. They are marked `hand-written`, are
never shown as a model's answer, and are left out of the numbers on how
models fail.

## The game and its server (steps 4 to 7)

Everything is in `game/`: a React page (`src/`), a Cloudflare Worker with a
D1 (SQLite) database (`worker/`), and the types both share (`shared/api.ts`).
One Worker serves both, so there is one thing to deploy. The game never
calls an AI model.

| Call | Does |
|---|---|
| `POST /api/rounds` | Starts a random or daily round of 10 snippets |
| `POST /api/rounds/<id>/next` | The round and its current question; safe to repeat, so a reload continues |
| `POST /api/rounds/<id>/answer` | Marks a line and bug type, and only then sends the explanation |
| `POST /api/rounds/<id>/name` | Puts a finished round on the leaderboard, once |
| `GET /api/leaderboard`, `GET /api/stats` | The two public tables |

**Answers stay on the server.** Snippets are bundled into the Worker, never
into the page; a question holds only the `public` fields. Tests check the
API's replies, the browser's traffic during a full round, and the built files.

**The server keeps the score and the clock.** The browser sends only a line
and a bug type. A question's clock starts when it is first sent, and a reload
doesn't restart it. Marking an answer is one transaction whose primary key is
(round, question), so two answers at the same moment count once.

**Points.** 100 for the line, up to 50 for speed (gone after 60 seconds) and
50 for the bug type. Without the right line, nothing. There is no time limit,
so people who read slowly or use a screen reader can still finish.

**A mixed round.** At most 3 of the 10 snippets have the same bug type. Most
snippets are `logic` bugs, so without the limit that would nearly always be a
good guess.

**The daily round** is picked from the date (UTC), so it is the same for
everyone, and a database index allows one per player and day.

**What this doesn't stop.** Players have no accounts, only a random id in
their browser. Someone who clears it can play the daily again, and someone
who opens this repository can read the answers. That is fine for a game with
nothing to win. Requests are limited to 120 a minute per address.

**Stats** count only a player's first answer to each snippet, because by the
second time they have seen the solution.

**Accessibility.** Code lines and bug types are plain radio buttons, so
arrow keys, touch and screen readers work without custom code. An automatic
checker (axe) runs on every screen, and on the playing screens in dark mode.
