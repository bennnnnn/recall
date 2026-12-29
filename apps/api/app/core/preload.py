"""Every module of a package, loaded before the server takes its first request.

Many modules are imported where they are used, so the first reply after a start loaded 45 of
them inside its finalize passes, on the event loop: about a second on a slow machine, which is
one pass's whole budget (``finalize_step_seconds``), and a pass past it is dropped.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Iterable


def load_packages(names: Iterable[str]) -> None:
    for name in names:
        package = importlib.import_module(name)
        for module in pkgutil.walk_packages(package.__path__, f"{name}."):
            if not module.name.endswith(".__main__"):
                importlib.import_module(module.name)
