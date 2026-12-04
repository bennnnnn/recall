"""Every name a lazy package exports loads: a table entry pointing at a module or attribute
that no longer exists fails here, not when a turn first reads it (``core/lazy_exports``)."""

from importlib import import_module
from types import ModuleType

import pytest

from app.tests.architecture.boundary_support import APP_ROOT

_LAZY_PACKAGES = sorted(
    ".".join(("app", *path.parent.relative_to(APP_ROOT).parts))
    for path in APP_ROOT.rglob("__init__.py")
    if "tests" not in path.relative_to(APP_ROOT).parts and "load_export(" in path.read_text()
)


def test_the_lazy_packages_are_found() -> None:
    assert "app.modules.chat" in _LAZY_PACKAGES


@pytest.mark.parametrize("package_name", _LAZY_PACKAGES)
def test_every_lazy_export_loads(package_name: str) -> None:
    package = import_module(package_name)
    for name in getattr(package, "_EXPORTS", {}):
        assert getattr(package, name) is not None, f"{package_name}.{name}"
    for module_name in getattr(package, "_MODULE_EXPORTS", ()):
        assert isinstance(import_module(f"{package_name}.{module_name}"), ModuleType)


def test_an_unknown_name_is_an_attribute_error() -> None:
    package = import_module("app.modules.chat")
    assert not hasattr(package, "no_such_export")
