"""Does a Python file still parse, and did an edit introduce a name nothing defines?

The name check is deliberately loose: it treats every name bound anywhere in the file as defined, so it misses scope
mistakes but rarely rejects good code.
"""
import ast
import builtins

ALWAYS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__all__", "__path__", "__package__", "__spec__",
                               "__class__"}


def parse(source):
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError):
        return None


def undefined_names(tree):
    known, used = set(ALWAYS), set()
    for node in ast.walk(tree):
        kind = type(node).__name__
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if any(alias.name == "*" for alias in node.names):
                return set()  # anything could be defined
            known.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            known.add(node.name)
        elif isinstance(node, ast.arg):
            known.add(node.arg)
        elif isinstance(node, ast.Name):
            (used if isinstance(node.ctx, ast.Load) else known).add(node.id)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            known.update(node.names)
        elif isinstance(node, ast.ExceptHandler) or kind in ("TypeVar", "ParamSpec", "TypeVarTuple", "MatchAs", "MatchStar"):
            if node.name:
                known.add(node.name)
        elif kind == "MatchMapping" and node.rest:
            known.add(node.rest)
    return used - known


def problems(source, before=None):
    """Problems in `source`. Names the old version already used are ignored: they may be defined at run time."""
    tree = parse(source)
    if tree is None:
        return ["does not parse"]
    missing = undefined_names(tree)
    old = parse(before) if before is not None else None
    if old is not None:
        missing -= {node.id for node in ast.walk(old) if isinstance(node, ast.Name)}
    return [f"{name} is not defined" for name in sorted(missing)]
