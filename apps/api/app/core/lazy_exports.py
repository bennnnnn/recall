"""A lazy package's surface: each exported name loads its module the first time it is read.

A package's ``__getattr__`` hands its table here, so importing the package (or one of its
light submodules) loads nothing the caller did not ask for.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, MutableMapping
from importlib import import_module
from typing import Any


def load_export(
    package: str,
    name: str,
    exports: Mapping[str, str | tuple[str, str]],
    namespace: MutableMapping[str, Any],
    *,
    modules: Collection[str] = (),
) -> Any:
    """The package's export ``name``: a submodule listed in ``modules``, or the attribute its
    ``exports`` entry names (a module, or a module and an attribute). The value is kept in the
    package's ``namespace``, so the next read never comes back here; any other name is an
    ``AttributeError``."""
    if name in modules:
        value = import_module(f"{package}.{name}")
    else:
        target = exports.get(name)
        if target is None:
            raise AttributeError(name)
        module_name, attribute = target if isinstance(target, tuple) else (target, name)
        value = getattr(import_module(f"{package}.{module_name}"), attribute)
    namespace[name] = value
    return value
