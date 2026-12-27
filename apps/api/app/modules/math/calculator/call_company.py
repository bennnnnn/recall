"""Whether a counting or list call is the whole question: ``mean(1,3)``, not ``mean(1,3)+5``.

The chat's readers of these answer the call alone, so a call inside a larger calculation is
theirs to decline. The call is taken out of the message and what is left is read: a number, a
sign or a word of arithmetic there is a calculation the reader would leave out. When unsure, it
is company: the model then answers, with no check."""

from __future__ import annotations

import re

_NAMES = (
    r"mean|average|avg|median|mode|sum|min|max|count|range|stdev|stddev|std|sd|variance|var"
    r"|gcd|gcf|hcf|lcm"
)
_LONG_NAMES = (
    rf"(?:{_NAMES}|(?:greatest|highest|lowest|least)\s+common\s+(?:divisor|factor|multiple|denominator)"
    r"|standard\s+deviation|std\s+dev|interquartile\s+range|iqr)"
)
_NUMBER = r"[+-]?\$?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?(?:/\d+(?:\.\d+)?)?"
_LIST = rf"{_NUMBER}(?:(?:\s*(?:,\s*and|[,;]|and|&)\s*|\s+(?![+-])){_NUMBER})+"
# ``mean of 2, 4 and 6``, ``gcd 12, 18``, ``mean of my scores: 2, 4``, ``5 choose 2``.
_WORDED = (
    rf"(?<![A-Za-z]){_LONG_NAMES}\b[^\d\n.?!+*/^\\]{{0,80}}?{_LIST}\s*[)\]}}$]?"
    r"|(?<![\w.])\d+\s+(?:choose|permute)\s+\d+"
    r"|(?<![\w.])\d+\s+factorial\b|\bfactorial\s+of\s+\d+"
)
# ``mean(``, ``\operatorname{gcd}(``, ``\gcd(``, ``P(5,2``, ``\binom{``, ``5C2``, ``{}^{5}C_{2}``.
_CALL = re.compile(
    rf"(?<![A-Za-z])(?:\\operatorname\{{(?:{_NAMES})\}}|\\?(?:{_NAMES}))\s*(?P<open>\()"
    r"|(?<![A-Za-z\\])[CP]\s*(?P<pair>\()(?=\s*\d+\s*,\s*\d+\s*\))"
    r"|\\[dt]?binom\s*(?P<box>\{)"
    r"|(?:(?<![\w.])|(?<=\\times)|(?<=\\cdot)|(?<=\\div))\d+\s?[CP]\s?\d+(?!\w)"
    r"|(?:\{\})?[\^_]\{?\d+\}?\s*[CP]\s*_\{?\d+\}?"
    rf"|{_WORDED}",
    re.IGNORECASE,
)
# A list longer than this is read no further: thousands of open brackets stay cheap.
_LONGEST_CALL = 600
_CLOSES = {"(": ")", "{": "}"}
_MARKS = re.compile(r"\\[()\[\]]|\$\$")
_NO_VALUE = re.compile(r"\*\*|\\(?:left|right|quad|qquad|displaystyle)(?![A-Za-z])|\\[,;:! ]")
# Stands where a call was.
_HOLE = "\ue000"
_SPAN = re.compile(r"\$([^$\n]+)\$")
_GROUPED = re.compile(rf"[({{\[]\s*({_HOLE})\s*[)}}\]](?!\s*!)")
# A formula that is the call: ``y = …``, ``… =``, or a few with commas between.
_ONLY_CALLS = re.compile(rf"\s*(?:[A-Za-z]\w*\s*=\s*)?{_HOLE}(?:\s*,\s*{_HOLE})*\s*[=?.,:]*\s*")

