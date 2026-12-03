"""Chemistry: typed solvers, RDKit and PubChem.

Importing the package loads nothing: RDKit comes with ``smiles`` only, when a molecule
is drawn or described. Other modules import the names in ``_EXPORTS`` and ``subject``.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.modules.chemistry.request import extract_compound_name as extract_compound_name

# A compound named in a line ("draw caffeine"): images reads it to keep a structure request
# from the picture generator.
_EXPORTS = {"extract_compound_name": ("request", "extract_compound_name")}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(name)
    module_name, attribute = target
    value = getattr(import_module(f"app.modules.chemistry.{module_name}"), attribute)
    globals()[name] = value
    return value


# ``subject``: chemistry as the subject registry (services/subjects/registry) and the subject
# order (services/subjects/order) ask it: its verified block, its direct reply, its prompt
# copy, its follow-ups, its fences and its readers in the order.
_MODULE_EXPORTS = ("subject",)
