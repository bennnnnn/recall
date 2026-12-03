"""The subjects are named in one place: a new subject (biology) is added there and nowhere else.

The registered subjects are ``services.solving.SubjectName``; the turn's read calls maths
"maths", and its map to the registry's names is ``chat.decision.decider_read.READ_SUBJECTS``. Every
other set of the school subjects is built from one of the two (``get_args(SubjectName)``,
``frozenset(READ_SUBJECTS)``), so a subject added to them reaches each. A literal that lists
every subject again, or maps "maths" to "math" again, is a copy a new subject would miss.

A set of some subjects ("physics or chemistry") says something about those subjects, not
about all of them, and is left alone.
"""

from __future__ import annotations

import ast

from .boundary_support import APP_ROOT

_SUBJECT_WORDS = frozenset({"math", "maths", "physics", "chemistry"})
# The read's other choices (``turn_decision.Subject``), which a literal of the read's subjects
# may list beside them.
_READ_WORDS = _SUBJECT_WORDS | {"everyday", "money", "code"}
# The literals that are the vocabulary's owners, by file and the name they are assigned to.
_OWNERS = frozenset(
    {
        ("services/solving.py", "SubjectName"),
        ("modules/chat/decision/decider_read.py", "READ_SUBJECTS"),
        ("modules/chat/decision/turn_decision.py", "Subject"),
        # The order subjects are asked to show a line, each named once by its own test.
        ("services/subjects/dispatch.py", "SHOWING"),
    }
)


def _words(node: ast.expr) -> list[str] | None:
    """A collection literal's items when every one is a written string, else None."""
    if isinstance(node, ast.Dict):
        items: list[ast.expr | None] = [*node.keys, *node.values]
    elif isinstance(node, ast.Set | ast.List | ast.Tuple):
        items = list(node.elts)
    else:
        return None
    words = [
        item.value
        for item in items
        if isinstance(item, ast.Constant) and isinstance(item.value, str)
    ]
    return words if len(words) == len(items) else None


def _names_every_subject(words: list[str]) -> bool:
    named = set(words)
    return (
        named <= _READ_WORDS
        and {"physics", "chemistry"} <= named
        and bool(named & {"math", "maths"})
    )


def _maps_maths(node: ast.expr) -> bool:
    if not isinstance(node, ast.Dict):
        return False
    return any(
        isinstance(key, ast.Constant)
        and key.value == "maths"
        and isinstance(value, ast.Constant)
        and value.value == "math"
        for key, value in zip(node.keys, node.values, strict=True)
    )


def _owner_names(tree: ast.Module) -> dict[int, str]:
    """The id of each literal assigned at module level -> the name it is assigned to."""
    names: dict[int, str] = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target, value = statement.targets[0], statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            target, value = statement.target, statement.value
        else:
            continue
        if isinstance(target, ast.Name):
            for node in ast.walk(value):
                names[id(node)] = target.id
    return names


def test_no_module_writes_the_subject_list_again() -> None:
    copies: list[str] = []
    for path in sorted(APP_ROOT.rglob("*.py")):
        relative = path.relative_to(APP_ROOT).as_posix()
        if relative.startswith("tests/"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        owners = _owner_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.expr):
                continue
            words = _words(node)
            copy = (words is not None and _names_every_subject(words)) or _maps_maths(node)
            if copy and (relative, owners.get(id(node))) not in _OWNERS:
                copies.append(f"{relative}:{node.lineno}")
    assert not copies, copies
