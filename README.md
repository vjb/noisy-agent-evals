# noisy-agent-evals

Tools for telling a real improvement in a small-model coding agent from luck.

Run the same agent on the same bug twice and you may get two different answers. So when a new prompt solves a few more
tasks, did it help, or did it get lucky? This repository holds two tools that came out of a month of that question,
spent getting Gemma 4 E4B, a small open model, to fix real GitHub issues for a Kaggle contest.

## Did it help?

`paired_compare` runs the numbers on old and new results for the same tasks.

```mermaid
flowchart LR
    C["One change to the agent"] --> R["Run old and new<br/>on the same tasks, several repeats"]
    R --> P["Pair runs by task and repeat"]
    P --> S["Standard error<br/>clustered by task"]
    P --> M["Exact McNemar test<br/>on runs that differ"]
    S --> G{"Both clear the bar<br/>set beforehand?"}
    M --> G
    G -- "yes" --> K["KEEP: confirm on other tasks"]
    G -- "no" --> D["DROP"]
```

## Which patch?

`picker` chooses between two attempts at the same issue. It is a plain script, not another AI opinion. Apart from the
first, each filter only drops a patch when a better one remains.

```mermaid
flowchart TD
    A1["Attempt 1"] --> F1
    A2["Attempt 2"] --> F1
    F1["1. Strip test and config edits;<br/>drop empty or unusable patches"] --> F2["2. Changes real source code"]
    F2 --> F3["3. Changes library code,<br/>not only docs or examples"]
    F3 --> F4["4. Parses, no new undefined names"]
    F4 --> F5["5. Doesn't break a working import"]
    F5 --> Q{"Same change?"}
    Q -- "no" --> F6["6. Breaks the fewest passing tests<br/>in the two closest test files"]
    Q -- "yes" --> F7
    F6 --> F7["7. Smallest change, then earliest"]
    F7 --> O["One patch"]
```

## What happened

Making two attempts and picking one was the main gain. Share of runs solved, from the project's log:

| Tasks | One attempt | Two attempts, first version | Two attempts, final version |
|---|---|---|---|
| **All 137** | **14.1%** | **16.0%** | **17.8%** |
| 59 tasks kept for a later check | 7.5% | 7.1% | 12.2% |
| 78 tasks used to choose the design | 19.1% | 22.7% | 22.1% |

The first version looked like a clear win on the 78 tasks: +3.59 points, z 2.52. Prompts had been tuned on other tasks,
but several designs had already been compared on those 78. On the 59 it had never been scored on, the gain disappeared.

Then came 39 more changes. One cleared the bar and was kept. One cleared it and then lost on other tasks. The rest were
too close to call or worse.

In the contest, the same final files scored between 0.03 and 0.08 across five submissions. The log's explanation is
that the local tasks came from public code the model had partly memorised. The [case study](docs/CASE_STUDY.md) tells
the whole story.

## Run it

You need Python 3.8 or newer and git. The picker's test filter and this repository's own tests also need pytest.

```
git clone https://github.com/vjb/noisy-agent-evals
cd noisy-agent-evals
python -m noisy_agent_evals.recompute
python -m noisy_agent_evals.paired_compare old.jsonl new.jsonl --min-z 2 --max-p 0.05
python -m noisy_agent_evals.picker path/to/repo attempt1.patch attempt2.patch --out chosen.patch
```

The first command needs no data of your own. Comparison files hold one run per row, with `task`, `rep` and `resolved`,
as JSON lines or CSV.

The picker runs code from the repository and the patches, so use a sandbox for anything you don't trust. It works in a
temporary git worktree and leaves your files alone.

## Tests

Statistics are checked against cases worked out by hand and against simulated noise. Each picker filter is tested on
tiny repositories invented for the test. GitHub Actions runs the tests and the recompute command.

## Limits

- The solve rates above can't be reproduced here, because the per-run rows weren't saved with the log. The recompute
  command checks that the totals agree, and fully recomputes one smaller comparison.
- Picking can't rescue two bad attempts. On 83 unfamiliar repositories the final version solved 66 of 415 runs; its
  first attempt alone would have solved 68.
- The picker handles Python repositories with pytest. It treats a patch that only moves lines as no change, and its
  undefined-name check can miss mistakes inside functions.

## More

[Evidence for each claim](docs/PROOF.md), [lessons](LESSONS.md), [notes for coding agents](AGENTS.md), and a
[skill](.claude/skills/noisy-eval-gating/SKILL.md) for judging a change.

## Credits

The replayed tasks come from [SWE-rebench](https://huggingface.co/datasets/nebius/SWE-rebench) by Nebius (CC BY 4.0).
Only pass or fail results are included. The code is under the [MIT licence](LICENSE).
