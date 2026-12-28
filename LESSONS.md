# Lessons

1. **Save the rows, not just the result.** The main comparison was logged as totals, and its per-run rows stayed outside
   version control. They aren't in the history, so the number can be reported but not reproduced. What is left is
   checked by [`recompute.py`](noisy_agent_evals/recompute.py).
2. **A comparison tool must refuse bad rows.** The first version of the tool kept the last of any duplicate rows and
   counted a missing outcome as a failure, both silently. Now both are errors: `test_bad_input_is_refused` in
   [`test_paired_compare.py`](tests/test_paired_compare.py).
3. **A clustered z isn't enough alone.** W1B in [the log](data/later_experiments.csv) had z 2.53 on one task set and lost
   on the next. When losses land on tasks that also have wins, the clustered error shrinks. The gate can require
   McNemar's test too: `test_gate_needs_both_bars`.
4. **Judge a script change by replay.** E91g changed only the picker, but was first tested with fresh model runs, whose
   noise (SE 0.91 points) hid any effect it could have. [Replaying stored attempts](data/picker_replay.csv) showed the
   two pickers' results differ on one run in 415.
5. **Show every task set.** The best number, 22.7%, came from the 78 tasks used to choose the design. On 59 others the
   same version did no better than one attempt. [The case study](docs/CASE_STUDY.md) shows them side by side.
