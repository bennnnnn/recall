"""The fences the app draws a picture from: a curve, a figure, a scene or schematic, a chart,
a molecule (the phone's fence registry, ``lib/fence/registry.ts``). Their text is a
picture's data, never lines the student reads."""

from __future__ import annotations

APP_PICTURES = frozenset(
    {"graph", "arithmetic", "geometry", "simulation", "chart", "vega", "vega-lite", "plot", "smiles",
     "chemistry", "chem_scene", "molecule", "molecule3d", "mol3d", "3dmol"}
)  # fmt: skip
# The ones that draw a graph: a curve or a chart; every other one draws a diagram.
GRAPH_LANGS = frozenset({"graph", "plot", "chart", "vega", "vega-lite"})