# Arithmetic in words, wherever it is said ("Double the …", "…, then square it").
_ARITHMETIC = re.compile(
    r"\b(?:plus|minus|times|twice|thrice|doubled?|tripled?|trebled?|half|halved?|squared?|cubed?"
    r"|roots?|reciprocal|percent|multipl(?:y|ied)|divided?|add(?:ed)?|subtract(?:ed)?|increased?"
    r"|decreased?|raised?|difference|product|ratio|quotient|(?:negative|opposite)\s+of"
    r"|(?:more|less|greater|fewer)\s+than)\b",
    re.IGNORECASE,
)
# Inside a call only what changes its data counts: "the mean of the squares of 2, 4", not
# "the mean of the lap times 61, 63" or "of the half marathon results".
_CHANGED_DATA = re.compile(
    r"\b(?:plus|minus|twice|thrice|double[ds]?|triple[ds]?|halve[ds]|half\s+of|square[ds]?|cube[ds]?"
    r"|(?:square|cube)\s+roots?|reciprocals?)\b",
    re.IGNORECASE,
)
# With no call to take out ("How many ways can …"): the count itself is worked on.
_COUNT_CHANGED = re.compile(
    r"\b(?:plus|minus|times|twice|thrice|double|triple|half(?:\s+of)?|root\s+of|square|cube|than|divide"
    r"|to|from)\s+the\s+(?:total\s+)?number\s+of\b",
    re.IGNORECASE,
)
# "the sum of the mean of 2, 4 and 6 and 3", "the mean of the sample variance of …".
_OF_ANOTHER = re.compile(
    rf"\b(?:{_LONG_NAMES}|total|factorial)\s+of\s+(?:the\s+)?"
    rf"(?:(?:sample|population)\s+)?(?:{_LONG_NAMES}|factorial)\b",
    re.IGNORECASE,
)
# What a number may be besides a value: the question's own, or a letter's ("$n=5$").
_NUMBERED = re.compile(
    r"^[ \t]*\(?\d+(?:[.):](?!\d)|(?=[ \t]+[A-Za-z$\\\ue000](?!\s*(?:\d|=))))"
    r"|(?:\b(?:question|problem|exercise|part|number|no|ex|q)\.?|#)[ \t]*\d+[.):]?",
    re.IGNORECASE | re.MULTILINE,
)
_LETTER_VALUE = re.compile(r"\b[A-Za-z]\s*=\s*-?\d+(?:\.\d+)?(?=\s*(?:[,;.$)\n]|and\b|$))")
_SENTENCE = re.compile(r"\n|[.?!;]\s")
_VALUE_OR_SIGN = re.compile(
    rf"\d|[+*^%|\u00d7\u00f7\u00b7\u2212\u221a-\u221c]|\\|(?<![A-Za-z])/|/(?![A-Za-z])|\)\s*!"
    # A dash is the sentence's unless it is glued to what follows or stands between two calls.
    rf"|(?<!\S)-(?=[A-Za-z])|-[({{$]*{_HOLE}|{_HOLE}[)}}$]*\s*(?:[-x]|over)\s*(?:the\s+)?[({{$]*{_HOLE}"
    rf"|{_HOLE}{_HOLE}"
    # "the sum of 10C3 and 10C4": a list whose values are calls.
    rf"|\b(?:{_LONG_NAMES}|total)\s+(?:of\s+)?(?:the\s+)?[({{\[$]*{_HOLE}",
    re.IGNORECASE,
)


def call_has_company(message: str) -> bool:
    """A counting or list call in ``message`` is one part of a calculation, not all of it."""
    if _OF_ANOTHER.search(message):
        return True
    text = _NO_VALUE.sub("", _MARKS.sub("$", message))
    left, at = "", 0
    calls = _calls(text)
    if not calls:
        return _COUNT_CHANGED.search(text) is not None
    for start, end in calls:
        if _CHANGED_DATA.search(text[start:end]):
            return True
        if text[end - 1] in ")}" and text[end : end + 1] == "!":
            return True  # "5C2!" is said with feeling; after a bracket the ``!`` is the maths'
        left += text[at:start] + _HOLE
        at = end
    left = _LETTER_VALUE.sub("", _NUMBERED.sub("", _GROUPED.sub(r"\1", left + text[at:])))
    if _ARITHMETIC.search(left):
        return True
    if any(
        _HOLE in formula and _ONLY_CALLS.fullmatch(formula) is None
        for formula in _SPAN.findall(left)
    ):
        return True
    return any(
        _HOLE in sentence and _VALUE_OR_SIGN.search(sentence) for sentence in _SENTENCE.split(left)
    )


def _calls(text: str) -> list[tuple[int, int]]:
    """Where each call starts and ends."""
    found: list[tuple[int, int]] = []
    for call in _CALL.finditer(text):
        if found and call.start() < found[-1][1]:
            continue  # inside the one before
        end = call.end()
        for group in ("open", "pair", "box"):
            if call.group(group):
                end = _close(text, call.start(group))
        if call.group("box") and text[end : end + 1] == "{":
            end = _close(text, end)
        found.append((call.start(), end))
        if end == len(text):
            break
    return found


def _close(text: str, at: int) -> int:
    """Past the bracket that closes the one at ``at``."""
    opens, closes, depth = text[at], _CLOSES[text[at]], 0
    for index in range(at, min(len(text), at + _LONGEST_CALL)):
        depth += (text[index] == opens) - (text[index] == closes)
        if depth == 0:
            return index + 1
    return len(text)
