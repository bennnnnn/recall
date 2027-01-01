""" "What if the coefficient was 2?" after a solved equation: that equation, rebuilt.

The follow-up names one part of the last equation and a new number for it. The
part is changed and the rest kept, so the solver answers the new equation in the
same verified layout instead of the model guessing at it.

- coefficient (of x), the x coefficient, the leading coefficient
- the constant (term), the number added
- the right side, the other side, or "it equalled 4"

A problem with no equation ("convert 5 miles to km") takes a new amount of one of its
units instead: "what if I convert 10 miles instead?".
"""

from __future__ import annotations

import re

from sympy import Rational, sstr

from app.modules.math.solve.declines import sympy_decline
from app.modules.math.solve.parse import parse_expression

_NUMBER = r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+|\s*/\s*\d+)?"
_CHANGE = re.compile(
    r"^(?:(?:and|so|ok(?:ay)?|now|then)[ ,]+)*what\s+if\s+(?:the\s+)?"
    r"(?:(?P<coefficient>(?:leading\s+)?coefficient(?:\s+of\s+(?P<of>[a-z]))?|(?P<var>[a-z])\s+coefficient)"
    r"|(?P<constant>constant(?:\s+term)?|number\s+added)"
    r"|(?P<right>right(?:[\s-]+hand)?\s+side|other\s+side|answer\s+side)"
    r"|(?P<equals>it))\s+"
    r"(?:was|were|is|became|changed\s+to|equall?ed|was\s+equal\s+to|=)\s*"
    rf"(?P<value>{_NUMBER})\s*(?:instead)?$",
    re.IGNORECASE,
)


def replace_expression_part(problem: str, given: str, new: str) -> str | None:
    """Only a complete scalar may be exchanged for a scalar.

    A model can point to a whole term when the student changes its coefficient.
    Replacing 2x with -1 would silently turn y = 2x + 3 into a constant.
    """
    if problem.count(given) != 1 or ("=" in given) != ("=" in new):
        return None
    if re.fullmatch(_NUMBER, new):
        if not re.fullmatch(_NUMBER, given):
            return None
        before, after = problem.split(given)
        if re.search(r"[\d.]$", before) or re.match(r"\d|\.\d", after):
            return None
        # x/2 with 1/2 for the 2 is x/(1/2), never x/1/2: one number gives way to one value.
        joined = re.search(r"[-+*/^\w)]\s*$", before) or re.match(r"\s*[\^!]", after)
        multiplies = re.search(r"[/eE]", new) and re.match(r"\s*[*/(a-zA-Z]", after)
        if (joined and re.search(r"[-+/]", new)) or multiplies:
            new = f"({new.strip()})"
    return problem.replace(given, new)


def is_part_change(query: str | None) -> bool:
    """True for "what if the coefficient was 2": the words are the change, not a new ask."""
    if not query:
        return False
    return _CHANGE.match(" ".join(query.split()).rstrip("?.! ")) is not None


def changed_part_equation(query: str, lhs: str, rhs: str, variable: str) -> str | None:
    """The last equation with the named part set to the new number, or None."""
    line = " ".join(query.split()).rstrip("?.! ")
    match = _CHANGE.match(line)
    if match is None:
        return None
    name = (match["of"] or match["var"] or variable).lower()
    if name != variable.lower():
        return None
    with sympy_decline() as declined:
        value = Rational(match["value"].replace(" ", ""))
        # The app's parser reads "3x" the way the student typed it.
        left = parse_expression(lhs, [variable])
        right = parse_expression(rhs, [variable])
        var = next((s for s in left.free_symbols if str(s) == variable), None)
        if var is None:
            return None
        if match["coefficient"] or match["var"]:
            old = left.expand().coeff(var, 1)
            if old == 0 or left.expand().coeff(var, 2) != 0:
                return None
            left = left.expand() - old * var + value * var
        elif match["constant"]:
            left = left.expand()
            constant, _ = left.as_independent(var, as_Add=True)
            left = left - constant + value
        else:
            # "the right side was 4", or "what if it was 4" with a number alone.
            if var in right.free_symbols:
                return None
            right = value
    if declined:
        return None
    # "2*x + 5" is typed "2x + 5": a number next to the letter it multiplies.
    typed = re.sub(r"(\d)\*(?=[A-Za-z(])", r"\1", f"{sstr(left)} = {sstr(right)}")
    return typed.replace("**", "^")


# "What if I convert 10 miles instead?" after "convert 5 miles to km": the follow-up
# chip went to the model and came back as a bare "Answer: 16.09344 km" (2026-10-29).
# The line is one amount and nothing else: "another 3 apples", "not 10 miles" or
# "negative 10 celsius" says more than a new amount, and is the model's.
_NEW_AMOUNT = re.compile(
    r"(?:(?:and|so|ok(?:ay)?|now|then)[ ,]+)*"
    r"(?:(?:what|how)\s+about|what\s+if\s+(?:i|we|you)\s+"
    r"(?:convert|use|try|put\s+in|take|had|have)|try|and)\s+"
    r"(?P<value>[-+]?\d+(?:\.\d+)?)\s*(?P<unit>[^\W\d_]+)(?:\s+instead)?",
    re.IGNORECASE,
)
# A whole quantity of the prior: its sign, a decimal, grouped, fraction or mixed number,
# and a compound unit ("5 m/s"), so "-5", "1/2" or "1,000" is never cut in half.
_QUANTITY = re.compile(
    r"(?<![\w.,/])(?P<number>[-+]?\d+(?:[.,/]\d+)*(?:\s+\d+/\d+)?)\s*"
    r"(?P<unit>[^\W\d_]+(?:/[^\W\d_]+)?)\b"
)
_PLAIN_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")


def changed_amount(line: str, prior: str) -> str | None:
    """The last problem with its one amount of the named unit changed: "10 miles" in
    "convert 5 miles to km" is "convert 10 miles to km". None when the unit is not
    there once as a plain number, or nothing changed."""
    from app.modules.math.unit_conversion import unit_key
    from app.services.stem.problem_followup import followup_line

    written = followup_line(line)
    match = _NEW_AMOUNT.fullmatch(written) if written else None
    if match is None:
        return None
    key = unit_key(match.group("unit"))
    amounts = [q for q in _QUANTITY.finditer(prior) if unit_key(q.group("unit")) == key]
    if len(amounts) != 1 or not _PLAIN_NUMBER.fullmatch(amounts[0].group("number")):
        return None
    found = amounts[0]
    new = f"{match.group('value')} {match.group('unit')}"
    rewritten = f"{prior[: found.start()]}{new}{prior[found.end() :]}"
    return rewritten if rewritten != prior else None
