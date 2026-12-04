"""The sides of a worked statement: where "P(X=3) = 56 * 0.027 = 1.512" splits.

A statement relates its sides by its relation signs outside any bracket; one inside a bracket
names a quantity ("P(X=3)", "f(x=2)"). Split at every "=", the binomial working's "3)" was a
side and a correct product got "Check this step: … = 0), not 3)" (stem-math-b#90,
2026-12-03). The step check, the chain reader, the carry fix and the card checks all split
here.
"""

from __future__ import annotations

import re

RELATION = re.compile(r"\\approx|≈|=")


def top_relations(segment: str) -> list[re.Match[str]]:
    """The relation signs a statement relates its sides by: none inside a bracket. In
    "P(X=3) = 0.254" the "=" of X=3 names the probability; split there, "3)" was a side and
    a correct product got "Check this step: ... = 0), not 3)" (live, 2026-12-03, m-b#90)."""
    found: list[re.Match[str]] = []
    depth, done = 0, 0
    for match in RELATION.finditer(segment):
        for char in segment[done : match.start()]:
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth = max(0, depth - 1)
        done = match.start()
        if depth == 0:
            found.append(match)
    return found


def statement_parts(segment: str, at: int) -> tuple[list[str], list[int]]:
    """A statement's sides around its relations, and where each starts (spaces off) in the
    reply."""
    bounds = [0, *(edge for match in top_relations(segment) for edge in match.span())]
    bounds.append(len(segment))
    parts = [segment[bounds[i] : bounds[i + 1]] for i in range(0, len(bounds), 2)]
    starts = [at + bounds[2 * i] + len(part) - len(part.lstrip()) for i, part in enumerate(parts)]
    return parts, starts


def names_a_value(head: str, name: re.Pattern[str]) -> bool:
    """``head`` (spaces off) names one value: a ``name`` ("v_{y}"), or one with its bracketed
    argument ("P(X=3)", "f(2)"), whose card is held to its working like any other's
    (review of #2790)."""
    return name.fullmatch(head) is not None or (
        re.fullmatch(rf"(?:{name.pattern})\([^()]*\)", head) is not None
    )
