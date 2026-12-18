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


_UNIT_TERM = r"[^\W\d_]+(?:\s*(?:\^|\*\*)\s*[+-]?\d+)?"
_UNIT_TAIL = re.compile(rf"\s*({_UNIT_TERM}(?:\s*(?:[/\u00b7]|\bper\b)\s*{_UNIT_TERM})*)")


def mask_measurement_units(text: str, spans: set[tuple[int, int]]) -> str:
    """Hide recognized written units from the arithmetic parser without moving its spans."""
    characters = list(text)
    for _, end in spans:
        match = _UNIT_TAIL.match(text, end)
        if match is None:
            continue
        expression = re.sub(r"\bper\b", "/", match[1])
        try:
            quantity = as_quantity(1.0, expression)
        except (AttributeError, ValueError):
            continue
        if not quantity.dimensionless:
            start, stop = match.span(1)
            characters[start:stop] = " " * (stop - start)
    return "".join(characters)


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


def parse_number(text: str) -> float | None:
    """A number as a person writes it: "1,200", "2,5" (a decimal comma), "3e8", "3 x 10^8"."""
    text = re.sub(r"^(?:negative|minus)\s+", "-", text.strip(), flags=re.IGNORECASE)
    raw = unicodedata.normalize("NFKC", text).strip().replace("\u2212", "-").replace(" ", "")
    power = re.fullmatch("(-?[\\d.,]+)(?:[\u00d7x*]10\\^?\\*{0,2}|[eE])([-+]?\\d+)", raw)
    mantissa, exponent = (power.group(1), int(power.group(2))) if power else (raw, 0)
    if re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?", mantissa):
        mantissa = mantissa.replace(",", "")
    elif re.fullmatch(r"-?\d+,\d+", mantissa):
        mantissa = mantissa.replace(",", ".")
    try:
        return float(mantissa) * 10.0**exponent
    except ValueError:
        return None
