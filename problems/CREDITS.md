# Problem sets

The pipeline gives these coding problems to AI models. Both files are
unchanged copies of the originals.

| File | Problems | From | License |
|---|---|---|---|
| `HumanEval.jsonl.gz` | 164 Python functions with tests | [openai/human-eval](https://github.com/openai/human-eval), from the paper "Evaluating Large Language Models Trained on Code" (Chen et al., 2021) | MIT, Copyright (c) OpenAI |
| `mbpp.jsonl` | 974 short Python tasks with tests | [google-research/google-research, mbpp/](https://github.com/google-research/google-research/tree/master/mbpp), from the paper "Program Synthesis with Large Language Models" (Austin et al., 2021) | Apache-2.0 (the repository's license; the dataset is also published as CC BY 4.0) |

The JavaScript versions of the problems are made by this project: the
pipeline turns each Python `assert f(args) == expected` into the same check
in JavaScript (see `pipeline/problems.py`). Problems whose tests can't be
turned into plain input/output checks are left out of JavaScript.

MultiPL-E, which has ready-made JavaScript tests for these problems, is not
used: its license forbids using its contents as training data, and the
snippets this project publishes could end up as exactly that.
