# Case study: one gain, then 39 more tries

These results are copied from the project's experiment log, November 2026. The per-run rows weren't saved with the log,
so only the last section can be recomputed here.

## The setting

The goal was to make Gemma 4 E4B, a small open model, fix real GitHub issues for a Kaggle contest. An agent gets an
issue and the code from before the fix. A run counts as solved only if hidden tests pass. The same agent on the same
task often gives different answers.

| Task set | Tasks | How it was used |
|---|---|---|
| Development | 72, from 4 repositories | Prompts and settings were tuned here |
| A and B | 78 | Choosing between designs. Agent transcripts were off limits, but solve counts were seen |
| C | 59 | A later check. It had been run for one earlier design |
| D | 83, unfamiliar repositories | Checking late changes |

So A and B weren't tuned on directly, but they weren't fresh either. Several designs were scored on them before this
one, and picking the best of several makes a lucky winner more likely.

## The gain

The change was to make two attempts with different prompts and let a script pick one.

| Solved | One attempt | Two attempts, first version | Two attempts, final version |
|---|---|---|---|
| **All 137 tasks** (A, B, C) | **14.1%** | **16.0%** | **17.8%** |
| C only, 59 tasks | 7.5% (22 of 295) | 7.1% (21 of 295) | 12.2% (36 of 295) |
| A and B only, 78 tasks | 19.1% (298 of 1,560) | 22.7% (177 of 780) | 22.1% (172 of 780) |

A and B had 10 repeats a task (20 for one attempt) and C had 5. The top row counts each task once. Counting runs
instead gives the final version 208 of 1,075, or 19.35%, which favours the easier sets.

- **First version (E75 in the log).** On A and B it gained 3.59 points, standard error 1.42, z 2.52: 4.64 on A and 2.36
  on B. Because the two sides had different numbers of repeats, tasks were compared and not matched runs, so there is
  no McNemar test. **On C it didn't gain.** The bar proposed beforehand for C was 23 solves; it got 21.
- **Final version (E91e).** It has a different second prompt and a stricter picker, and did better on C. It is the
  survivor of many tries on these same tasks, so its numbers lean optimistic.
- **Set D says something less kind.** The final version solved 66 of 415 there. Its first attempt alone would have
  solved 68, its second alone 63, and a perfect picker 72.
- Two attempts take about twice as long: 307 seconds a run against 153.
- In the first version, one of the two prompts was adapted from a notebook another entrant had made public. No prompts
  are included here.

## The next 39 changes

This counts every change to the whole agent after the first version that the log records with a paired result on
held-out tasks. It leaves out ideas stopped at a smoke test or killed offline.
[The table](../data/later_experiments.csv) has one line per comparison; W1B has two, because it ran on two sets.

- **One cleared z 2 and was kept:** E91d, a stricter picker checked in a copy of the scoring container, +1.97 points,
  z 2.07. The log itself says part of that is probably luck.
- **One cleared z 2 and then failed:** W1B gained 1.45 points on set D (z 2.53), then lost 1.02 on A to C.
- **Two were adopted while still within noise:** E90 (z 0.84) and E91a (z 1.13).
- The other 35 tied or lost: better file-finding, third attempts, adapters trained on stronger models' work, sampling
  settings.

If none of the 39 did anything, about one would still be expected to reach z 2 (39 x 2.3% = 0.9).

## The contest score

The same final files, submitted five times, scored **0.08, 0.03, 0.05, 0.03 and 0.03** on the public board of 58 tasks.
That is 14 solved of 290, or 4.8%. The first version was submitted once and ended in an error with no score. Three
one-attempt entries scored 0.03 each. The final private result isn't in the log.

**The log's explanation, not tested here:** the local tasks were easier. They came from public repositories the model
had partly memorised: tasks where it could recall the code were solved 24% of the time, against 14% for the rest. The
local slice closest to the contest score, about 7%, was hard tasks in unfamiliar repositories needing several files
changed.

Five different scores for identical files also show how little one public score says.

## What can be recomputed

Set D has per-run rows for one comparison: the final picker against a version with an extra clean-up rule (E91g), on the
same 415 stored pairs of attempts. The final picker solves 66 and the other 65. They differ on one run.

```
python -m noisy_agent_evals.recompute
```
