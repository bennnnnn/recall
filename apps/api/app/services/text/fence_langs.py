"""The fence tags several subjects and chat ask about, one list each (the phone's own table is
``lib/fence/registry.ts``)."""

from __future__ import annotations

# The tags a chart is written under.
CHART_LANGS = ("chart", "vega", "vega-lite", "plot")
# The pictures a solver draws: a scene or diagram, a curve, a figure.
SOLVED_PICTURE_LANGS = frozenset({"simulation", "graph", "geometry"})
