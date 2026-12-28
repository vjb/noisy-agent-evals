"""Choose one patch from two or more attempts at the same issue, without seeing the hidden tests.

    python -m noisy_agent_evals.picker REPO attempt1.patch attempt2.patch [--base REF] [--out chosen.patch]

Filters run in a fixed order. Each one only removes a patch when a better one remains, so a patch that applies is never
thrown away for nothing. No model is involved.

  1. strip      drop edits to tests and config; drop a patch that is then empty or doesn't apply
  2. source     prefer patches that change real source code, not only comments, tests or other files
  3. library    prefer patches that touch library code over ones that only touch docs or examples
  4. static     prefer patches whose files parse and use no new undefined names
  5. import     prefer patches that don't break an import that worked before
  6. tests      if no two patches make the same change, keep those that break the fewest passing tests, looking at the
                two closest existing test files
  7. rank       most common change, then most common set of files, then smallest, then earliest

Filters 5 and 6 RUN CODE from the repository and the patches. Use a sandbox for anything you don't trust. The work
happens in a temporary git worktree, so your own working tree isn't touched.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field

from .static_check import problems

TEST = re.compile(r"(^|/)(tests?|testing)(/|$)|(^|/)test_[^/]*$|_test\.py$|(^|/)conftest\.py$")
CONFIG = {"pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml"}
SIDE_DIRS = {"docs", "docs_src", "examples", "benchmarks"}
# A comment starts at a # outside string literals.
COMMENT = re.compile(r"""^((?:[^#"'\\]|\\.|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')*)#.*""")
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@")
DEFINITION = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)")

IMPORT_SECONDS = 10
TEST_FILE_SECONDS = 20
TEST_BUDGET_SECONDS = 60


# ---- reading patches ----

def file_sections(patch):
    """[(path, that file's part of the patch)]"""
    parts = re.split(r"(?m)^(?=diff --git )", patch)
    return [(m.group(1), part) for part in parts for m in [re.match(r"diff --git a/.+? b/(.+)", part)] if m]


def is_test(path):
    return bool(TEST.search(path))


def strip_tests_and_config(patch):
    """The grader supplies its own tests, so edits to tests or test settings can't count."""
    return "".join(part for path, part in file_sections(patch)
                   if not is_test(path) and path.rsplit("/", 1)[-1] not in CONFIG)


def changed_files(patch):
    return tuple(sorted({path for path, _ in file_sections(patch)}))


def source_files(patch):
    return [path for path in changed_files(patch) if path.endswith(".py") and not is_test(path)]


def changed_lines(patch, sign):
    """Added or removed lines, without comments, trailing space and blank lines."""
    lines = (COMMENT.sub(r"\1", line[1:]).rstrip() for line in patch.splitlines()
             if line.startswith(sign) and not line.startswith(sign * 3))
    return [line for line in lines if line]


def changes_code(patch):
    """False if the removed and added lines are the same code. Indentation counts; comments don't."""
    return Counter(changed_lines(patch, "-")) != Counter(changed_lines(patch, "+"))


def change_key(patch):
    """Two attempts make the same change if they touch the same files and swap the same code, ignoring whitespace."""
    squeeze = lambda sign: tuple(re.sub(r"\s+", "", line) for line in changed_lines(patch, sign))  # noqa: E731
    return changed_files(patch), squeeze("-"), squeeze("+")


def change_size(patch):
    """Code tokens added plus code tokens removed, after cancelling the ones on both sides."""
    if not changes_code(patch):
        return 0
    count = lambda sign: Counter(re.findall(r"[A-Za-z_]\w*|\d+|[^\s\w]", "\n".join(changed_lines(patch, sign))))  # noqa: E731
    old, new = count("-"), count("+")
    return max(1, sum((old - new).values()) + sum((new - old).values()))


def old_positions(patch):
    """(file, line number before the change) for each removed line and each insertion point."""
    found = set()
    for path, part in file_sections(patch):
        at = None
        for line in part.splitlines():
            hunk = HUNK.match(line)
            if hunk:
                at = int(hunk.group(1))
            elif at is None:
                continue
            elif line.startswith("+"):
                found.add((path, at))
            else:
                if line.startswith("-"):
                    found.add((path, at))
                at += 1
    return found


# ---- a throwaway copy of the repository ----

class Tree:
    def __init__(self, path, base):
        self.path, self.base = path, base
        self.env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.join(path, "src"), path]),
                        PYTHONDONTWRITEBYTECODE="1")  # stale .pyc files could hide a patch applied within a second

    def git(self, *args, patch=None):
        """Bytes in and out, so CRLF files survive."""
        run = subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=self.path, capture_output=True,
                             input=None if patch is None else patch.encode("utf-8", "surrogateescape"))
        return run.returncode, run.stdout.decode("utf-8", "surrogateescape")

    def reset(self):
        self.git("reset", "-q", "--hard", self.base)
        self.git("clean", "-fdxq")

    def apply(self, patch):
        """Reset, then apply. False if the patch doesn't apply."""
        self.reset()
        return self.git("apply", "--whitespace=nowarn", "-", patch=patch)[0] == 0

    def read(self, path):
        try:
            with open(os.path.join(self.path, path), encoding="utf-8", errors="replace") as handle:
                return handle.read()
        except OSError:
            return None

    def python(self, *args, timeout):
        """The finished process, or None if it ran out of time."""
        try:
            return subprocess.run([sys.executable, *args], cwd=self.path, env=self.env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            return None


@contextmanager
def worktree(repo, base):
    parent = tempfile.mkdtemp(prefix="picker-")
    path = os.path.join(parent, "tree")
    made = subprocess.run(["git", "-c", "core.autocrlf=false", "worktree", "add", "-q", "--detach", path, base],
                          cwd=repo, capture_output=True, text=True)
    try:
        if made.returncode != 0:
            raise ValueError(f"can't check out {base!r} in {repo!r}: {made.stderr.strip()}")
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True).stdout.strip()
        yield Tree(path, commit)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", path], cwd=repo, capture_output=True)
        shutil.rmtree(parent, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=repo, capture_output=True)


