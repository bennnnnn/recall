"""A mixed number, ``2 1/2``: the one rule every maths reader applies to a whole number, a space
and a fraction after it.

Two and a half is ``(2+1/2)``, never ``2 * 1/2``. Only a whole and a proper fraction are one:
"10 000 / 4" is ten thousand over four and "2 400 / 600" two thousand four hundred over six
hundred, never 10 + 0/4 or 2 + 400/600 (review of #2748, after "x = 1..5, y = 62 71 68 80 85",
a trend line's data, got a checked "x = 0.5, y = 2.04e9"). What is left is the readers' list
check's to refuse: numbers side by side are a list, never a product.
"""

from __future__ import annotations

import re


def mixed_number(match: re.Match[str]) -> str:
    """``match`` (a whole, a top and a bottom) as one number, or as written when it is no
    mixed number: a top with a leading zero or a thousands group's three digits, or a
    fraction that is not proper."""
    whole, top, bottom = match.group(1), match.group(2), match.group(3)
    if top.startswith("0") or len(top) == 3 or int(top) >= int(bottom):
        return match.group(0)
    return f"({whole}+{top}/{bottom})"
