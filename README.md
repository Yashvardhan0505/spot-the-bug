# Spot the Bug

[![CI](https://github.com/Yashvardhan0505/spot-the-bug/actions/workflows/ci.yml/badge.svg)](https://github.com/Yashvardhan0505/spot-the-bug/actions/workflows/ci.yml)

**[Play it](https://spot-the-bug.yashvardhansingh053.workers.dev)**

A web game about AI-written code. You see a short snippet that an AI model
wrote, with exactly one bug in it. Click the faulty line, name the kind of
bug, and see the test that proves it.

Every bug in the game is proven: its test fails on the code as shown and
passes once that one line is fixed. CI checks this for every snippet on every
push.

![A finished question: the faulty line in red, the fix in green, and the explanation](docs/screenshot.png)

**Status:** the game is online, with 28 snippets. The snippets have had an AI-assisted first
review; the maintainer's own review is still to come.

## The idea

1. A pipeline gives small coding problems to AI models and runs hidden tests
   on their answers. Wrong answers become bug candidates.
2. A quality gate keeps a candidate only if replacing one line makes every
   test pass. That proves there is exactly one faulty line.
3. Review rejects what is unfair and settles the task, explanation and bug
   type. Every decision and its reason is in
   [`data/review.json`](data/review.json).
4. The game shows the code; the answers stay on the server.

Models asked to solve these problems never made a `security` or
`performance` bug, so those snippets are examples made for the game. The game
says which is which after each answer.

## Play it on your computer

Needs Node.js 24+. No account or key.

```sh
git clone https://github.com/Yashvardhan0505/spot-the-bug.git
cd spot-the-bug/game
npm ci
npm start      # then open http://localhost:8787
```

`npm test` checks the scoring and the API; `npm run e2e` plays full rounds in
Chrome. To put it online, see [docs/DEPLOY.md](docs/DEPLOY.md).

## Try the checker

Needs Python 3.12+, Node.js 20+ and [Docker](https://docs.docker.com/get-docker/)
running: code written by a model only ever runs in a sandbox.

```sh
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
| [`game/`](game) | The game: React page, Cloudflare Worker, database, tests |
| [`pipeline/`](pipeline) | Problems, model clients, the Docker sandbox, `generate` and `gate` |
| [`problems/`](problems) | HumanEval and MBPP, with [credits](problems/CREDITS.md) |
| `data/runs/` | One log per pipeline run: every attempt and its result |
| `data/gate/` | The gate's log, and the draft snippets it kept |
| [`data/review.json`](data/review.json) | What review decided about each draft, and why |
| [`tools/apply_review.py`](tools/apply_review.py) | Turns approved drafts into `snippets/` |
| [`tools/writeup_numbers.py`](tools/writeup_numbers.py) | Prints the pipeline's results from the logs |

## Roadmap

- [x] Design: bug types, snippet format, 3 example snippets, CI
- [x] Generation pipeline: AI models solve problems, hidden tests find the wrong answers
- [x] Quality gate: keep only bugs a one-line fix repairs
- [x] First review: 28 approved snippets across bug types, languages and difficulty
- [x] Game: React + TypeScript, click the line, pick the bug type, timer and score
- [x] Server and leaderboard, with answers never sent to the browser early
- [x] Polish: keyboard, phone, accessibility, daily round, stats page
- [x] Tests: scoring, the API, and full rounds in a real browser, on every push
- [x] Online
- [ ] Real players, at least 30
- [ ] Write-up of what AI code gets wrong ([draft](docs/WRITEUP.md))

## Licence

The code is under the [MIT licence](LICENSE). The HumanEval and MBPP problems, and the snippets
made from them, keep their own licences: see the [credits](problems/CREDITS.md).

## Author

Built by **Yashvardhan Singh** ([@Yashvardhan0505](https://github.com/Yashvardhan0505)).
