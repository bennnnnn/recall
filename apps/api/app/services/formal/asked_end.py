"""An unknown the setup works out from the asked one: the asked one is on the way, not the end.

A setup's unknowns are the one asked and those on the way to it (``problem.Unknown``). "A
backpack is marked up 25% from its $40 cost, then discounted 20% from the marked price. What
is the selling price?" was set up as cost → marked price → selling price with the marked
price asked, and the server's rebuild carded P = $50 under a working that reached S = $40
(STEM QA, 2026-12-17). An unknown that only the asked value leads to is past it: the setup
went on to a value the question asks after the one it named.

``chain_end`` finds that value structurally, by the equations alone: an unknown that only one
equation holds is worked out from that equation and needed by no other, so it is peeled off
with its equation, and peeling repeats. When the peeled unknowns form one chain from the
asked value (each one's equation holds the one before it), its last is the setup's end. A
branch, or a peeled unknown the asked value never leads to, says nothing.
"""

from __future__ import annotations

from typing import Any

from app.services.formal.maths import Setup


def _free(equation: tuple[Any, Any]) -> set[Any]:
    left, right = equation
    return set(left.free_symbols | right.free_symbols)


def chain_end(setup: Setup, target: Any) -> Any | None:
    """The unknown at the end of the one chain the setup works out from ``target``, or None
    when nothing is worked out from it (or more than one chain is)."""
    unknowns = set(setup.unknowns) - {target}
    remaining = list(setup.equations)
    downstream: dict[Any, tuple[Any, Any]] = {}
    peeled = True
    while peeled:
        peeled = False
        for unknown in sorted(unknowns - downstream.keys(), key=str):
            holding = [equation for equation in remaining if unknown in _free(equation)]
            if len(holding) == 1:
                downstream[unknown] = holding[0]
                remaining.remove(holding[0])
                peeled = True
    chain: list[Any] = []
    current = target
    while True:
        after = [u for u, eq in downstream.items() if u not in chain and current in _free(eq)]
        if len(after) != 1:
            if len(after) > 1:
                return None  # a branch: two values worked out from one
            break
        current = after[0]
        chain.append(current)
    return chain[-1] if chain and set(chain) == set(downstream) else None
