"""Take roots of an isolated power, in the domain used for its answer."""

from typing import Any

from sympy import Abs, Eq, latex, simplify, solve, sqrt

from app.modules.math.solve.key_step import KeyStep, canonical_root_formula
from app.modules.math.solve.root_latex import compact_root_answer_lines

_ROOT_LABEL = "Take the square root of both sides"


def power_root_steps(var: Any, degree: int, radicand: Any, roots: tuple[Any, ...]) -> list[KeyStep]:
    if degree > 2:
        return _real_or_complex_roots(var, degree, radicand, roots)
    steps: list[KeyStep] = []
    if not getattr(radicand, "is_number", False) or not radicand.is_number:
        return steps
    if radicand < 0:
        steps.append(
            KeyStep(
                label="Take square roots of both sides",
                formula=rf"{latex(var)} = \pm \sqrt{{{latex(radicand)}}}",
            )
        )
        # Raw sqrt() puts i in the numerator. The chip uses the canonical
        # conjugate form, so the last step has to come from that formatter.
        solutions = solve(Eq(var**2, radicand), var)

        lines = compact_root_answer_lines(str(var), solutions)
        if lines:
            formula = lines[0] if len(lines) == 1 else r" \text{ or } ".join(lines)
            steps.append(KeyStep(label="Simplify", formula=formula))
        return steps
    # The root operation, then any reduction as its own final step, so the last
    # line matches the answer chip without hiding the root that produced it.
    if radicand == 0:
        steps.append(KeyStep(label=_ROOT_LABEL, formula=rf"{latex(var)} = \pm \sqrt{{0}}"))
        steps.append(KeyStep(label="Simplify", formula=rf"{latex(var)} = 0"))
        return steps
    written = rf"\sqrt{{{latex(radicand)}}}"
    steps.append(KeyStep(label=_ROOT_LABEL, formula=rf"{latex(var)} = \pm {written}"))
    reduced = latex(simplify(sqrt(radicand)))
    if reduced != written:
        steps.append(KeyStep(label="Simplify", formula=rf"{latex(var)} = \pm {reduced}"))
    return steps


def _real_or_complex_roots(
    var: Any, degree: int, value: Any, roots: tuple[Any, ...]
) -> list[KeyStep]:
    name = latex(var)
    reduced = canonical_root_formula(var, list(roots))
    if any(root.is_real is not True for root in roots):
        # All branches of z^n = r exp(i theta), including the negative real axis.
        parameter = "k" if name != "k" else "j"
        angle = rf"(2{parameter}+1)\pi" if value.is_negative else rf"2{parameter}\pi"
        return [
            KeyStep(
                label="Write the roots in polar form",
                formula=(
                    rf"{name} = \sqrt[{degree}]{{{latex(Abs(value))}}} "
                    rf"e^{{i\frac{{{angle}}}{{{degree}}}}}"
                    rf",\quad {parameter}=0,1,\ldots,{degree - 1}"
                ),
            ),
            KeyStep(label="Use each angle to write the roots", formula=reduced),
        ]
    # Both roots of an even power are taken, though the equation rejects one of them.
    signs = r"\pm " if degree % 2 == 0 and value.is_positive else ""
    formula = rf"{name} = {signs}\sqrt[{degree}]{{{latex(value)}}}"
    label = "Take both real roots" if signs else "Take the real root of both sides"
    steps = [KeyStep(label=label, formula=formula)]
    if reduced != formula:
        kept = signs and len(roots) == 1
        label = "Keep the root the original equation allows" if kept else "Simplify"
        steps.append(KeyStep(label=label, formula=reduced))
    return steps