# ---- checks that need the tree ----

def passes_static_check(tree, patch):
    paths = source_files(patch)
    tree.reset()
    before = {path: tree.read(path) for path in paths}
    tree.apply(patch)
    after = {path: tree.read(path) for path in paths}  # None if the patch deletes the file
    return not any(problems(after[path], before[path]) for path in paths if after[path] is not None)


def module_name(path):
    parts = path[:-3].split("/")
    if parts[0] == "src" and len(parts) > 1:
        parts = parts[1:]
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts and all(part.isidentifier() for part in parts) else None


def imports(tree, module):
    run = tree.python("-c", f"import {module}", timeout=IMPORT_SECONDS)
    return run is not None and run.returncode == 0


def breaks_imports(tree, patch):
    """Changed modules that import before the patch and not after it. Ones that never imported here prove nothing."""
    tree.reset()
    modules = {name for name in map(module_name, source_files(patch)) if name}
    working = [name for name in sorted(modules) if imports(tree, name)]
    if not working:
        return []
    tree.apply(patch)
    return [name for name in working if not imports(tree, name)]


def nearest_tests(tree, patches):
    """Up to two existing test files: first by name (test_<module>.py), then those that import a changed module and
    mention a function or class the patches touch."""
    tree.reset()
    listed = [path for path in tree.git("ls-files", "*.py")[1].splitlines() if is_test(path)]
    sources = list(dict.fromkeys(path for patch in patches for path in source_files(patch)))
    chosen = []
    for path in sources:
        stem = os.path.basename(path)[:-3].lstrip("_")
        names = (f"test_{stem}.py", f"test__{stem}.py", f"{stem}_test.py")
        match = next((test for test in listed if os.path.basename(test) in names), None)
        if match and match not in chosen:
            chosen.append(match)
    if len(chosen) >= 2:
        return chosen[:2]

    symbols = set()
    for patch in patches:
        for line in patch.splitlines():
            found = DEFINITION.match(line[1:]) if line[:1] in "+- " and not line.startswith(("+++", "---")) else None
            if found:
                symbols.add(found.group(1))
        for path, number in old_positions(patch):  # the function or class each edit sits in
            lines = (tree.read(path) or "").splitlines() if path in sources else []
            for line in reversed(lines[:number]):
                found = DEFINITION.match(line)
                if found:
                    symbols.add(found.group(1))
                    break
    symbols = {name for name in symbols if len(name) >= 3 and not name.startswith("__")}
    modules = [name for name in map(module_name, sources) if name]
    scored = []
    for test in listed:
        if test in chosen or os.path.basename(test) == "conftest.py" or SIDE_DIRS & set(test.split("/")):
            continue
        text = tree.read(test) or ""
        imported = 0
        for name in modules:
            package, _, last = name.rpartition(".")
            imported += bool(re.search(rf"\b(from|import)\s+{re.escape(name)}\b", text) or (
                package and re.search(rf"\bfrom\s+{re.escape(package)}\s+import\b.*\b{last}\b", text)))
        mentioned = sum(bool(re.search(rf"\b{name}\b", text)) for name in symbols)
        if imported and mentioned:
            scored.append((-mentioned, -imported, len(text), test))
    return (chosen + [entry[-1] for entry in sorted(scored)])[:2]


