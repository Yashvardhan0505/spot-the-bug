# What 714 wrong AI answers look like

> **Draft, not published.** The player section waits for real players, and the
> review numbers for the maintainer's own review. `python tools/writeup_numbers.py`
> prints every table here from the logs.

I asked seven AI models to solve small coding problems, ran hidden tests on
their answers, and kept the wrong ones to build a game: find the one faulty
line. Six were free online and one ran on my own computer. 2,553 answers gave
714 wrong ones. Getting from there to a fair puzzle
taught me more than the bugs themselves.

## Wrong code usually looks fine

Of the 714 wrong answers, 672 ran to the end and gave a wrong result. Only 39
crashed and 3 never finished. An error message was the exception: without a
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

I checked 673 of the wrong answers for this. 42 were for problems that every
model failed and 23 expected text nobody could have known. That is 65 of 673,
or 10%, dropped because the test itself was suspect. Reading the
survivors found more. Counting failed tests alone would have blamed the models
for all of them.

Part of this was my own mistake: in the first run, my prompts showed only one
of each MBPP problem's tests. The second run shows all of them.

## One bug, one line is rare

The game needs exactly one faulty line. For each wrong answer, a program tried
every small edit of every line, such as `<` to `<=`, and ran the tests on each.
If none worked, an AI model suggested a fix. Then came the opposite question:
can a *different* line fix it too?

| Decision | Wrong answers |
|---|---:|
| Only one line to click | 134 |
| No one-line fix found | 97 |
| Two different lines could fix it | 53 |
| One line fixes it, no other fix found | **46** |
| Every model failed the problem | 42 |
| The test expects text nobody could know | 23 |
| Too long to read in a round | 22 |

That is 417 decisions. Another 256 have no small fix and still wait for a
model's suggestion, so the 46 could grow. A first review of 45 of them approved
only 19. The rest passed the tests, but the puzzle wasn't fair.

**Asking a model "is there another fix?" didn't work.** It said no to snippets
that had one. Asking it to *try* five fixes, and running them all, worked
better. Trying small edits worked too: of 111 wrong answers the models had found
no fix for, 14 could be fixed by one.

**Passing the tests isn't the same as being right.** Some small edits passed by
luck. One "fixed" a Bell number function so that all three tests passed, and the
next number came out as 51 instead of 52. Three tests are few, so somebody has
to read every fix.

## How the models compare

| Model | Answers | Wrong | Broken as written |
|---|---:|---:|---:|
| llama3.1:8b | 1,002 | 381 (38%) | 29 |
| gemini-3.1-flash-lite | 872 | 140 (16%) | 1 |
| allam-2-7b | 222 | 142 (64%) | 30 |
| gpt-oss-20b | 213 | 15 (7%) | 0 |
| gemma-4-26b-a4b-it | 137 | 17 (12%) | 0 |
| qwen3.8-27b | 102 | 19 (19%) | 0 |
| gemma-4-31b-it | 5 | 0 | 0 |

This is not a ranking. Free limits meant each model got a different number of
problems, not all the same ones, and the wrong answers include the faulty tests
above. The one safe reading is that the two small models, allam-2-7b and
llama3.1:8b, failed far more often, and wrote nearly all the code that was
broken as written.

## What people miss

*To come, once the game has players: which kinds of bug people find, and which
they walk past.*
