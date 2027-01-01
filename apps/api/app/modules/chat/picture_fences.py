"""The fences the app draws a picture from: a curve, a figure, a scene or schematic, a chart,
a molecule (the phone's fence registry, ``lib/fence/registry.ts``). Their text is a
picture's data, never lines the student reads."""

from __future__ import annotations

import re

APP_PICTURES = frozenset(
    {"graph", "arithmetic", "geometry", "simulation", "chart", "vega", "vega-lite", "plot", "smiles",
     "chemistry", "chem_scene", "molecule", "molecule3d", "mol3d", "3dmol"}
)  # fmt: skip
# The ones that draw a graph: a curve or a chart; every other one draws a diagram.
GRAPH_LANGS = frozenset({"graph", "plot", "chart", "vega", "vega-lite"})
# An ```arithmetic fence is a picture when it is fraction bars, and working when it is a sum
# in columns, a fraction's steps or a long division.
_WRITTEN_WORK = re.compile(r'"type"\s*:\s*"(?:arithmetic|fraction|polynomial_division)"')


def draws_a_picture(lang: str, body: str) -> bool:
    """The fence is one of the app's pictures, not working laid out by the same card."""
    return lang in APP_PICTURES and not (lang == "arithmetic" and _WRITTEN_WORK.search(body))
