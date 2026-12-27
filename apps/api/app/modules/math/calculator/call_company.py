"""What stands beside a counting or list call: ``mean(1,3)+5``, ``2\\binom{4}{2}``.

The chat's readers of these answer the call alone, so a call inside a larger calculation is
theirs to decline."""

from __future__ import annotations

import re

_NAMES = (
    r"mean|average|avg|median|mode|sum|min|max|count|range|stdev|stddev|std|sd|variance|var"
    r"|gcd|gcf|hcf|lcm"
)
_LONG_NAMES = (
    rf"(?:{_NAMES}|(?:greatest|highest|lowest|least)\s+common\s+(?:divisor|factor|multiple|denominator)"
    r"|standard\s+deviation|interquartile\s+range|iqr)"
)
_NUMBER = r"-?\$?\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?"
# ``mean of 2, 4 and 6``, ``mean and median of 1, 3, 8``, ``5 choose 2``.
_WORDED = (
    rf"(?<![A-Za-z]){_LONG_NAMES}(?:\s*(?:,|and)\s*(?:the\s+)?{_LONG_NAMES}){{0,4}}\s+of\s+"
    rf"(?:the\s+)?(?:(?:numbers?|values?|data|set|list)\s*:?\s*)?"
    # The list may be in a formula of its own, or in brackets.
    rf"(?:[(\[{{]?\s*{_NUMBER}(?:(?:\s*(?:,\s*and|[,;]|and|&)\s*|\s+){_NUMBER})*\s*[)\]}}]?)?"
    r"|(?<![\w.])\d+\s+(?:choose|permute)\s+\d+"
)
# ``mean(``, ``\operatorname{gcd}(``, ``\gcd(``, ``P(5,2``, ``\binom{``, ``5C2``, ``{}^{5}C_{2}``.
_CALL = re.compile(
    rf"(?<![A-Za-z])(?:\\operatorname\{{(?:{_NAMES})\}}|\\?(?:{_NAMES}))\s*(?:\\left\s*)?(?P<open>\()"
    r"|(?<![A-Za-z\\])[CP]\s*(?:\\left\s*)?(?P<pair>\()(?=\s*\d+\s*,\s*\d+\s*(?:\\right\s*)?\))"
    r"|\\[dt]?binom\s*(?P<box>\{)"
    r"|(?:(?<![\w.])|(?<=\\times)|(?<=\\cdot)|(?<=\\div))\d+\s?[CP]\s?\d+(?!\w)"
    r"|(?:\{\})?[\^_]\{?\d+\}?\s*[CP]\s*_\{?\d+\}?"
    rf"|{_WORDED}",
    re.IGNORECASE,
)
# A list longer than this is read no further: thousands of open brackets stay cheap.
_LONGEST_CALL = 600
# How far back the words beside a call are read.
_NEAR = 80
_CLOSES = {"(": ")", "{": "}"}
_SPAN = re.compile(r"\$([^$]+)\$")
_SPACE = re.compile(r"(?:\s|\\[,;:! ]|\\left(?![A-Za-z])|\\right(?![A-Za-z]))+")
_SIGN = r"(?:[-+*/^\u00d7\u00f7\u00b7\u2212]|\\(?:times|div|cdot|pm|mp))"
# In a formula: anything that works on the call's value.
_BEFORE = re.compile(rf"(?:{_SIGN}|[\d.)}}\](\[{{|\u221a]|\\r(?:floor|ceil))$")
_AFTER = re.compile(rf"{_SIGN}|[\d(\[{{!%)\]}}|]|\\(?:frac|dfrac|tfrac|sqrt|binom|left|bmod|%)")
# In words, where a dash, a number or a bracket is often the sentence's: a sign joined to a value.
_GAP = r"[^\S\n]*"
# Said before the call ("twice the", "3 more than", "divide the") or after it ("plus", "squared").
_WORDS_BEFORE = (
    r"\b(?:times|plus|minus|over|twice|double|triple|treble|halve|half(?:\s+of)?|divided\s+by"
    r"|(?:root|square|cube|reciprocal|negative|\d+\s?%|percent)\s+of|(?:more|less|greater|fewer)\s+than"
    r"|(?:square|cube|multiply|divide|add|subtract|increase|decrease|raise)"
    r"|(?:add|subtract|take)\s+[\d.]+\s+(?:to|from)"
    r"|(?:sum|difference|product|ratio|quotient)\s+(?:of|between))(?:\s+the)?"
)
_WORDS_AFTER = (
    r"(?:times|plus|minus|squared|cubed|doubled|halved|multiplied\s+by|divided\s+by|over)\b"
)
_SAID_BEFORE = re.compile(
    rf"(?:[\d)]{_GAP}{_SIGN}(?:\s*the)?|[^\s]\s-|\d|\\(?:sqrt|frac|dfrac|tfrac)\{{|\bsqrt\(|{_WORDS_BEFORE})\s*$",
    re.IGNORECASE,
)
_SAID_AFTER = re.compile(
    rf"{_GAP}(?:{_SIGN}{_GAP}(?:[\d(\\]|{_NAMES}|[CP]\()|x\s*\d|\^|\}}|\)?\s*!|,?\s*{_WORDS_AFTER})",
    re.IGNORECASE,
)
_NUMBERED = re.compile(
    r"(?:^|\b(?:question|problem|exercise|part|number|no|ex|q)\.?|#)\s*\d+\s+$", re.IGNORECASE
)
_BESIDE_SPAN = re.compile(rf"(?:[\d)]{_GAP}{_SIGN}(?:\s*the)?|{_WORDS_BEFORE})\s*$", re.IGNORECASE)
_MARKS = re.compile(r"\\[()\[\]]|\$\$")
# ``$5$ + $mean(1,3)$``, ``$5+$ $mean(1,3)$``, ``$mean(1,3)$ $+5$``: one formula in pieces.
_IN_PIECES = re.compile(
    rf"\$([^$\n]+)\$({_GAP}{_SIGN}{_GAP}|{_GAP}(?=\$[+*/^\u00d7\u00f7])|(?<=[-+*/^\u00d7\u00f7]\$){_GAP})\$([^$\n]+)\$"
)


