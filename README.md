# noisy-agent-evals

Tools for telling a real improvement in a small-model coding agent from luck.

Run the same agent on the same bug twice and you may get two different answers. So when a new prompt solves a few more
tasks, did it help, or did it get lucky? The two tools here came out of a month of that question, spent getting Gemma 4
E4B, a small open model, to fix real GitHub issues for a Kaggle contest.

## Try it

You need Python 3.8 or newer and git. There is nothing to install, and no keys.

```sh
git clone https://github.com/vjb/noisy-agent-evals.git
cd noisy-agent-evals
python -m noisy_agent_evals.recompute
```

It finished in under a second when tested. You should see two versions of the patch picker compared on 415 saved runs (65 solved against 66), the recorded totals across task sets `A+B` (the 78 tasks used to choose the design) and `C` (the 59 held back), and the 39 later experiments — naming the only two changes (`E91d` on `ABC` and `W1B` on `D`, an 83-repo check set) that reached a z-score of 2 on any split.

To compare your own runs, or to choose between two patches:

```sh
python -m noisy_agent_evals.paired_compare old.jsonl new.jsonl --min-z 2 --max-p 0.05
python -m noisy_agent_evals.picker path/to/repo attempt1.patch attempt2.patch --out chosen.patch
```

Comparison files hold one run per row, with `task`, `rep` and `resolved`, as JSON lines or CSV. The picker runs code
from the repository and the patches, so use a sandbox for anything you don't trust. It works in a temporary git worktree
and leaves your files alone.

## How it works

**Did it help?** `paired_compare` compares old and new results on the same tasks.

```mermaid
flowchart TD
    C["One change to the agent"] --> R["Run old and new<br/>on the same tasks, several repeats"]
    R --> P["Pair runs by task and repeat"]
    P --> S["Standard error<br/>clustered by task"]
    P --> M["Exact McNemar test<br/>on runs that differ"]
    S --> G{"Both clear the bar<br/>set beforehand?"}
    M --> G
    G -- "yes" --> K["KEEP: confirm on other tasks"]
    G -- "no" --> D["DROP"]
```

**Which patch?** `picker` chooses between two attempts at the same issue. It is a plain script, not another AI opinion.
Apart from the first, each filter only drops a patch when a better one remains. The test filter needs pytest.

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

**What happened.** Making two attempts and picking one was the main gain. Share of tasks solved:

| Tasks | One attempt | Two attempts, first version | Two attempts, final version |
|---|---|---|---|
| **All 137** | **14.1%** | **16.0%** | **17.8%** |
| 59 kept for a later check | 7.5% | 7.1% | 12.2% |
| 78 used to choose the design | 19.1% | 22.7% | 22.1% |

The first version looked like a clear win on the 78 tasks: +3.59 points, z 2.52. The prompts had been tuned on other
tasks, but several designs had already been compared on those 78, so they weren't fresh. On the other 59 the gain
disappeared.

Then came 39 more changes. One cleared the bar and was kept. One cleared it and then lost on other tasks. The rest were
too close to call or worse. In the contest, the same final files scored between 0.03 and 0.08 across five submissions.
The [case study](docs/CASE_STUDY.md) tells the whole story, including why the log thinks the contest scores were so low.

## What's real and what's simulated

The 415 saved runs were real agent attempts, with task names replaced; one picker ran live and the other was replayed on them.
The table comes from the project's own log. The tests use simulated noise and tiny invented repositories.

## Tests

```sh
python -m pip install pytest
python -m pytest
```

The statistics are checked against cases worked out by hand, and each picker filter has a test of its own.

## Limits

- The solve rates in the table can't be reproduced here, because the runs behind them weren't saved with the log. The
  first command only checks that the totals agree with each other.
- Picking can't rescue two bad attempts. On 83 unfamiliar repositories the final version solved 66 of 415 runs; its
  first attempt alone would have solved 68.
- The picker handles Python repositories only. It treats a patch that just moves lines as no change, and its
  undefined-name check can miss mistakes inside functions.

## More

[Proof for the claims here](docs/PROOF.md) · [Case study](docs/CASE_STUDY.md) · [Lessons learned](LESSONS.md) · [Guide for coding agents](AGENTS.md) · [Agent skill](.claude/skills/noisy-eval-gating/SKILL.md)

## Credits and licence

The 415 replayed runs use tasks from [SWE-rebench](https://huggingface.co/datasets/nebius/SWE-rebench) by Nebius
(CC BY 4.0). Only pass or fail results are included. The code is under the [MIT licence](LICENSE).
