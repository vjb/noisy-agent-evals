"""The repositories and patches here are invented. Each test builds a tiny git repository, then checks which patch the
picker keeps and which filter decided."""
import subprocess
import sys

import pytest

from noisy_agent_evals import picker
from noisy_agent_evals.picker import change_size, pick

CALC = '''"""Small sums."""
import math


def area(radius):
    return math.pi * radius


def double(x):
    return x * 2
'''
FILES = {
    "calc/__init__.py": "",
    "calc/shapes.py": CALC,
    "docs/example.py": "from calc.shapes import area\n",
    "tests/test_shapes.py": "from calc.shapes import area, double\n\n\ndef test_double():\n    assert double(2) == 4\n\n\n"
                            "def test_area_zero():\n    assert area(0) == 0\n",
}
FIX = CALC.replace("math.pi * radius", "math.pi * radius ** 2")


def git(repo, *args):
    return subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=str(repo), check=True,
                          capture_output=True).stdout.decode()


class Repo:
    def __init__(self, path, files):
        self.path = path
        git(path, "init", "-q")
        self.write(files)
        git(path, "add", "-A")
        git(path, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "start")

    def write(self, files):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode())

    def patch(self, **files):
        """A diff that sets these files. Keys use __ for / and leave out .py."""
        self.write({name.replace("__", "/") + ".py": text for name, text in files.items()})
        git(self.path, "add", "-A")
        diff = git(self.path, "diff", "--cached")
        git(self.path, "reset", "-q", "--hard")
        return diff

    def pick(self, *patches):
        return pick(str(self.path), list(patches))


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path, FILES)


def decided_by(choice):
    """The first filter that left a single attempt."""
    return next(name for name, alive, _ in choice.steps if len(alive) == 1)


def test_strip_drops_empty_and_unusable_patches(repo):
    good = repo.patch(calc__shapes=FIX)
    stale = good.replace("return math.pi * radius\n", "return math.tau * radius\n")
    choice = repo.pick("", stale, good)
    assert (choice.index, decided_by(choice)) == (2, "strip")
    assert repo.pick("", stale) is None


def test_strip_removes_test_edits_from_the_chosen_patch(repo):
    cheat = repo.patch(calc__shapes=FIX, tests__test_shapes="def test_nothing():\n    pass\n")
    choice = repo.pick(cheat)
    assert "calc/shapes.py" in choice.patch and "tests/" not in choice.patch
    assert repo.pick(repo.patch(tests__test_shapes="def test_nothing():\n    pass\n")) is None


def test_source_prefers_a_code_change_over_a_comment(repo):
    comment = repo.patch(calc__shapes=CALC.replace("* 2", "* 2  # twice"))
    choice = repo.pick(comment, repo.patch(calc__shapes=FIX))
    assert (choice.index, decided_by(choice)) == (1, "source")


def test_library_beats_docs(repo):
    docs = repo.patch(docs__example="from calc.shapes import double\n")
    choice = repo.pick(docs, repo.patch(calc__shapes=FIX))
    assert (choice.index, decided_by(choice)) == (1, "library")


@pytest.mark.parametrize("broken", [FIX.replace("def area(radius):", "def area(radius:"), CALC.replace("math.pi", "PI")])
def test_static_rejects_syntax_errors_and_undefined_names(repo, broken):
    choice = repo.pick(repo.patch(calc__shapes=broken), repo.patch(calc__shapes=FIX))
    assert (choice.index, decided_by(choice)) == (1, "static")


def test_import_rejects_a_patch_that_breaks_a_working_import(repo):
    broken = repo.patch(calc__shapes=CALC.replace("import math\n", "import math\nfrom calc import missing\n"))
    choice = repo.pick(broken, repo.patch(calc__shapes=FIX))
    assert (choice.index, decided_by(choice)) == (1, "import")


def test_import_that_never_worked_is_not_held_against_a_patch(tmp_path):
    source = "import not_installed_anywhere\n\n\ndef f():\n    return 1\n"
    repo = Repo(tmp_path, {"mod.py": source})
    choice = repo.pick(repo.patch(mod=source.replace("return 1", "return 2")),
                       repo.patch(mod=source.replace("return 1", "return 1 + 2 + 3")))
    assert dict((name, alive) for name, alive, _ in choice.steps)["import"] == [0, 1]


