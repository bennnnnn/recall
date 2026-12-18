"""The sides of a worked statement: where "P(X=3) = 56 * 0.027 = 1.512" splits.

A statement relates its sides by its relation signs outside any bracket; one inside a bracket
names a quantity ("P(X=3)", "f(x=2)"). Split at every "=", the binomial working's "3)" was a
side and a correct product got "Check this step: … = 0), not 3)" (stem-math-b#90,
2026-12-03). The step check, the chain reader, the carry fix and the card's last-line check
split here. A wrapper round the whole statement (``\\boxed{…}``, ``\\mathbf{…}``) is no
bracket.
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
    bare = _unwrapped(segment)
    for match in RELATION.finditer(segment):
        for char in bare[done : match.start()]:
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth = max(0, depth - 1)
        done = match.start()
        if depth == 0:
            found.append(match)
    return found


# A wrapper that styles what it holds: its braces hold the statement, they name nothing.
_WRAPPER = re.compile(r"\\(?:boxed|mathbf|bm|bf|color\{[^{}]*\}|textcolor\{[^{}]*\})\s*\{")


def _unwrapped(segment: str) -> str:
    """``segment`` with each wrapper's opening and its closing brace blanked, same length:
    "\\boxed{d = 2.5 \\times 3.1 = 7.95}" relates d and its values (review of #2790)."""
    chars = list(segment)
    for match in _WRAPPER.finditer(segment):
        depth = 0
        for index in range(match.end() - 1, len(segment)):
            depth += (segment[index] == "{") - (segment[index] == "}")
            if depth == 0:
                chars[index] = " "
                break
        chars[match.start() : match.end()] = " " * (match.end() - match.start())
    _blank_edges(chars)
    return "".join(chars)


def _blank_edges(chars: list[str]) -> None:
    """A bracket round the whole statement ("(x = 2 * 3 = 7)"), and the closer a box left
    at the edge of its last statement ("b = 2 * 6 = 13}" of "\\boxed{a = …, b = …}"), are
    no part of a side (review of #2790)."""
    filled = [index for index, char in enumerate(chars) if not char.isspace()]
    if not filled:
        return
    first, last = filled[0], filled[-1]
    depth, closes_first = 0, None
    for index in range(first, last + 1):
        depth += (chars[index] in "({") - (chars[index] in ")}")
        if depth == 0 and closes_first is None:
            closes_first = index
    if chars[first] == "(" and closes_first == last:
        chars[first] = chars[last] = " "
    elif depth < 0 and chars[last] in ")}":
        chars[last] = " "


def statement_parts(segment: str, at: int, *, unwrap: bool = True) -> tuple[list[str], list[int]]:
    """A statement's sides around its relations, and where each starts (spaces off) in the
    reply; a wrapper round the statement is no part of a side ("7.95", not "7.95}")."""
    bounds = [0, *(edge for match in top_relations(segment) for edge in match.span())]
    bounds.append(len(segment))
    bare = _unwrapped(segment) if unwrap else segment
    parts = [bare[bounds[i] : bounds[i + 1]] for i in range(0, len(bounds), 2)]
    starts = [at + bounds[2 * i] + len(part) - len(part.lstrip()) for i, part in enumerate(parts)]
    return parts, starts


def names_a_value(head: str, name: re.Pattern[str]) -> bool:
    """``head`` (spaces off) names one value: a ``name`` ("v_{y}"), or one with its bracketed
    argument ("P(X=3)", "f(2)"), whose card is held to its working like any other's
    (review of #2790)."""
    # The argument holds a letter or a relation ("v(t)", "P(X=3)"); "m(9.8)" is m times 9.8.
    return name.fullmatch(head) is not None or (
        re.fullmatch(rf"(?:{name.pattern})\((?=[^()]*[A-Za-z=<>])[^()]*\)", head) is not None
    )


def plain_name(tex: str) -> str:
    """A name without its spacing, braces and upright wrapper: "K_{\\text{rot}}" is K_rot."""
    compact = re.sub(r"\\(?:text|mathrm)\{([^{}]*)\}", r"\1", tex.replace(" ", ""))
    return compact.replace("{", "").replace("}", "")
