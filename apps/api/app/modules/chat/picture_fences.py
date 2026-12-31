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


def picture_languages(text: str) -> Iterator[str]:
    """Arithmetic shares its fence with plain working. Only typed teaching cards draw."""
    for fence in iter_fences(text):
        if not fence.closed:
            continue
        if fence.lang in APP_PICTURES:
            yield fence.lang
        elif fence.lang == "arithmetic":
            try:
                spec = _TEACHING.validate_json(text[fence.body_start : fence.body_end])
            except ValidationError:
                continue
            # ArithmeticWorkBlock suppresses old automatically attached
            # pictures and bonds that only repeat the answer.
            if spec.type == "number_bond" or (
                spec.type in ("array", "ten_frame") and not spec.requested
            ):
                continue
            yield fence.lang
