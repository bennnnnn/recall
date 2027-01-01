"""A question without its requests to draw, sketch or plot: the picture answers those, so
the readers and the scenes both read what is left."""

from __future__ import annotations

import re

# A request to draw, sketch or plot what the question sets up, to the end of its clause: its
# sentence's end, or an "and" that goes on to ask something else ("Draw the circuit and find
# the current"). Its object is a few words with no preposition and no colon: "Draw its path
# on the Moon", "with air drag", "including drag" or "Draw the circuit: a 6 V battery ..."
# states the setup, and stays.
_CONDITION = (
    r"(?:on|in|into|with|without|at|for|from|to|of|under|over|by|through|across|inside|near"
    r"|when|if|where|as|including|includes?|ignoring|neglecting|assuming|using|accounting"
    r"|considering|allowing|taking)"
)
_PICTURE_REQUEST = re.compile(
    # Blanks open where their run does (quadratic from each of a long run, the regex scan of
    # 2026-12-14).
    r"(?:,?(?<![ \t])[ \t]+(?:and|also|then)[ \t]+)?\b(?:please[ \t]+)?(?:draw|sketch|plot)\b"
    rf"(?:[ \t]+(?!{_CONDITION}\b)[\w'-]+){{0,4}}"
    r"(?=,?[ \t]+and[ \t]+(?:also[ \t]+)?(?:find|calculate|work[ \t]+out|determine|compute"
    r"|state|give|what|how)\b|[ \t]*(?:[.?!;](?!\d)|\n|$))",
    re.IGNORECASE,
)
# What a request at a sentence's start leaves: "and find the total distance".
_LEFT_AND = re.compile(r"(^|[.?!;\n][ \t]*),?[ \t]*and[ \t]+(?:also[ \t]+)?(\w)", re.IGNORECASE)


def without_picture_requests(text: str) -> str:
    """``text`` without its requests to draw, sketch or plot."""
    out = _PICTURE_REQUEST.sub("", text)
    if out == text:
        return text
    out = _LEFT_AND.sub(lambda m: m.group(1) + m.group(2).upper(), out)
    out = re.sub(r"[ \t]+([.?!;,])", r"\1", re.sub(r"[ \t]{2,}", " ", out))
    # A request that was its own sentence leaves its full stop behind.
    out = re.sub(r"([.?!;])(?:[ \t]*[.?!;])+", r"\1", out)
    return re.sub(r"^[\s.?!;,]+", "", out).strip()
