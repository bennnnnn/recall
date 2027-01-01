"""Exact edge and joint probabilities for one or two finite draws."""

from __future__ import annotations

from fractions import Fraction

from app.modules.math.schemas.teaching import ProbabilityBranch, ProbabilityTreeSpec
from app.modules.math.tex_numbers import fraction_tex


def _branches(counts: dict[str, int], *, twice: bool, replace: bool) -> list[ProbabilityBranch]:
    total = sum(counts.values())
    branches = []
    mass = Fraction(0)
    for label, count in counts.items():
        first = Fraction(count, total)
        branch = ProbabilityBranch(label=label, probability=fraction_tex(first))
        if twice:
            for other, available in counts.items():
                left = available - int(not replace and other == label)
                edge = Fraction(left, total - int(not replace))
                mass += first * edge
                branch.children.append(
                    ProbabilityBranch(
                        label=f"{label}, {other}",
                        conditional=fraction_tex(edge),
                        probability=fraction_tex(first * edge),
                    )
                )
        else:
            mass += first
        branches.append(branch)
    return branches if mass == 1 else []


def probability_tree_spec(parts: list[str]) -> ProbabilityTreeSpec | None:
    """Read a closed teaching payload. No weights or answers come from the model."""
    goal = ""
    if parts in (["coin"], ["coins2"]):
        twice = parts == ["coins2"]
        counts = {"heads": 1, "tails": 1}
        replace = True
        speech = (
            "Two fair coin flips have four outcomes, each with probability 1/4."
            if twice
            else "A fair coin has two branches, heads and tails, each with probability 1/2."
        )
    elif parts == ["die"]:
        counts = {str(i): 1 for i in range(1, 7)}
        twice, replace = False, True
        speech = "A fair die has six branches, each with probability 1/6."
    elif len(parts) == 4 and parts[0] == "bag" and parts[1] in ("replace", "remove"):
        counts = {}
        for pair in parts[3].split(","):
            label, _, n = pair.partition(":")
            if (
                not label.isalpha()
                or len(label) > 12
                or label in counts
                or not n.isdecimal()
                or len(n) > 3
                or not 1 <= int(n) <= 200
            ):
                return None
            counts[label] = int(n)
        goal = parts[2]
        if not 2 <= len(counts) <= 3 or (goal and goal not in counts):
            return None
        twice, replace = True, parts[1] == "replace"
        speech = "Two draws with replacement." if replace else "Two draws without replacement."
    else:
        return None
    branches = _branches(counts, twice=twice, replace=replace)
    if not branches:
        return None
    # No event asked: the tree is the whole reply, with no answer card (docs/math.md).
    answer = ""
    if goal:
        target = next(b for b in branches if b.label == goal)
        leaf = next(c for c in target.children if c.label == f"{goal}, {goal}")
        leaf.selected = True
        answer = leaf.probability
        speech += (
            f" The probability of two {goal} draws is {target.probability} "
            f"times {leaf.conditional}, or {answer}."
        )
    return ProbabilityTreeSpec(branches=branches, answer=answer, speech=speech)
