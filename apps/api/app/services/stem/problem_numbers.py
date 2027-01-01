"""Distinguish measured numbers from exercise labels and scientific exponents."""

import re
from collections import Counter

from app.services.stem.latex_markup import without_markup
from app.services.text.number_text import DECIMAL, fold_scientific

# A number that names an item, not a value: "Solve 1", "question 9", "part 2", "Q3".
_ITEM = re.compile(
    r"\b(?:solve|question|problem|part|number|no\.?|item|exercise|example|q)[ \t]*#?[ \t]*$",
    re.IGNORECASE,
)


def item_number(text: str, start: int, end: int) -> bool:
    """The number at ``start:end`` names an item ("Solve 1", "question 9"), not a value: a
    number standing alone after an item word, never a term ("Solve 2x + 3 = 7")."""
    if text[end : end + 1].isalpha() or text[end : end + 1] in ("(", "^"):
        return False
    # A question's own number, first in the line ("9. Repeat the calculation ...", "(9) ...").
    before, after = text[:start].strip(), text[end : end + 1]
    if (not before and after in (".", ")")) or (before == "(" and after == ")"):
        return True
    return _ITEM.search(text, max(0, start - 24), start) is not None


# The shared grammar: ".5" is one half, never a 5 after a stray full stop.
_NUMBER = re.compile(DECIMAL)


def stated_numbers(text: str) -> Counter[str]:
    """The numbers ``text`` writes, each as often as it writes it, without its markup and
    never an item's number ("Solve 1"): "3x + 3 = 7" writes 3 twice, and ".5" writes 0.5."""
    plain = without_markup(fold_scientific(text))
    return Counter(
        _leading_zero(match.group())
        for match in _NUMBER.finditer(plain)
        if not item_number(plain, match.start(), match.end())
        and not _EXPONENT.search(plain, max(0, match.start() - 3), match.start())
    )


def _leading_zero(number: str) -> str:
    """ ".5" as "0.5": one number however its whole part is written."""
    return f"0{number}" if number.startswith(".") else number


# A power of ten's exponent, once scientific notation is folded ("1e-12"): its value's, not a
# number of its own (a prefix's definition, "(p = pico- = x 10^-12)", states none).
_EXPONENT = re.compile(r"(?<=\d)[eE][-+]?$")
