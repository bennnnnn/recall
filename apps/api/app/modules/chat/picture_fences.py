"""The fences the app draws a picture from: a curve, a figure, a scene or schematic, a chart,
a molecule (the phone's fence registry, ``lib/fence/registry.ts``). Their text is a
picture's data, never lines the student reads."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from pydantic import Field, TypeAdapter, ValidationError

from app.services.subjects.registry import TeachingSpec
from app.services.text.md_fence_scan import iter_fences

_TEACHING = TypeAdapter(Annotated[TeachingSpec, Field(discriminator="type")])

APP_PICTURES = frozenset(
    {"graph", "geometry", "simulation", "chart", "vega", "vega-lite", "plot", "smiles",
     "chemistry", "chem_scene", "molecule", "molecule3d", "mol3d", "3dmol"}
)  # fmt: skip
# The ones that draw a graph: a curve or a chart; every other one draws a diagram.
GRAPH_LANGS = frozenset({"graph", "plot", "chart", "vega", "vega-lite"})


# Corresponds to the visual layouts in TeachingCard. A summary,
# worked calculation or spoken description alone does not draw a diagram.
_VISUAL_CARDS = frozenset(
    {
        "place_value",
        "number_line_move",
        "fraction_bar",
        "fraction_line",
        "unit_circle",
        "histogram",
        "probability_tree",
        "counting",
    }
)


def teaching_picture(body: str) -> bool:
    try:
        spec = _TEACHING.validate_json(body)
    except ValidationError:
        return False
    if spec.type in ("array", "ten_frame"):
        return spec.requested
    return spec.type in _VISUAL_CARDS


def picture_languages(text: str) -> Iterator[str]:
    """Arithmetic shares its fence with ordinary working and text-only cards."""
    for fence in iter_fences(text):
        if not fence.closed:
            continue
        if fence.lang in APP_PICTURES or (
            fence.lang == "arithmetic" and teaching_picture(text[fence.body_start : fence.body_end])
        ):
            yield fence.lang