def passing_tests(tree, test_file, seconds):
    """Test ids that pass on the current tree. Running past the per-file limit counts as nothing passing; None means
    the shared budget cut it short, so there is no answer."""
    run = tree.python("-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-v", "--tb=no", test_file,
                      timeout=min(seconds, TEST_FILE_SECONDS))
    if run is None:
        return set() if seconds >= TEST_FILE_SECONDS else None
    return set(re.findall(r"^(\S+::.+?) PASSED", run.stdout, re.M))


def broken_test_counts(tree, patches, tests):
    """How many passing tests each patch breaks, or None if time ran out."""
    deadline = time.monotonic() + TEST_BUDGET_SECONDS

    def run_all():
        found = {}
        for test in tests:
            left = deadline - time.monotonic()
            found[test] = passing_tests(tree, test, left) if left > 1 else None
            if found[test] is None:
                return None
        return set().union(*found.values())

    tree.reset()
    before = run_all()
    counts = []
    for patch in patches:
        if before is None:
            return None
        tree.apply(patch)
        after = run_all()
        if after is None:
            return None
        counts.append(len(before - after))
    return counts


# ---- the picker ----

@dataclass
class Choice:
    index: int  # position in the input list, from 0
    patch: str  # the chosen patch, with edits to tests and config removed
    steps: list = field(default_factory=list)  # (filter, positions still in the running, note)


def pick(repo, patches, base="HEAD"):
    """The best of `patches`, or None if none of them has a usable change."""
    with worktree(repo, base) as tree:
        steps = []
        alive = {}
        for index, patch in enumerate(patches):
            kept = strip_tests_and_config(patch)
            if kept and tree.apply(kept):
                alive[index] = kept
        steps.append(("strip", list(alive), ""))
        if not alive:
            return None

        def prefer(name, good, note=""):
            nonlocal alive
            if good:
                alive = {index: alive[index] for index in alive if index in good}
            steps.append((name, list(alive), note if good else "no patch passed, so none was dropped"))

        prefer("source", [i for i, p in alive.items() if source_files(p) and changes_code(p)])
        prefer("library", [i for i, p in alive.items()
                           if any(not SIDE_DIRS & set(path.split("/")[:-1]) for path in source_files(p))])
        prefer("static", [i for i, p in alive.items() if passes_static_check(tree, p)])
        if len(alive) > 1:
            prefer("import", [i for i, p in alive.items() if not breaks_imports(tree, p)])

        same_change = Counter(change_key(p) for p in alive.values())
        if len(alive) > 1 and max(same_change.values()) == 1:
            tests = nearest_tests(tree, list(alive.values()))
            counts = broken_test_counts(tree, list(alive.values()), tests) if tests else None
            if counts is None:
                steps.append(("tests", list(alive), "ran out of time" if tests else "no related test file found"))
            else:
                prefer("tests", [i for i, n in zip(alive, counts) if n == min(counts)],
                       f"{', '.join(tests)}: passing tests broken {counts}")

    same_change = Counter(change_key(p) for p in alive.values())
    same_files = Counter(changed_files(p) for p in alive.values())
    # Size uses the patch as submitted, so an attempt that also edited tests pays for it.
    size = {i: change_size(patches[i]) for i in alive}
    best = min(alive, key=lambda i: (-same_change[change_key(alive[i])], -same_files[changed_files(alive[i])], size[i], i))
    steps.append(("rank", [best], f"code tokens changed {list(size.values())}"))
    return Choice(best, alive[best], steps)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo")
    parser.add_argument("patches", nargs="+", help="git diffs against BASE, in the order they were made")
    parser.add_argument("--base", default="HEAD", help="commit the patches were made on (default: HEAD)")
    parser.add_argument("--out", help="write the chosen patch here instead of standard output")
    a = parser.parse_args(argv)
    texts = []
    for path in a.patches:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
            texts.append(handle.read())
    try:
        choice = pick(a.repo, texts, a.base)
    except ValueError as error:
        raise SystemExit(f"error: {error}")
    if choice is None:
        raise SystemExit("no attempt has a usable change")
    for name, alive, note in choice.steps:
        print(f"{name:8} attempts left {[i + 1 for i in alive]}  {note}".rstrip(), file=sys.stderr)
    data = choice.patch.encode("utf-8", "surrogateescape")
    if a.out:
        with open(a.out, "wb") as handle:
            handle.write(data)
    else:
        sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
