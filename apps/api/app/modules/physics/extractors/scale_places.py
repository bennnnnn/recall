"""Places measured from somewhere other than the pivot: the moments readers decline them.

The moments readers (``torque``) take each stated length as a force's arm from the pivot. A
question that places its bodies by marks on a scale ("pivoted at the 30 cm mark, 0.5 N at
the 10 cm mark"), by a position along the body ("pivoted at x = 2 m"), or by distances from
different ends ("0.5 m from end A … 0.8 m from end B") states positions, and each arm is a
difference the readers never take; a body "non-uniform" has its weight at a place never
given. Such a question is declined, never answered with lengths read as arms (physics
round, 2026-12-17: a metre rule pivoted at the 30 cm mark, 0.5 N at the 10 cm mark, checked
0.17 N for 0.5 N). Two rewrites of a reader that placed each force on the scale were wrong
in new ways under review (#3118), so the class is declined and the formal reader, which
writes the question down as maths, may answer it.
"""

from __future__ import annotations

import re

_LENGTH = r"\d+(?:\.\d+)?\s*(?:cm|mm|m|centimet(?:er|re)s?|met(?:er|re)s?)\b"
# "the 30 cm mark", "the 0.3 m point".
_MARK = re.compile(rf"\b{_LENGTH}\s+(?:mark|point|position|graduation)\b", re.IGNORECASE)
# A pivot or a body placed at a length, or at a coordinate: "pivoted at 30 cm", "hangs at
# x = 10 cm"; never a length measured from something ("at 0.4 m from the load").
_AT_A_LENGTH = re.compile(
    r"\b(?:pivot\w*|fulcrum|knife[\s-]?edge|balanc\w*|support\w*|hang\w*|placed|suspended)"
    rf"\s+(?:\w+\s+){{0,3}}?at\s+(?:the\s+|its\s+)?(?:x\s*=\s*)?{_LENGTH}"
    r"(?!\s*(?:from|away|to\s+the)\b)"
    rf"|\bat\s+x\s*=\s*{_LENGTH}",
    re.IGNORECASE,
)
# The end or point a distance is measured from: "from end A", "from A", "from the left end",
# "from one end", "from the other end".
_FROM = re.compile(
    r"\bfrom\s+(?:the\s+)?(?:(?i:end|point|side)\s+)?([A-Z])\b"
    r"|\bfrom\s+(?:the\s+)?(?i:(left|right|top|bottom|one|other))\b",
)
_NOT_UNIFORM = re.compile(r"\bnon[\s-]?uniform\b|\bnot\s+uniform\b", re.IGNORECASE)


def placed_off_the_pivot(text: str) -> bool:
    """``text`` places bodies by marks or positions on a scale, by distances from more than
    one end or point, or calls its body non-uniform: no length it states is an arm."""
    if _MARK.search(text) or _AT_A_LENGTH.search(text) or _NOT_UNIFORM.search(text):
        return True
    origins = {(found.group(1) or found.group(2).lower()) for found in _FROM.finditer(text)}
    return len(origins) > 1
