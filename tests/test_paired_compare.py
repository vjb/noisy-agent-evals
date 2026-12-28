import json
import math
import random
import subprocess
import sys

import pytest

from noisy_agent_evals.paired_compare import compare_items, compare_runs, keep, mcnemar_exact, outcomes, report


def side(table):
    """{"a": "10"} -> item a solved on repeat 0, not on repeat 1."""
    return {(item, str(rep)): mark == "1" for item, marks in table.items() for rep, mark in enumerate(marks)}


def test_clustered_standard_error_by_hand():
    # Paired differences per item: a = +2, b = 0, c = -1. Six runs, so delta = 1/6.
    # Item sums minus 2 * delta: 5/3, -1/3, -4/3. Squares add to 42/9 = 14/3.
    # Times m / (m - 1) = 3/2 gives 7, so SE = sqrt(7) / 6 and z = (1/6) / (sqrt(7)/6) = 1 / sqrt(7).
    r = compare_runs(side({"a": "00", "b": "10", "c": "10"}), side({"a": "11", "b": "01", "c": "00"}))
    assert (r.base_solved, r.arm_solved, r.base_runs, r.items) == (2, 3, 6, 3)
    assert r.delta == pytest.approx(1 / 6)
    assert r.se == pytest.approx(math.sqrt(7) / 6)
    assert r.z == pytest.approx(1 / math.sqrt(7))


def test_item_flips_and_run_flips_are_counted_separately():
    r = compare_runs(side({"a": "00", "b": "10", "c": "10"}), side({"a": "11", "b": "01", "c": "00"}))
    assert (r.items_up, r.items_down) == (1, 1)  # b won one run and lost one, so the item didn't move
    assert (r.wins, r.losses) == (3, 2)


@pytest.mark.parametrize("wins,losses,p", [
    (0, 0, 1.0),
    (3, 3, 1.0),
    (5, 0, 2 / 32),
    (8, 2, 2 * (1 + 10 + 45) / 1024),
    (11, 5, 2 * (1 + 16 + 120 + 560 + 1820 + 4368) / 65536),
])
def test_exact_mcnemar(wins, losses, p):
    assert mcnemar_exact(wins, losses) == pytest.approx(p)
    assert mcnemar_exact(losses, wins) == pytest.approx(p)


def test_item_rates_by_hand_with_different_repeat_counts():
    # Base rates 1/4 and 0, arm rates 1 and 0. Differences 3/4 and 0: delta 3/8, SE 3/8, z 1.
    r = compare_items(side({"a": "1000", "b": "0000"}), side({"a": "11", "b": "00"}))
    assert (r.delta, r.se, r.z) == (pytest.approx(3 / 8), pytest.approx(3 / 8), pytest.approx(1))
    assert (r.base_runs, r.arm_runs, r.p) == (8, 4, None)


def test_report_says_when_a_rate_is_an_average_over_items():
    # Item a solves 1 run of 4 and b 0 of 1: the mean item rate is 12.5%, though 1 of 5 runs is 20%.
    base = side({"a": "1000", "b": "0"})
    assert "base 1/5 (mean item rate 12.50%)" in report(compare_items(base, base))
    assert "base 1/5 (20.00%)" in report(compare_runs(base, base))


def test_both_methods_agree_when_repeats_are_equal():
    rng = random.Random(1)
    draw = lambda: {(str(i), str(j)): rng.random() < 0.3 for i in range(20) for j in range(5)}  # noqa: E731
    base, arm = draw(), draw()
    runs, items = compare_runs(base, arm), compare_items(base, arm)
    assert runs.delta == pytest.approx(items.delta)
    assert runs.se == pytest.approx(items.se)


def test_simulated_noise_rarely_looks_like_a_win():
    # Simulated, seeded: two identical agents on 78 items x 10 repeats, with most items never solved. |z| >= 2 should be rare.
    rng = random.Random(20261127)
    rates = [0.0] * 44 + [rng.random() for _ in range(34)]
    draw = lambda: {(str(i), str(j)): rng.random() < p for i, p in enumerate(rates) for j in range(10)}  # noqa: E731
    results = [compare_runs(draw(), draw()) for _ in range(400)]
    assert sum(abs(r.z) >= 2 for r in results) / 400 < 0.09
    assert abs(sum(r.delta for r in results) / 400) < 0.002
    assert sum(keep(r, min_z=2, max_p=0.05) for r in results) / 400 < 0.05


def test_no_difference_at_all_has_no_z_and_is_dropped():
    same = side({"a": "10", "b": "00"})
    r = compare_runs(same, same)
    assert (r.delta, r.se, r.z, r.p) == (0, 0, None, 1.0)
    assert not keep(r, min_z=0)


def test_gate_needs_both_bars():
    # Four items gain one run each. Two more gain two and lose one, so every loss hides behind a win: high z, weak p.
    base = side({**{f"g{i}": "000" for i in range(4)}, **{f"m{i}": "100" for i in range(2)}, "z": "000"})
    arm = side({**{f"g{i}": "100" for i in range(4)}, **{f"m{i}": "011" for i in range(2)}, "z": "000"})
    r = compare_runs(base, arm)
    assert (r.wins, r.losses, r.items_up, r.items_down) == (8, 2, 6, 0)
    assert r.z > 2 and r.p > 0.10
    assert keep(r, min_z=2) and not keep(r, min_z=2, max_p=0.10)


def test_bad_input_is_refused():
    row = {"task": "a", "rep": 1, "resolved": True}
    with pytest.raises(ValueError, match="duplicate"):
        outcomes([row, dict(row, resolved=False)])
    with pytest.raises(ValueError, match="no 'resolved'"):
        outcomes([{"task": "a", "rep": 1}])
    with pytest.raises(ValueError, match="not true/false"):
        outcomes([dict(row, resolved="maybe")])
    with pytest.raises(ValueError, match="no .* pair"):
        compare_runs(side({"a": "1"}), side({"b": "1"}))


def test_command_line(tmp_path):
    def write(name, solved):
        rows = [{"cfg": "x", "task": f"t{i}", "rep": 1, "resolved": i < solved} for i in range(12)]
        (tmp_path / name).write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        return str(tmp_path / name)

    command = [sys.executable, "-m", "noisy_agent_evals.paired_compare", write("b.jsonl", 2), write("a.jsonl", 9),
               "--min-z", "2", "--max-p", "0.05", "--arm-where", "cfg=x"]
    out = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    assert "delta +58.33 points" in out and "runs won/lost 7/0  exact McNemar two-sided p 0.016" in out
    assert out.strip().endswith("KEEP")
