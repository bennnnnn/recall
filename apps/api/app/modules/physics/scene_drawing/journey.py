"""Ordered legs whose lengths and headings the question states directly."""

import re

from app.modules.physics.scene_drawing.headings import Mention, stated_headings
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.services.law_binding.givens import Given


def displacement_legs(question: str) -> list[tuple[Given, Mention, str]] | None:
    if len(question) > 1000 or not re.search(r"\bdisplacements?\b", question, re.I):
        return None
    if re.search(
        r"\b(?:not|never|except|relative|difference|reverse\w*|return\w*|graph|plot|chart|or)\b",
        question,
        re.I,
    ):
        return None
    stated = Stated.of(question)
    givens = stated.left
    if not 2 <= len(givens) <= 5 or any(g.dimension != dimension_of("m") for g in givens):
        return None
    text = stated.text
    ends = [stated.after_at(g) for g in givens]
    directions = stated_headings(text, givens, ends)
    legs = []
    previous = None
    for given, end in zip(givens, ends, strict=True):
        headings = directions.get(given.start, [])
        if len(headings) != 1 or not headings[0].readable or not given.si or given.si <= 0:
            return None
        heading = headings[0]
        if heading.start < end or not re.fullmatch(
            r"\s*(?:due\s+|to the\s+)?", text[end : heading.start], re.I
        ):
            return None
        # Do not connect separate bodies, alternatives, or different origins.
        if previous is not None and not re.fullmatch(
            r"\s*,?\s*(?:(?:and\s+)?then\s+|and\s+|,\s*)", text[previous : given.start], re.I
        ):
            return None
        previous = heading.end
        legs.append((given, heading, text[heading.start : heading.end]))
    if not re.search(r"\bthen\b", text, re.I) and not re.search(
        r"\b(?:sum|resultant|net|total)\b", text, re.I
    ):
        return None
    return legs