def test_existing_tests_reject_a_regression_even_if_it_is_smaller(repo):
    regression = repo.patch(calc__shapes=CALC.replace("x * 2", "x * 3"))
    fix = repo.patch(calc__shapes=FIX)
    assert change_size(regression) <= change_size(fix)
    choice = repo.pick(regression, fix)
    assert (choice.index, decided_by(choice)) == (1, "tests")


def test_related_test_is_found_by_import_when_the_name_does_not_match(tmp_path):
    files = dict(FILES)
    files["tests/test_everything.py"] = files.pop("tests/test_shapes.py")
    repo = Repo(tmp_path, files)
    choice = repo.pick(repo.patch(calc__shapes=CALC.replace("x * 2", "x * 3")), repo.patch(calc__shapes=FIX))
    assert (choice.index, decided_by(choice)) == (1, "tests")


def test_a_hanging_patch_counts_as_breaking_its_tests(repo, monkeypatch):
    monkeypatch.setattr(picker, "TEST_FILE_SECONDS", 5)
    hang = repo.patch(calc__shapes=CALC.replace("return x * 2", "while True:\n        pass"))
    choice = repo.pick(hang, repo.patch(calc__shapes=FIX))
    assert (choice.index, decided_by(choice)) == (1, "tests")


def test_running_out_of_time_keeps_both_and_falls_through_to_size(repo, monkeypatch):
    monkeypatch.setattr(picker, "TEST_BUDGET_SECONDS", 0)
    choice = repo.pick(repo.patch(calc__shapes=CALC.replace("x * 2", "x * 3")), repo.patch(calc__shapes=FIX))
    assert (choice.index, decided_by(choice)) == (0, "rank")
    assert any(note == "ran out of time" for _, _, note in choice.steps)


def test_rank_takes_the_smaller_change_then_the_earlier_one(repo):
    big = repo.patch(calc__shapes=FIX.replace("def double", "def triple(x):\n    return x * 3\n\n\ndef double"))
    small = repo.patch(calc__shapes=FIX)
    assert repo.pick(big, small).index == 1
    assert repo.pick(small, small).index == 0


def test_rank_puts_agreement_before_size(repo):
    small = repo.patch(calc__shapes=CALC.replace("math.pi * radius", "math.pi * radius * 1"))
    agreed = repo.patch(calc__shapes=FIX.replace("def double", "def triple(x):\n    return x * 3\n\n\ndef double"))
    choice = repo.pick(small, agreed, agreed)
    assert change_size(small) < change_size(agreed)
    assert choice.index == 1
    assert "tests" not in [name for name, _, _ in choice.steps]


def test_crlf_files_survive(tmp_path):
    source = "def f():\r\n    return 1\r\n"
    repo = Repo(tmp_path, {"mod.py": source})
    patch = repo.patch(mod=source.replace("1", "2"))
    assert repo.pick(patch).patch == patch


def test_your_working_tree_is_left_alone(repo):
    patches = [repo.patch(calc__shapes=FIX), repo.patch(calc__shapes=CALC.replace("x * 2", "x + x"))]
    (repo.path / "calc" / "shapes.py").write_text("unsaved work", encoding="utf-8")
    repo.pick(*patches)
    assert (repo.path / "calc" / "shapes.py").read_text(encoding="utf-8") == "unsaved work"
    assert len(git(repo.path, "worktree", "list").splitlines()) == 1


def test_command_line(repo, tmp_path_factory):
    out = tmp_path_factory.mktemp("cli")
    names = []
    for number, text in enumerate(["", repo.patch(calc__shapes=FIX)]):
        names.append(str(out / f"{number}.patch"))
        (out / f"{number}.patch").write_bytes(text.encode())
    run = subprocess.run([sys.executable, "-m", "noisy_agent_evals.picker", str(repo.path), *names,
                          "--out", str(out / "chosen.patch")], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert (out / "chosen.patch").read_bytes() == (out / "1.patch").read_bytes()
    assert "rank     attempts left [2]" in run.stderr
