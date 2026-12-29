# Spot the Bug

[![CI](https://github.com/Yashvardhan0505/spot-the-bug/actions/workflows/ci.yml/badge.svg)](https://github.com/Yashvardhan0505/spot-the-bug/actions/workflows/ci.yml)

A web game about AI-written code. You see a short snippet that an AI model
wrote, with exactly one bug in it. Click the faulty line, name the kind of
bug, and see the test that proves it.

Every bug in the game is proven: its test fails on the code as shown and
passes once that one line is fixed. CI checks this for every snippet on every
push.

**Status:** step 2 of 10, the quality gate, is done. The first pipeline run
asked four free models 897 times and found 201 wrong answers; the gate kept
the 19 that exactly one line can fix. A bigger run comes next, to give human
review (step 3) enough to pick 50 from. The game comes in step 4.

## The idea

1. A pipeline gives small coding problems to AI models and runs hidden tests
   on their answers. Wrong answers become bug candidates.
2. A quality gate keeps a candidate only if replacing one line makes every
   test pass. That proves there is exactly one faulty line.
3. A human reviews each survivor for fairness, writes the explanation and
   tags the bug type.
4. The game shows the code; the answers stay on the server.

## Try the checker

Needs Python 3.12+ and Node.js 20+.

```sh
git clone https://github.com/Yashvardhan0505/spot-the-bug.git
cd spot-the-bug
pip install -r requirements.txt
python tools/check_snippets.py      # every snippet's bug is real and its fix works
python -m unittest discover tests   # the checker rejects bad snippets; the pipeline's tests
```

## Run the pipeline

The pipeline asks AI models to solve coding problems and keeps the wrong
answers. Their code runs only inside a locked-down Docker container, so you
need [Docker](https://docs.docker.com/get-docker/) running, plus free API keys:

1. Create a key at [Google AI Studio](https://aistudio.google.com/apikey)
   and one at [Groq](https://console.groq.com/keys).
2. Copy `.env.example` to `.env` and paste the keys in. `.env` is never
   committed.
3. See which models your keys can use, then run:

```sh
python -m pipeline.models
python -m pipeline.generate --models groq:openai/gpt-oss-20b gemini:gemini-3.1-flash-lite --out data/runs/run-1.jsonl --target 200
python -m pipeline.generate --summary data/runs/run-1.jsonl
```

Then the quality gate keeps the answers that exactly one line can fix:

```sh
python -m pipeline.gate --runs data/runs/run-1.jsonl --fixer gemini:gemini-3.5-flash-lite --out data/gate
```

Both log every result under `--out`, and running the same command
again continues where it stopped (useful when a free daily limit runs out).
How it works is in [docs/DESIGN.md](docs/DESIGN.md#the-generation-pipeline-step-1).

## Layout

| Path | What |
|---|---|
| [`docs/DESIGN.md`](docs/DESIGN.md) | Bug types, the snippet format, and what the checker proves |
| [`schema/snippet.schema.json`](schema/snippet.schema.json) | The snippet format as a JSON Schema |
| [`snippets/`](snippets) | One JSON file per snippet |
| [`tools/check_snippets.py`](tools/check_snippets.py) | Checks each snippet: format, bug fails, fix passes |
| [`pipeline/`](pipeline) | Problems, model clients, the Docker sandbox, `generate` and `gate` |
| [`problems/`](problems) | HumanEval and MBPP, with [credits](problems/CREDITS.md) |
| `data/runs/` | One log per pipeline run: every attempt and its result |
| `data/gate/` | The gate's log, and the draft snippets it kept |

## Roadmap

- [x] Design: bug types, snippet format, 3 example snippets, CI
- [x] Generation pipeline: AI models solve problems, hidden tests find the wrong answers
- [x] Quality gate: keep only bugs a one-line fix repairs
- [ ] Human review: 50 approved snippets across bug types, languages and difficulty
- [ ] Game: React + TypeScript, click the line, pick the bug type, timer and score
- [ ] Server and leaderboard, with answers never sent to the browser
- [ ] Polish: keyboard, phone, accessibility, daily challenge
- [ ] Tests end to end, deploy, real players, and a write-up of what AI code gets wrong

## Author

Built by **Yashvardhan Singh** ([@Yashvardhan0505](https://github.com/Yashvardhan0505)).
