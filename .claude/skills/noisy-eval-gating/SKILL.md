---
name: noisy-eval-gating
description: Decide whether a change to an LLM agent, prompt, model or sampling setting really helped when repeated runs give different results. Use when asked "did this change help?", when comparing two agent versions on a benchmark, choosing how many runs to do, or reading a small gain that might be luck.
---

# Gating a change on a noisy evaluation

Work from the repository root. The tool needs only Python.

## 1. Write the bar down first

Before running anything, record: the one thing that changed, the task set, repeats per task, the bar for keeping it, and
any slices you will look at. A reasonable bar is z of at least 2 **and** McNemar p of at most 0.05. Don't move it later.
Count every variant you try: among 40 changes that do nothing, about one reaches z 2 by luck.

## 2. Replay if you can

If the change only affects a fixed script after the model (a picker, a filter, a parser), run the old and new versions
on the same stored model outputs. That removes the model's randomness. If nothing changes, stop there.

## 3. Otherwise run both sides again

Same tasks, same repeat numbers, same kind of machine, several repeats per task. Save one row per run, as JSON lines or
CSV: `task`, `rep`, `resolved`. Commit the rows with the result, or nobody can check it later.

## 4. Compare

```
python -m noisy_agent_evals.paired_compare BASE ARM --min-z 2 --max-p 0.05
```

- Different numbers of repeats on each side: add `--by item` and drop `--max-p`. This is weaker, because there is no
  run-level test.
- A warning about runs with no partner means some rows are missing. Find out why before reading the result: crashed
  runs are rarely random.
- An error about duplicate rows means two runs share a key. Fix the data.

Try it on the sample rows, two pickers replayed on the same 415 stored pairs of attempts:

```
python -m noisy_agent_evals.paired_compare data/picker_replay.csv data/picker_replay.csv --outcome with_extra_rule --arm-outcome final_picker --min-z 2 --max-p 0.05
```

Expected: 65 against 66 solved, z +1.00, p 1.000, `DROP`. One run differs, which proves nothing.

## 5. Read it

| You see | Do |
|---|---|
| Both bars pass | Go to step 6. Don't ship yet |
| High z, weak p | Few runs differ, and they fall on few tasks. Treat it as unproven |
| Neither passes | Drop it. Don't go looking for a slice where it won |
| A clear loss | Check whether the change made runs longer or added edits |

## 6. Confirm on different tasks

Repeat steps 3 to 5 on tasks not used so far, chosen to look like the real target. Keep the change only if it passes
there too. Then check run time and failures where it will really run.

## 7. Report

Solved on each side, difference in points, z, runs won and lost, p, the bar, and how many variants were tried. Show
every task set, with the fresh one first. If it tied, say it tied.
