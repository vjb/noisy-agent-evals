"""Offline check of every number this repository can check. No model, network or GPU.

    python -m noisy_agent_evals.recompute

It recomputes one comparison from its per-run rows, checks that the recorded headline totals agree with each other, and
counts the later experiments. It can't recompute the headline itself: its per-run rows aren't here.
Exits 1 if any check fails.
"""
import csv
import json
import math
import sys
from pathlib import Path

from .paired_compare import compare_runs, outcomes, read_rows, report

DATA = Path(__file__).resolve().parent.parent / "data"


def replay():
    rows = read_rows(DATA / "picker_replay.csv")
    return compare_runs(outcomes(rows, outcome="with_extra_rule"), outcomes(rows, outcome="final_picker"))


def percent(solved, runs):
    return 100 * solved / runs


def all_tasks(recorded, version):
    """Solve rate over all 137 tasks, each task counting once: sets A and B had more repeats than C."""
    sets = [recorded["sets"]["A+B"], recorded["sets"]["C"]]
    return sum(s["tasks"] * percent(*s[version]) for s in sets) / sum(s["tasks"] for s in sets)


def headline_problems(recorded):
    """Every way the recorded summary disagrees with itself. Rounding to two decimals is allowed for."""
    found = []

    def same(label, got, want, slack):
        if abs(got - want) > slack:
            found.append(f"{label}: {got:.3f} against a recorded {want}")

    sets = recorded["sets"]
    parts, whole = [sets["A"], sets["B"]], sets["A+B"]
    for name in ("A", "B", "A+B"):
        part = sets[name]
        same(f"{name} delta", percent(*part["first_version"]) - percent(*part["one_attempt"]), part["delta"], 0.006)
        same(f"{name} z", part["delta"] / part["se"], part["z"], 0.02)
    for field in ("one_attempt", "first_version", "tasks_up_down"):
        if [sum(part[field][i] for part in parts) for i in (0, 1)] != whole[field]:
            found.append(f"{field}: sets A and B don't add up to the whole")
    # Pooling the two sets' standard errors leaves out the small gap between their means, hence the wider slack.
    pooled = math.sqrt(sum((p["tasks"] * p["se"]) ** 2 for p in parts)) / whole["tasks"]
    same("A+B standard error", pooled, whole["se"], 0.03)
    for version, want in recorded["all_137_tasks_percent"].items():
        same(f"all tasks, {version}", all_tasks(recorded, version), want, 0.01)
    if [whole["final_version"][i] + sets["C"]["final_version"][i] for i in (0, 1)] != recorded["final_version_all_runs"]:
        found.append("final_version: the sets don't add up to all runs")
    return found


def later_experiments():
    with open(DATA / "later_experiments.csv", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main():
    result = replay()
    print("1. Recomputed from per-run rows: the final picker against one with an extra rule, same stored attempts")
    print(report(result))
    ok = (result.base_solved, result.arm_solved, result.base_runs, result.items) == (65, 66, 415, 83)

    recorded = json.loads((DATA / "headline_recorded.json").read_text(encoding="utf-8"))
    problems = headline_problems(recorded)
    print("\n2. Two attempts against one, NOT recomputed: the per-run rows aren't in this repository. Recorded totals:")
    versions = ("one_attempt", "first_version", "final_version")
    print(f"{'tasks':<18}" + "".join(f"{v:>24}" for v in versions))
    for name in ("A+B", "C"):
        part = recorded["sets"][name]
        cells = ("{}/{} ({:.2f}%)".format(*part[v], percent(*part[v])) for v in versions)
        print(f"{name + ', ' + str(part['tasks']):<18}" + "".join(f"{c:>24}" for c in cells))
    print(f"{'all, 137':<18}" + "".join(f"{f'{all_tasks(recorded, v):.2f}%':>24}" for v in versions))
    print("\n".join(problems) or "these totals agree with the recorded differences, standard errors and z values")

    rows = later_experiments()
    names = list(dict.fromkeys(row["id"] for row in rows))
    strong = [row for row in rows if row["z"] and float(row["z"]) >= 2]
    print(f"\n3. Later whole-agent experiments, recorded results: {len(names)} changes, {len(rows)} comparisons")
    print("z of 2 or more: " + ", ".join(f"{r['id']} on {r['task_sets']} ({float(r['delta_points']):+.2f})" for r in strong))
    sys.exit(0 if ok and not problems else 1)


if __name__ == "__main__":
    main()
