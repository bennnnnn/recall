"""Source spans for spoken cardinal values and unsupported compound quantities."""

import re
from collections.abc import Iterator

from app.services.text.number_text import count_word_pattern, number_word_value

_ONES = count_word_pattern(low=1, high=9)
_SMALL = count_word_pattern(low=0, high=90)
_TENS = count_word_pattern(low=20, high=90)
_BELOW_HUNDRED = rf"(?:(?:{_TENS})[ -](?:{_ONES})|(?:{_SMALL}))"
_GROUP = rf"(?:(?:{_ONES}|a) hundred(?: (?:and )?{_BELOW_HUNDRED})?|{_BELOW_HUNDRED})"
_LARGE = rf"(?:(?:{_GROUP}|a) (?:billion|million|thousand))"
_CARDINAL = rf"(?:{_LARGE}(?: {_LARGE}){{0,2}}(?: (?:and )?{_GROUP})?|{_GROUP})"
_WORD_NUMBER = re.compile(
    rf"\b(?:(?P<negative>negative|minus) )?"
    rf"(?P<value>{_CARDINAL}|twice|thrice)\b"
)
_FRACTIONS = (
    r"(?:halves|half|quarters?|thirds?|fourths?|fifths?|sixths?|sevenths?|eighths?|ninths?|tenths?)"
)
_UNSUPPORTED_TAIL = re.compile(
    rf"(?:[ -](?:and (?:a |{_BELOW_HUNDRED} )?)?{_FRACTIONS}"
    rf"| point(?: (?:{_SMALL})){{1,12}}"
    r"| (?:trillion|quadrillion|quintillion)s?)\b"
)
_LEXICAL_ONE = re.compile(r"[-\u2010\u2011](?:time|off)\b")
# After a named operand, "minus" is the operator. In "is minus five" or
# "multiply by minus five" it remains a sign.
_LEFT_OPERAND = re.compile(r"(?:\d|[)\]]|\b(?:[xyz]|number|amount|value|price|total|result)) $")
_SCALE = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}


def _cardinal_value(text: str) -> int | None:
    if text in {"twice", "thrice"}:
        return 2 if text == "twice" else 3
    result = group = 0
    ceiling = float("inf")
    for word in text.replace("-", " ").split():
        if word in _SCALE:
            scale = _SCALE[word]
            if scale >= ceiling:
                return None
            result += group * scale
            group = 0
            ceiling = scale
        elif word == "hundred":
            group *= 100
        elif word == "a":
            group += 1
        elif word != "and":
            group += number_word_value(word) or 0
    return result + group


def spoken_numbers(text: str) -> Iterator[tuple[tuple[int, int], int | None]]:
    """Read complete word quantities, including a span for unsupported continuations."""
    consumed = 0
    for match in _WORD_NUMBER.finditer(text):
        if match.start() < consumed:
            continue
        if match["value"] == "one" and _LEXICAL_ONE.match(text, match.end()):
            continue
        tail = _UNSUPPORTED_TAIL.match(text, match.end())
        if tail is not None:
            consumed = tail.end()
            yield (match.start(), consumed), None
            continue
        value = _cardinal_value(match["value"])
        sign = match["negative"]
        if sign == "minus" and _LEFT_OPERAND.search(text, 0, match.start()):
            yield match.span("value"), value
        else:
            yield match.span(), -value if value is not None and sign else value
