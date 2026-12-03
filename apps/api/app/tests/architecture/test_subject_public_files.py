"""A subject's public files are its adapter and its HTTP-facing files, never its internals.

The subject order once reached chemistry's request cues, species and extractor and maths'
intent readers, and passed the public-surface rule only because each subject's
``__init__`` listed those internals as public (structure audit S1-6, 2026-12-01). A rule
the order needs from a subject is the subject's to state, in its adapter's file
(``subject.py``); a name another module needs is one of the package's ``_EXPORTS``.
"""

from __future__ import annotations

import ast
from typing import get_args

from app.services.solving import SubjectName
from app.tests.architecture.boundary_support import APP_ROOT

_SUBJECT_PUBLIC_FILES = frozenset({"subject", "schemas", "api", "service"})


def _module_exports(subject: str) -> tuple[str, ...]:
    init = APP_ROOT / "modules" / subject / "__init__.py"
    for node in ast.parse(init.read_text()).body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(t, ast.Name) and t.id == "_MODULE_EXPORTS" for t in node.targets):
            value = ast.literal_eval(node.value)
            return tuple(value)
    return ()


def test_a_subject_declares_only_its_adapter_and_http_files_public() -> None:
    widened = {
        subject: sorted(set(_module_exports(subject)) - _SUBJECT_PUBLIC_FILES)
        for subject in get_args(SubjectName)
    }
    assert {subject: extra for subject, extra in widened.items() if extra} == {}
