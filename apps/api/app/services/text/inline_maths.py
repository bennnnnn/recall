"""Which ``$…$`` pairs on a line the phone draws as inline maths, read as
``apps/mobile/lib/markdown/inlineMath.ts`` reads them: a price ("$5 and $10", "$38.40 = $ 19.20")
and prose between two dollars ("$5 per kg$") are no maths. One reading for every pass that
pairs dollars: chat's maths passes (``chat/math_padding``, ``maths_words``, ``maths_money``)
and the push's reply opening (``notifications/reply_opening``).
"""

from __future__ import annotations

import re

from app.services.text.inline_code import (
    code_span_opens_within,
    escaped_at,
    is_ratio,
    read_inline_code_span,
)

# The phone's rules (inlineMath.ts): a body with no letter, digit or command whose closer runs
# into more dollars is a price range ("$-$$"), a digit or a spaced amount after the closer is
# a price, a body that opens with an amount and goes on in words is one, and two words of
# three letters or more (outside a sub- or superscript) are prose. A TeX command makes it
# maths.
# An exclamation mark is a factorial only where the span ends or maths goes on (`$4!$`,
# `$4! + 3!$`); followed by a number, a word, a dollar or a bracket it ends a price's clause.
_PRICE_LEAD = re.compile(
    r"\d[\d,.]*+(?:[kKmMbB]|/[A-Za-z]++)?"
    r"(?:[;:?](?:\s|$)|!\s++(?![\s=+\-\u2212\u00d7\u00f7*/\u00b7^<>\u2264\u2265\u2260)])"
    r"|\s++([A-Za-z]++)(.*))",
    re.DOTALL,
)
_MATH_WORD = re.compile(r"[a-z]|sin|cos|tan|sec|csc|cot|log|ln|exp|lim|max|min", re.IGNORECASE)
_TEX_COMMAND = re.compile(r"\\[A-Za-z]")
_LABEL = re.compile(r"[_^]\{[^{}]*\}")
_LONG_WORD = re.compile(r"[A-Za-z]{3,}")
# Something a formula is made of, in any script; a price range's dash is none
# (``display_dollars._FORMULA_CHAR``).
_FORMULA_CHAR = re.compile(r"[^\W_]|[\\∞]")


def maths_pairs(line: str) -> list[tuple[int, int]]:
    """(start, end) of each ``$…$`` pair the phone reads in ``line``, left to right, as
    ``maths_pair_end`` pairs it; a dollar inside inline code is no maths."""
    found: list[tuple[int, int]] = []
    index = 0
    while index < len(line):
        code_end = read_inline_code_span(line, index) if line[index] == "`" else None
        if code_end is not None:
            index = code_end
            continue
        end = maths_pair_end(line, index) if line[index] == "$" else None
        if end is None:
            index += 1
            continue
        found.append((index, end))
        index = end
    return found


def maths_span_end(line: str, start: int) -> int | None:
    """The end of the ``$…$`` maths span opening at ``start``, as the phone pairs it; None
    for prose between two dollars, which the phone shows as text."""
    end = maths_pair_end(line, start)
    if end is None or _prose(line[start + 1 : end - 1]):
        return None
    return end


def maths_pair_end(line: str, start: int) -> int | None:
    """The end of the ``$…$`` pair opening at ``start``, as the phone's renderer pairs it
    (``readInlineMathSpan``): none for a price, an escaped dollar, or a pair across code."""
    if line[start] != "$" or line[start - 1 : start] == "$" or line[start + 1 : start + 2] == "$":
        return None
    if escaped_at(line, start):
        return None
    end = line.find("$", start + 1)
    while end >= 0 and escaped_at(line, end):
        end = line.find("$", end + 1)
    if end < 0:
        return None
    body = line[start + 1 : end]
    if not body.strip() or _opens_price_range(line, end, body):
        return None
    if code_span_opens_within(line, start + 1, end):
        return None
    if _opens_price(line, end, body) or _price_body(body):
        return None
    return end + 1


def _opens_price_range(line: str, end: int, body: str) -> bool:
    """A price range's first tier, "Burmese, $-$$": a pair around no letter, digit or command
    whose closer runs on into more dollars. A symbol alone between two dollars is still maths
    ("flip $<$ to $>$")."""
    return line[end + 1 : end + 2] == "$" and _FORMULA_CHAR.search(body) is None


def _opens_price(line: str, dollar: int, body: str) -> bool:
    if line[dollar + 1 : dollar + 2].isdigit():
        return True
    if not line[dollar - 1 : dollar].isspace() or not body.lstrip()[:1].isdigit():
        return False
    # Spaces or tabs, then a digit: "$ 5". Scanned, not matched, so a long run is one pass;
    # walked, not copied: a copy of the rest of the line was one line's length a dollar.
    after = dollar + 1
    while after < len(line) and line[after] in " \t":
        after += 1
    return after > dollar + 1 and line[after : after + 1].isdigit()


def _price_body(body: str) -> bool:
    if _TEX_COMMAND.search(body) or is_ratio(body):
        return False
    # A span padded on its left ("$ 4! $") is read without its padding: the space before
    # its closer is padding, not the space after a price's "!" ("$5! $x$").
    read = body.strip() if body[:1].isspace() else body.lstrip()
    lead = _PRICE_LEAD.match(read)
    if lead is None:
        return False
    word, rest = lead.group(1), lead.group(2) or ""
    if word is None or not _MATH_WORD.fullmatch(word):
        return True
    return _prose_words(rest) >= 2


def _prose_words(text: str) -> int:
    return sum(1 for w in _LONG_WORD.findall(text) if not _MATH_WORD.fullmatch(w))


def _prose(body: str) -> bool:
    if _TEX_COMMAND.search(body):
        return False
    return len(_LONG_WORD.findall(_LABEL.sub(" ", body))) >= 2


def maths_spans(line: str) -> list[tuple[int, int]]:
    """(start, end) of each ``$…$`` span on ``line`` the phone draws as maths
    (``maths_span_end``), left to right; inline code and the prose between two dollars are
    left as text."""
    found: list[tuple[int, int]] = []
    index = 0
    while index < len(line):
        code_end = read_inline_code_span(line, index) if line[index] == "`" else None
        if code_end is not None:
            index = code_end
            continue
        end = maths_span_end(line, index) if line[index] == "$" else None
        if end is None:
            index += 1
            continue
        found.append((index, end))
        index = end
    return found
