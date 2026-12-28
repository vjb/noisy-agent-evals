# Proof

Run the commands from a clone. Raw output from real runs of the statistics tests and the recompute command is in
[`results/`](../results/). The picker tests have no saved output here; the CI workflow runs them.

## Shown by this repository

| Claim | Evidence | Check it |
|---|---|---|
| The clustered error, McNemar test and item flips are right | [Cases worked out by hand](../tests/test_paired_compare.py) | `python -m pytest tests/test_paired_compare.py` |
| Identical agents rarely pass the gate | 400 **simulated** comparisons: under 9% reach z 2 in either direction, under 5% pass both bars | Same |
| Duplicate or incomplete rows are refused | `test_bad_input_is_refused` | Same |
| Each picker filter decides when it should | [At least one test per filter](../tests/test_picker.py), on **invented** repositories | `python -m pytest tests/test_picker.py` |
| The picker leaves your files alone and removes test edits | `test_your_working_tree_is_left_alone`, `test_strip_removes_test_edits_from_the_chosen_patch` | Same |
| The final picker solved 66 of 415 and a variant 65 | [Per-run rows](../data/picker_replay.csv) | `python -m noisy_agent_evals.recompute` |

## Reported in the original log, not reproducible here

| Claim | What is here | What is missing |
|---|---|---|
| Solve rates for one and two attempts on sets A, B and C | [Copied totals](../data/headline_recorded.json). The recompute command checks that they agree with each other | One row per run |
| Results of the 39 later changes | [Copied results](../data/later_experiments.csv) | One row per run |
| Attempt 1 alone solved 68 on set D, a perfect picker 72 | Copied totals, same file | Per-attempt results |
| Contest scores, run times, the 24% and 14% split | Only the [case study](CASE_STUDY.md) | The original records |

## Where the per-run rows come from

`picker_replay.csv` was extracted on December 27, 2026 from a result file the project saved on November 19, 2026. That
file has 415 rows. Two outcome columns were kept, task names were replaced with neutral ones, and the other columns were
dropped. `with_extra_rule` is the result of the live runs. `final_picker` was worked out that day by applying the other
picker to the same stored attempts.

Both pickers were the contest scripts. The code here is a cleaned-up version: it works in a worktree, checks files
in-process and uses its own list of test and config files. It hasn't been run on those 415 pairs, because the patches
aren't here.
