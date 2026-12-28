import copy
import json
import subprocess
import sys

from noisy_agent_evals.recompute import DATA, headline_problems, later_experiments, replay


def test_replay_rows_give_the_recorded_result():
    r = replay()
    assert (r.items, r.base_runs, r.base_solved, r.arm_solved) == (83, 415, 65, 66)
    assert (r.wins, r.losses, r.p) == (1, 0, 1.0)


def test_headline_check_catches_a_wrong_number():
    recorded = json.loads((DATA / "headline_recorded.json").read_text(encoding="utf-8"))
    assert headline_problems(recorded) == []
    for field, wrong in (("first_version", [178, 780]), ("z", 2.9), ("se", 1.2), ("tasks_up_down", [19, 9])):
        changed = copy.deepcopy(recorded)
        changed["sets"]["A+B"][field] = wrong
        assert headline_problems(changed), field


def test_later_experiments_are_consistent():
    rows = later_experiments()
    assert len({row["id"] for row in rows}) == 39
    for row in rows:
        if row["se_points"] and row["z"]:
            assert abs(float(row["delta_points"]) / float(row["se_points"]) - float(row["z"])) < 0.03, row["id"]


def test_command():
    run = subprocess.run([sys.executable, "-m", "noisy_agent_evals.recompute"], capture_output=True, text=True)
    assert run.returncode == 0 and "NOT recomputed" in run.stdout
