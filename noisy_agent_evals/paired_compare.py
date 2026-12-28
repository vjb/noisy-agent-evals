"""Compare two versions of an agent on the same tasks, and say how likely the difference is to be luck.

    python -m noisy_agent_evals.paired_compare BASE.jsonl ARM.jsonl [options]

Each input is JSON lines or CSV with one row per run: an item (the task), a repeat number and an outcome.

--by run   (default) pair runs that share the same (item, repeat). Prints the item-clustered standard error, z,
           run-level wins and losses with an exact McNemar test, and how many items moved.
--by item  compare each item's solve rate. Use it when the two sides have different numbers of repeats, such as a
           control with 20 repeats and a candidate with 10. Runs aren't matched, so there is no McNemar test.

With --min-z (and --max-p for --by run) it also prints KEEP or DROP. Choose those bars before looking at the result.
"""
import argparse
import csv
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

TRUE = {"1", "true", "yes"}
FALSE = {"0", "false", "no"}


@dataclass
class Comparison:
    """Rates and differences are fractions, not percentage points."""

    items: int
    base_runs: int
    arm_runs: int
    base_solved: int
    arm_solved: int
    base_rate: float
    arm_rate: float
    delta: float
    se: float
    z: Optional[float]  # None when the standard error is zero or there is only one item
    items_up: int
    items_down: int
    wins: Optional[int] = None  # the last three are only set when runs are paired
    losses: Optional[int] = None
    p: Optional[float] = None


def as_bool(value):
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in TRUE:
        return True
    if text in FALSE:
        return False
    raise ValueError(f"outcome {value!r} is not true/false or 1/0")


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as handle:
        if str(path).endswith(".csv"):
            return list(csv.DictReader(handle))
        return [json.loads(line) for line in handle if line.strip()]


def outcomes(rows, item="task", repeat="rep", outcome="resolved", where=()):
    """{(item, repeat): solved}. A duplicate key or a missing field is an error: both would quietly bias the result."""
    found = {}
    for row in rows:
        if any(str(row.get(field)) != value for field, value in where):
            continue
        for field in (item, repeat, outcome):
            if row.get(field) is None:
                raise ValueError(f"a row has no {field!r} field: {row}")
        key = (str(row[item]), str(row[repeat]))
        if key in found:
            raise ValueError(f"duplicate row for item {key[0]!r}, repeat {key[1]!r}")
        found[key] = as_bool(row[outcome])
    return found


def mcnemar_exact(wins, losses):
    """Exact two-sided McNemar test: the sign test on the runs where the two sides disagree."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(wins, losses) + 1))
    return min(1.0, 2 * tail / 2 ** n)


def compare_runs(base, arm):
    """Pair runs by (item, repeat). Runs of one item aren't independent, so the standard error is clustered by item."""
    keys = [key for key in base if key in arm]
    if not keys:
        raise ValueError("no (item, repeat) pair appears in both files")
    per_item = defaultdict(list)
    for key in keys:
        per_item[key[0]].append(int(arm[key]) - int(base[key]))
    n, m = len(keys), len(per_item)
    base_solved, arm_solved = sum(base[k] for k in keys), sum(arm[k] for k in keys)
    delta = (arm_solved - base_solved) / n
    squares = sum((sum(diffs) - delta * len(diffs)) ** 2 for diffs in per_item.values())
    se = math.sqrt(squares * m / (m - 1)) / n if m > 1 else 0.0
    wins = sum(arm[k] and not base[k] for k in keys)
    losses = sum(base[k] and not arm[k] for k in keys)
    return Comparison(
        items=m, base_runs=n, arm_runs=n, base_solved=base_solved, arm_solved=arm_solved,
        base_rate=base_solved / n, arm_rate=arm_solved / n, delta=delta, se=se, z=delta / se if se else None,
        items_up=sum(sum(d) > 0 for d in per_item.values()), items_down=sum(sum(d) < 0 for d in per_item.values()),
        wins=wins, losses=losses, p=mcnemar_exact(wins, losses),
    )


