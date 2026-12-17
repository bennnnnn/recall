"""Read the numeric values in source quotes without treating unit powers as givens."""

import re
import unicodedata

from app.services.formal.maths import as_quantity
from app.services.text.number_text import fold_scientific
from app.services.text.script_runs import fold_superscript_runs

_NUMBER = re.compile(
    r"(?<![\d.])(?:\b(?P<negative>negative|minus) )?[+\-\u2212]?"
    r"(?:\d{1,3}(?: \d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)*|\.\d+)"
    r"(?:[eE][+-]?\d+)?"
)
_UNIT_POWER = re.compile(
    r"(?<!\w)(?P<unit>[^\W\d_]+)\s*(?:\^|\*\*)\s*(?:\{(?P<braced>[+\-]?\d+)\}"
    r"|\((?P<grouped>[+\-]?\d+)\)|(?P<plain>[+\-]?\d+))(?!\w)"
)


def fold_evidence(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", fold_superscript_runs(fold_scientific(text)))
    return " ".join(normalized.casefold().split())


def number_tokens(text: str) -> tuple[re.Match[str], ...]:
    """Keep only numeric literals and exclude powers on recognized measurement units."""
    unit_powers = set()
    for power in _UNIT_POWER.finditer(text):
        try:
            unit = as_quantity(1.0, power["unit"])
        except (AttributeError, ValueError):
            continue
        if not unit.dimensionless:
            group = next(name for name in ("braced", "grouped", "plain") if power[name])
            unit_powers.add(power.span(group))
    return tuple(match for match in _NUMBER.finditer(text) if match.span() not in unit_powers)


def quote_pattern(quote: str) -> re.Pattern[str]:
    """Match the quote without taking a suffix or prefix of a longer token."""
    start = r"(?<!\w)" if quote[0].isalnum() else ""
    end = r"(?!\w)" if quote[-1].isalnum() else ""
    return re.compile(f"{start}{re.escape(quote)}{end}")


def quoted_number(
    source: str,
    quote: str,
    spans: set[tuple[int, int]],
    number: tuple[int, int],
    *,
    binary_adjustment: bool = False,
) -> tuple[re.Match[str], tuple[int, int]] | None:
    start, end = number
    for match in quote_pattern(quote).finditer(source):
        span = (match.start() + start, match.start() + end)
        if span in spans:
            return match, span
        if binary_adjustment:
            for prefix in ("minus ", "-", "\u2212", "+"):
                left = span[0] - len(prefix)
                if (left, span[1]) in spans and source.startswith(prefix, left):
                    return match, (left, span[1])
    return None
