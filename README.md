# Spot the Bug

[![CI](https://github.com/Yashvardhan0505/spot-the-bug/actions/workflows/ci.yml/badge.svg)](https://github.com/Yashvardhan0505/spot-the-bug/actions/workflows/ci.yml)

A web game about AI-written code. You see a short snippet that an AI model
wrote, with exactly one bug in it. Click the faulty line, name the kind of
bug, and see the test that proves it.

Every bug in the game is proven: its test fails on the code as shown and
passes once that one line is fixed. CI checks this for every snippet on every
push.

**Status:** step 0 of 10, the design. The snippet format, the bug types and
three hand-written example snippets are done; the game comes in step 4.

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
python -m unittest discover tests   # the checker rejects bad snippets
```

## Layout

| Path | What |
|---|---|
| [`docs/DESIGN.md`](docs/DESIGN.md) | Bug types, the snippet format, and what the checker proves |
| [`schema/snippet.schema.json`](schema/snippet.schema.json) | The snippet format as a JSON Schema |
| [`snippets/`](snippets) | One JSON file per snippet |
| [`tools/check_snippets.py`](tools/check_snippets.py) | Checks each snippet: format, bug fails, fix passes |

## Roadmap

- [x] Design: bug types, snippet format, 3 example snippets, CI
- [ ] Generation pipeline: AI models solve problems, hidden tests find the wrong answers
- [ ] Quality gate: keep only bugs a one-line fix repairs
- [ ] Human review: 50 approved snippets across bug types, languages and difficulty
- [ ] Game: React + TypeScript, click the line, pick the bug type, timer and score
- [ ] Server and leaderboard, with answers never sent to the browser
- [ ] Polish: keyboard, phone, accessibility, daily challenge
- [ ] Tests end to end, deploy, real players, and a write-up of what AI code gets wrong

## Author

Built by **Yashvardhan Singh** ([@Yashvardhan0505](https://github.com/Yashvardhan0505)).