def _one_formula(message: str) -> str:
    """Neighbouring formulas a sign joins, as one."""
    message = _MARKS.sub("$", message)
    for _ in range(message.count("$") // 2):
        joined = _IN_PIECES.sub(r"$\1\2\3$", message, count=1)
        if joined == message:
            break
        message = joined
    return message


def call_has_company(message: str) -> bool:
    """A counting or list call in ``message`` is one part of a calculation, not all of it."""
    message = _one_formula(message)
    words, at = "", 0
    for span in _SPAN.finditer(message):
        words += message[at : span.start()] + " \n "
        at = span.end()
        formula = span.group(1)
        calls = _calls(formula)
        if any(_beside(formula, start, end) for start, end in calls):
            return True
        if calls and (
            _BESIDE_SPAN.search(message[max(0, span.start() - _NEAR) : span.start()])
            or _SAID_AFTER.match(message[at:])
        ):
            return True
    words += message[at:]
    return any(
        # "What is 5C2!" is said with feeling; after a bracket the ``!`` is the maths'.
        (_SAID_AFTER.match(words[end:]) and (words[end - 1] == ")" or words[end : end + 1] != "!"))
        or _said_before(words[max(0, start - _NEAR) : start])
        for start, end in _calls(words)
    )


def _calls(text: str) -> list[tuple[int, int]]:
    """Where each call starts and ends."""
    found = []
    for call in _CALL.finditer(text):
        end = call.end()
        for group in ("open", "pair", "box"):
            if call.group(group):
                end = _close(text, call.start(group))
        if call.group("box") and text[end : end + 1] == "{":
            end = _close(text, end)
        found.append((call.start(), end))
        if end == len(text):
            break  # never closed, or nothing after it: what follows is inside it
    return found


def _close(text: str, at: int) -> int:
    """Past the bracket that closes the one at ``at``."""
    opens, closes, depth = text[at], _CLOSES[text[at]], 0
    for index in range(at, min(len(text), at + _LONGEST_CALL)):
        depth += (text[index] == opens) - (text[index] == closes)
        if depth == 0:
            return index + 1
    return len(text)


def _beside(formula: str, start: int, end: int) -> bool:
    before, after = _SPACE.sub("", formula[:start]), _SPACE.sub("", formula[end:])
    return bool(_BEFORE.search(before) or _AFTER.match(after))


def _said_before(words: str) -> bool:
    line = words.rpartition("\n")[2]
    if _SAID_BEFORE.search(line) is None:
        return False
    # "question 2 gcd(4,6)", or a line opening "2 gcd(4,6)", is numbered; "is 2 gcd(4,6)" doubles.
    return _NUMBERED.search(line) is None