def compare_items(base, arm):
    """Compare per-item solve rates, each item counting once however many repeats it has."""
    def by_item(side):
        grouped = defaultdict(list)
        for (item, _), solved in side.items():
            grouped[item].append(int(solved))
        return grouped

    b, a = by_item(base), by_item(arm)
    items = [item for item in b if item in a]
    if not items:
        raise ValueError("no item appears in both files")
    m = len(items)
    base_rates = [sum(b[i]) / len(b[i]) for i in items]
    arm_rates = [sum(a[i]) / len(a[i]) for i in items]
    diffs = [y - x for x, y in zip(base_rates, arm_rates)]
    delta = sum(diffs) / m
    se = math.sqrt(sum((d - delta) ** 2 for d in diffs) / (m - 1) / m) if m > 1 else 0.0
    return Comparison(
        items=m, base_runs=sum(len(b[i]) for i in items), arm_runs=sum(len(a[i]) for i in items),
        base_solved=sum(sum(b[i]) for i in items), arm_solved=sum(sum(a[i]) for i in items),
        base_rate=sum(base_rates) / m, arm_rate=sum(arm_rates) / m, delta=delta, se=se, z=delta / se if se else None,
        items_up=sum(d > 1e-12 for d in diffs), items_down=sum(d < -1e-12 for d in diffs),
    )


def keep(result, min_z, max_p=None):
    """KEEP only if the gain clears every bar. An undefined z never passes."""
    if result.z is None or result.z < min_z:
        return False
    return max_p is None or (result.p is not None and result.p <= max_p)


def report(r):
    # Only a comparison by run has a p. By item, the rate is an average over items and needn't equal solved / runs.
    label = "mean item rate " if r.p is None else ""
    lines = [
        f"items {r.items}, runs {r.base_runs} base / {r.arm_runs} arm",
        f"base {r.base_solved}/{r.base_runs} ({label}{100 * r.base_rate:.2f}%)  arm {r.arm_solved}/{r.arm_runs} "
        f"({label}{100 * r.arm_rate:.2f}%)  delta {100 * r.delta:+.2f} points",
        f"item-clustered SE {100 * r.se:.2f} points  z " + ("undefined" if r.z is None else f"{r.z:+.2f}"),
        f"items up/down {r.items_up}/{r.items_down}",
    ]
    if r.p is not None:
        lines.append(f"runs won/lost {r.wins}/{r.losses}  exact McNemar two-sided p {r.p:.3f}")
    return "\n".join(lines)


def pairs(text):
    return [tuple(part.split("=", 1)) for part in text.split(",")] if text else []


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base")
    parser.add_argument("arm")
    parser.add_argument("--by", choices=("run", "item"), default="run")
    parser.add_argument("--item", default="task", help="field naming the item (default: task)")
    parser.add_argument("--repeat", default="rep", help="field naming the repeat (default: rep)")
    parser.add_argument("--outcome", default="resolved", help="true/false or 1/0 field (default: resolved)")
    parser.add_argument("--arm-outcome", help="outcome field in ARM, if it has another name")
    parser.add_argument("--base-where", default="", metavar="FIELD=VALUE,...", help="only these BASE rows")
    parser.add_argument("--arm-where", default="", metavar="FIELD=VALUE,...", help="only these ARM rows")
    parser.add_argument("--min-z", type=float, help="keep only if z is at least this")
    parser.add_argument("--max-p", type=float, help="and the McNemar p is at most this (--by run only)")
    a = parser.parse_args(argv)
    if a.max_p is not None and (a.min_z is None or a.by == "item"):
        parser.error("--max-p needs --min-z and --by run")
    try:
        base = outcomes(read_rows(a.base), a.item, a.repeat, a.outcome, pairs(a.base_where))
        arm = outcomes(read_rows(a.arm), a.item, a.repeat, a.arm_outcome or a.outcome, pairs(a.arm_where))
        result = (compare_runs if a.by == "run" else compare_items)(base, arm)
    except ValueError as error:
        raise SystemExit(f"error: {error}")
    print(report(result))
    if a.by == "run":
        unpaired = len(base) + len(arm) - 2 * result.base_runs
    else:
        unpaired = len(base) + len(arm) - result.base_runs - result.arm_runs
    if unpaired:
        print(f"warning: {unpaired} runs had no partner and were left out")
    if a.min_z is not None:
        print("KEEP" if keep(result, a.min_z, a.max_p) else "DROP")


if __name__ == "__main__":
    main()
