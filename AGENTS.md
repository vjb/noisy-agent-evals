# Working in this repository

Standard-library Python tools for comparing versions of a coding agent and choosing between its patches.

| Path | What it holds |
|---|---|
| `noisy_agent_evals/paired_compare.py` | Statistics and the keep/drop gate |
| `noisy_agent_evals/picker.py` | Patch picker; its docstring lists the filters in order |
| `noisy_agent_evals/static_check.py` | Parse and undefined-name check used by the picker |
| `noisy_agent_evals/recompute.py` | Checks the numbers in `data/` |
| `data/` | Per-run rows for one replay, and totals copied from the original log |
| `results/` | Raw saved output of the statistics tests and the recompute command |
| `docs/` | The case study, and the evidence for each claim |
| `.claude/skills/noisy-eval-gating/` | Procedure for judging a change |

## Test

```
python -m pip install pytest ruff
ruff check .
python -m pytest
python -m noisy_agent_evals.recompute
```

The picker tests start many git and Python processes and take about a minute on Windows.

## Rules

- Never edit files in `data/` or `results/` to make something look right. They are records.
- Never present the solve rates of one against two attempts as reproduced. Their per-run rows aren't here.
- Never quote 22.7% without the rates on all 137 tasks and on set C.
- The picker must not touch the caller's working tree (`test_your_working_tree_is_left_alone`).
- The picker must remove edits to tests and config (`test_strip_removes_test_edits_from_the_chosen_patch`).
- A picker filter may only drop a patch when a better one remains.
- Bad rows are errors, never skipped silently (`test_bad_input_is_refused`).
- No runtime dependencies.

## Making a change

Add a test that fails without it. For a new picker filter, build a small repository in the test and assert which filter
decided. For statistics, work the expected value out by hand in a comment.
