"""A root ``services/`` file serves two owners, or says why (code-health audit ARCH-03).

CLAUDE.md keeps the ``services/`` root for code that is genuinely cross-cutting, yet ten
root files had one importer, seven of them chat's. A root file that only one owner
imports (a module, a layer such as ``background``, or another root file) belongs in
that owner; one that stays says why here.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

from .boundary_support import APP_ROOT

_SERVICES = APP_ROOT / "services"
# The groups of shared leaves (structure audit S2-5): each file in them is held to the
# same rule as a root file, named ``stem.workout``.
_LEAF_GROUPS = ("stem", "text", "time")
# Leaf -> why it stays with one owner.
_ONE_OWNER = {
    "stem.given_names": "workout's where line, split from it for size",
    "stem.remark_after_answer": "answer_fence's card value and the remark under it, split for size",
    "stem.restated": "answer_fence's check that what follows its values says them again, for size",
    "stem.rounding_asks": "school_rounding's precision asks in the other app languages, apart",
}


def _leaf(module: str) -> str | None:
    """``app.services.stem.workout`` -> ``stem.workout``; a root file -> its name."""
    parts = module.split(".")
    if parts[:2] != ["app", "services"] or len(parts) < 3:
        return None
    if parts[2] in _LEAF_GROUPS and len(parts) >= 4:
        return f"{parts[2]}.{parts[3]}"
    return parts[2]


def _owner(path: Path) -> str:
    parts = path.relative_to(APP_ROOT).parts
    if parts[0] == "modules":
        return f"modules.{parts[1]}"
    if parts[0] == "services":
        if len(parts) > 2 and parts[1] in _LEAF_GROUPS:
            return f"services.{parts[1]}.{path.stem}"
        return f"services.{parts[1] if len(parts) > 2 else path.stem}"
    return parts[0] if len(parts) > 1 else path.stem


def _leaves() -> set[str]:
    roots = {path.stem for path in _SERVICES.glob("*.py") if path.stem != "__init__"}
    grouped = {
        f"{group}.{path.stem}"
        for group in _LEAF_GROUPS
        for path in (_SERVICES / group).glob("*.py")
        if path.stem != "__init__"
    }
    return roots | grouped


def _root_owners() -> dict[str, set[str]]:
    leaves = _leaves()
    owners: dict[str, set[str]] = {name: set() for name in leaves}
    found: dict[str, set[str]] = defaultdict(set)
    for path in APP_ROOT.rglob("*.py"):
        if "tests" in path.relative_to(APP_ROOT).parts:
            continue
        me = _owner(path)
        for node in ast.walk(ast.parse(path.read_text())):
            modules: list[str] = []
            if isinstance(node, ast.ImportFrom) and node.module in {
                "app.services",
                *(f"app.services.{group}" for group in _LEAF_GROUPS),
            }:
                modules = [f"{node.module}.{alias.name}" for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "app.services."
            ):
                modules = [node.module or ""]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            for module in modules:
                name = _leaf(module)
                if name in leaves and me != f"services.{name}":
                    found[name].add(me)
    owners.update(found)
    return owners


def test_services_root_files_serve_two_owners() -> None:
    single = {name for name, owners in _root_owners().items() if len(owners) < 2}
    unexplained = sorted(single - set(_ONE_OWNER))
    assert not unexplained, f"move these into their one owner, or say why here: {unexplained}"
    stale = sorted(set(_ONE_OWNER) - single)
    assert not stale, f"these serve two owners now or are gone: {stale}"
