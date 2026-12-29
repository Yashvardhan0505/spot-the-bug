# What 296 wrong AI answers look like

> **Draft, not published.** The player section waits for real players, and the
> review numbers for the maintainer's own review. `python tools/writeup_numbers.py`
> prints every table here from the logs.

I asked six free AI models to solve small coding problems, ran hidden tests on
their answers, and kept the wrong ones to build a game: find the one faulty
line. 1,342 answers gave 296 wrong ones. Getting from there to a fair puzzle
taught me more than the bugs themselves.

## Wrong code usually looks fine

Of the 296 wrong answers, 270 ran to the end and gave a wrong result. Only 24
crashed and 2 never finished. An error message was the exception: without a
test, nothing would have told you.

A few that made it into the game:

- **JavaScript moved the numbers.** A model counted items in an object and
  printed them "in order". Objects list whole-number keys from small to large,
  not in the order they were added.
- **A placeholder leaked out.** A search for the second smallest number started
  from `Infinity`. For `[2, 2]` it returned `Infinity` as if it were an answer.
- **The check came too early.** Asked for the first item that occurs exactly
  twice, the code returned an item as soon as it had seen it twice. It occurred
  three times.

## A failed test isn't always the model's fault

This surprised me most. The problems come from HumanEval and MBPP, two public
problem sets, and some of their tests disagree with their own tasks:

- a task asks for the "largest negative number", and the test wants the smallest;
- a task says "harmonic sum of n-1", and the test wants the sum up to n;
- a test expects the exact text `Found a match!`, which the task never mentions.

Of the 261 wrong answers I put through the filter, 36 were for problems that
every model failed and 23 expected text nobody could have known. That is 59 of
261, or 23%, dropped because the test itself was suspect. Reading the
survivors found more. Counting failed tests alone would have blamed the models
for all of them.

Part of this was my own mistake: in the first run, my prompts showed only one
of each MBPP problem's tests. The second run shows all of them.

## One bug, one line is rare

The game needs exactly one faulty line. For each wrong answer, a model suggested
a one-line fix and a sandbox ran the tests on it. Then came the opposite
question: can a *different* line fix it too?

| Decision | Wrong answers |
|---|---:|
| No one-line fix found | 110 |
| Only one line to click | 44 |
| Every model failed the problem | 36 |
| One line fixes it, no other fix found | **26** |
| The test expects text nobody could know | 23 |
| Two different lines could fix it | 12 |
| Too long to read in a round | 10 |

Only 26 of 261, one in ten, came through. A first review then rejected half of
those: the tests passed, but the puzzle wasn't fair.

**Asking a model "is there another fix?" didn't work.** It said no to snippets
that had one. Asking it to *try* five fixes, and running them all, worked
better. Trying every small edit of every other line caught one that three
rounds of asking had missed. Models are good at suggesting; something else has
to decide.

## How the models compare

| Model | Answers | Wrong | Broken as written |
|---|---:|---:|---:|
| gemini-3.1-flash-lite | 669 | 106 (16%) | 0 |
| allam-2-7b | 220 | 140 (64%) | 30 |
| gpt-oss-20b | 211 | 15 (7%) | 0 |
| gemma-4-26b-a4b-it | 137 | 17 (12%) | 0 |
| qwen3.8-27b | 100 | 18 (18%) | 0 |
| gemma-4-31b-it | 5 | 0 | 0 |

This is not a ranking. Free limits meant each model got a different number of
problems, not all the same ones, and the wrong answers include the faulty tests
above. The one safe reading is that the smallest model, allam-2-7b, failed far
more often, and was the only one whose code was sometimes broken as written.

## What people miss

*To come, once the game has players: which kinds of bug people find, and which
they walk past.*
