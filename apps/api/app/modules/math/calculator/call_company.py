"""Whether a counting or list call is the whole question: ``mean(1,3)``, not ``mean(1,3)+5``.

The chat's readers of these answer the call alone, so a call inside a larger calculation is
theirs to decline. The call is taken out of the message and what is left is read: a number, a
sign or a word of arithmetic there is a calculation the reader would leave out. When unsure, it
is company: the model then answers, with no check."""

from __future__ import annotations

import re

from app.modules.math.tools.request_text import CLOSING_BANG
from app.services.stem.school_rounding import asked_rounding
from app.services.text.glyphs import OPERATORS
from app.services.text.script_runs import fold_superscript_runs

_NAMES = (
    r"mean|average|avg|median|mode|sum|min|max|count|range|stdev|stddev|std|sd|variance|var"
    r"|gcd|gcf|hcf|lcm"
)
_LONG_NAMES = (
    rf"(?:{_NAMES}|(?:greatest|highest|lowest|least)\s+common\s+(?:divisor|factor|multiple|denominator)"
    r"|standard\s+deviation|std\s+dev|interquartile\s+range|iqr|percentile|quartiles?)"
)
_NUMBER = r"[+-]?\$?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?(?: ?/ ?\d+(?:\.\d+)?)?"
_LIST = rf"{_NUMBER}(?:(?:\s*(?:,\s*and|[,;]|and|&)\s*|\s+(?![+-])){_NUMBER})+"
# ``mean of 2, 4 and 6``, ``gcd 12, 18``, ``mean of my scores: 2, 4``, ``5 choose 2``.
_WORDED = (
    rf"(?<![A-Za-z]){_LONG_NAMES}\b[^\d\n.?!+*/^\\]{{0,80}}?{_LIST}(?:\s*[)\]}}$])?"
    r"|(?<![\w.])\d+\s+(?:choose|permute|permutations?|combinations?)\s+\d+"
    r"|(?<![\w.])\d+\s+factorial\b|\bfactorial\s+of\s+\d+|\btotient\s+of\s+\d+"
    r"|(?:\binverse\s+of\s+)?(?<![\w.])\d+(?:\s*\^\s*\{?\d+\}?)?\s*\\?b?mod(?:ulo)?\s*\d+"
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
_NO_VALUE = re.compile(
    r"(?<![\w)])\*\*|\*\*(?![\w(])|\\(?:left|right|quad|qquad|displaystyle)(?![A-Za-z])|\\[,;:! ]"
)
# "the GCD (greatest common divisor) of": a name explained, no list of its own.
_GLOSS = re.compile(rf"\b({_LONG_NAMES})\s*\([A-Za-z][A-Za-z \-]*\)", re.IGNORECASE)
# "Find 5C2 using $\frac{n!}{r!(n-r)!}$": the formula the question quotes, in letters.
_QUOTED_FORMULA = re.compile(
    r"\b(?:using|use|with|by|from|formula|rule|where|if|since)\b[\s:]*+(?:(?:that|the)\s++)?"
    r"(?:(?:formula|rule)\b[\s:]*+)?(?:\$[^$\n]*+\$|[^\s,$]++(?:\s*+[=/]\s*+[^\s,]++)*+)",
    re.IGNORECASE,
)
_LETTER_FACTORIAL = re.compile(r"(?<![A-Za-z])[a-z]!")
# ``\bar{x}=\frac{\sum x}{n}``: a method written in letters.
_METHOD = re.compile(r"\\(?:bar|overline|sum|mu|sigma)(?![A-Za-z])")
_LETTER = re.compile(r"(?<![A-Za-z\\])[A-Za-z](?![A-Za-z])")
# "the correlation of [1, 2, 3] and [2, 4, 6]": its data are two lists, wherever they stand.
_PAIRED = re.compile(
    r"\b(?:(?:sample|population)\s+)?(?:pearson(?:'s)?\s+)?(?:correlation(?:\s+coefficient)?|covariance)\b"
    r"|\bpearson(?:'s)?(?:\s+r)?\b"
    r"|\b(?:linear\s+)?regression(?:\s+line)?\b|\bbest\s+fit\s+line\b|\bline\s+of\s+best\s+fit\b",
    re.IGNORECASE,
)
# "The Spearman rank correlation", "quadratic regression": only Pearson's and a line are worked.
_OTHER_FIT = re.compile(
    r"\b(?:spearman|kendall|rank|partial|weighted|biserial|auto|cross|quadratic|cubic|polynomial"
    r"|exponential|logarithmic|logistic|power|non-?linear|multiple)\b",
    re.IGNORECASE,
)
_BRACKETED_LIST = re.compile(r"\[[^\[\]]*+\]")
# "1 1/2, 2 1/2" and "\u00bd, 1" are read as other values than they write.
_MIXED = re.compile(r"\d\s+\d+\s*/\s*\d|[\u00bc-\u00be\u2150-\u215e]")
_ROOT = re.compile(r"[\u221a-\u221c]")
_DIVISOR = re.compile(r"gcd|gcf|hcf|(?:greatest|highest)\s+common", re.IGNORECASE)
_MULTIPLE = re.compile(r"lcm|(?:least|lowest)\s+common", re.IGNORECASE)
# "The prime factorization of 60 and 90": only the first is worked.
_FACTORED_LIST = re.compile(
    rf"\b(?:prime\s+factor|factori[sz])[^\d\n.?!]{{0,40}}{_LIST}(?!\w)", re.IGNORECASE
)
_BLANKS = re.compile(r"\s+")
# Stands where a call was.
_HOLE = "\ue000"
_SPAN = re.compile(r"\$([^$\n]+)\$")
_GROUPED = re.compile(rf"[({{\[]\s*({_HOLE})\s*[)}}\]](?!\s*!)")
# A formula that is the call: ``y = …``, ``… =``, or a few with commas between.
_ONLY_CALLS = re.compile(rf"\s*(?:[A-Za-z]\w*\s*=\s*)?{_HOLE}(?:\s*,\s*{_HOLE})*\s*[=?.,:]*\s*")

_UNIT = (
    r"(?:square|cubic)\s+(?:units?|feet|foot(?:ages?)?|inch(?:es)?|yards?|miles?"
    r"|(?:centi|milli|kilo)?met(?:re|er)s?|[ckm]?m)\b"
    r"|percentage\s+(?:scores?|marks?|grades?|points?)\b"
)
# A word of arithmetic, whatever it is said of: one outside the call, or in its data ("the squares
# of 2, 4"), may change the answer, so the reader leaves the message to the model.
_OPERATION = re.compile(
    rf"\b(?!{_UNIT})(?:plus|minus|twice|thrice|half|halve[ds]?|halving|(?:doubl|tripl|quadrupl|trebl|squar|cub)(?:es?|ed|ing)"
    r"|multipl(?:y|ied|ying)|divid(?:e[ds]?|ing)|(?:increas|decreas|reduc|scal|rais)(?:es?|ed|ing)"
    r"|(?:add|subtract|deduct)(?:s|ed|ing)?|take\s+away|inverses?|invert(?:ed)?|negat(?:ed?|ions?|ives|ive\s+of)"
    r"|opposites?|reciprocals?|complements?|absolute|modul(?:us|i)|(?:floor|ceiling)s?\s+of|(?:co)?(?:sine|tangent|secant)s?"
    r"|(?:arc)?(?:sin|cos|tan)|log(?:arithm)?s?|ln|exp(?:onent(?:ial)?s?)?|roots?|powers?|factorials?|percent(?:age)?"
    r"|difference|product|ratio|quotient|remainder|mod|(?:more|less|greater|fewer)\s+than"
    r"|(?:third|quarter|fourth|fifth|sixth|seventh|eighth|ninth|tenth)s?\s+of"
    r"|(?:for|to|on|from)\s+(?:each|every)"
    r"|(?<!standard\s)deviations?"
    r"|as\s+(?:the|your|my)\s+final\s+(?:answer|result))\b",
    re.IGNORECASE,
)
# With no call to take out, a remainder's own words are the question.
_DIVISION = re.compile(
    r"\b(?:mod(?:ulo|ulus)?|remainder|quotient|divided?)\b",
    re.IGNORECASE,
)
_REMAINDER = re.compile(r"\b(?:mod(?:ulo|ulus)?|remainder|quotient)\b", re.IGNORECASE)
# "Lap times" are no arithmetic: the word must act on something.
_TIMES = re.compile(
    rf"(?:[\d)$}}{_HOLE}]|\b(?:two|three|four|five|six|seven|eight|nine|ten))\s*times\b"
    rf"|\btimes\s+(?:the\s+)?(?:\w+\s+)?[\d({{$\\{_HOLE}]",
    re.IGNORECASE,
)
# "The geometric mean", "a moving average": another function than the one the reader knows.
_ANOTHER_KIND = re.compile(
    r"\b(?:geometric|harmonic|weighted|trimmed|truncated|quadratic|moving|rolling|running|relative"
    rf"|cumulative)\s+{_HOLE}",
    re.IGNORECASE,
)
# Signs that are arithmetic where no call was found: ``60-1``, ``12 x 5``, "60 over 2".
_BARE_SIGN = re.compile(r"\d(?:-| ?x ?| over )\d|\\(?:[dt]?frac|sqrt|times|cdot|div)(?![A-Za-z])")
_SIGNED_NUMBER = re.compile(r"(?:[+*/^\u00d7\u00f7\u2212]|-(?=\s))\s*\d|\d\s*[*\u00d7]")
# "2 gcd(4,6)", "2 x gcd(4,6)", "5 (gcd(4,6))": a factor, not the question's number, unless it
# is called one ("Q3 gcd(4,6)").
_FACTOR = re.compile(
    rf"\d[ \t]*(?:(?:[x*\u00d7\u00b7]|over|times)[ \t]*)?[({{\[$]*[ \t]*{_HOLE}", re.IGNORECASE
)
_CALLED_NUMBER = re.compile(
    r"(?:\b(?:question|problem|exercise|task|part|number|no|ex|q)\.?|#)[ \t]*\d+", re.IGNORECASE
)
# "Explain why we divide by the number of values" asks for words, not for a step.
_EXPLAIN = re.compile(
    r"\b(?:explain(?:ing)?|show(?:ing)?|describe|say|tell)\s+(?:me\s+)?(?:why|how(?!\s+to\b)|what|when)\b"
    r"[^.\n?!]*(?=[.\n?!]|$)"
    r"|\bproduct\s+of\s+(?:its\s+)?(?:prime|power)|\bin\s+(?:exponent(?:ial)?|power)\s+(?:form|notation)\b"
    # "Using factorials", "Show the square root step", "Write the formula with factorials"; not
    # "use the squared values in the formula", which changes the data.
    r"|\b(?:using|use|show(?:ing)?|write|with)\b(?:\s+(?!in\b|\w+ed\b)[A-Za-z]+){0,4}?\s+"
    r"\b(?:factorials|factorial\s+(?:notation|formula|form|method)|(?:formula|method|step)s?\b(?!\s+(?:of|to)\b))"
    r"(?:\s+with\s+factorials)?",
    re.IGNORECASE,
)
# "For these 3 scores", "(2 marks)", "[2]", "in 3 steps", "page 45", "Exercise 5.2 #4": a number
# that is no part of the sum.
_HOW_MANY = re.compile(
    r"\b\d+\s*(?:marks?|points?|pts?|mks|lines?|steps?|words|sentences|minutes?|mins?|years?\s+old|[ap]m)\b"
    r"|\[\d\](?=[\s.?]*$)"
    r"|\b(?:page|pg?\.|grade|year|class|chapter|section|unit|lesson|form|day|week|exercise|ex\.?|worksheet"
    r"|homework|test|quiz|set|task|question|problem|part|no\.?)\s*#?\d+(?:\.\d+)*(?:\s*#\d+)?(?![\d(])\b"
    r"|\b(?:these|those|the\s+following|all)\s+\d+\s+(?!times\b)[A-Za-z]+s\b",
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
    r"^[ \t]*\(?\d+(?:[.):](?!\d)"
    r"|(?=[ \t]+(?!times\b|more\b|less\b)[A-Za-z$\\\ue000](?!\s*(?:\d|=))))"
    r"|(?:\b(?:question|problem|exercise|part|number|no|ex|q)\.?|#)[ \t]*\d+[.):]?"
    r"|\b\d+(?:st|nd|rd|th)\b",
    re.IGNORECASE | re.MULTILINE,
)
# "Task 2:", "3b)", "Page 12, #4:", "Section 2.1 Q3:": a label that opens the line.
_LABEL = re.compile(
    r"^[ \t]*+\(?(?!(?:add|subtract|multiply|divide|times|plus|minus|take|double|half)\b)"
    r"(?:[A-Za-z]{0,12}+\.?[ \t]?#?\d{1,3}(?:\.\d{1,2})*+[a-z]?(?![A-Za-z]),?[ \t]*+){1,3}[:)]",
    re.IGNORECASE | re.MULTILINE,
)
_LETTER_VALUE = re.compile(r"\b[A-Za-z]\s*=\s*-?\d+(?:\.\d+)?(?=\s*(?:[,;.$)\n]|and\b|$))")
_FACTORIAL = re.compile(r"[ \t]*!")
# "Find gcd(12,18)!" ends a sentence; ``$gcd(12,18)!$`` is a factorial.
_SAID = re.compile(rf"\s*!{CLOSING_BANG.pattern}", re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z]{2}")
# "5 factorial": the operation is the call.
_CALLED = re.compile(r"\d+\s+factorial|factorial|inverse|\d[^a-z]*mod", re.IGNORECASE)
# "The remainder of 17 mod 5" is 17 mod 5.
_REMAINDER_OF = re.compile(r"\bremainder\s+of\s+\$?$", re.IGNORECASE)
_POWERED_INVERSE = re.compile(r"inverse[^^]*\^", re.IGNORECASE)  # its power alone was read
_CALL_NAME = re.compile(r"(?:\\operatorname\{\w+\}|\\?[A-Za-z]+)\s*[({]")
_COMMAND = re.compile(r"\\[A-Za-z]|[\u221a-\u221c]|\d\s*[\^\u00d7\u00f7]")
_SENTENCE = re.compile(r"\n|[.?!;]\s")
_VALUE_OR_SIGN = re.compile(
    rf"\d|[+*^%|\u00d7\u00f7\u00b7\u2212\u221a-\u221c]|\\|(?<![A-Za-z])/|/(?![A-Za-z])|\)\s*!"
    # A dash is the sentence's unless it is glued to what follows or stands between two calls.
    rf"|(?<!\S)-(?=[A-Za-z])|-[({{$]*{_HOLE}|{_HOLE}[)}}$]*\s*(?:[-x]|over)\s*(?:the\s+)?[({{$]*{_HOLE}"
    rf"|{_HOLE}{_HOLE}"
    # ``C(4,2)π``, ``C(4,2)x``.
    rf"|π|\bpi\b|{_HOLE}[A-Za-z]"
    # "the sum of 10C3 and 10C4": a list whose values are calls.
    rf"|\b(?:{_LONG_NAMES}|total)\s+(?:of\s+)?(?:the\s+)?[({{\[$]*{_HOLE}",
    re.IGNORECASE,
)


def without_quoted_formula(message: str) -> str:
    """``message`` without a formula it only quotes, in letters, which holds no value of its own."""

    def kept(quoted: re.Match[str]) -> str:
        text = quoted[0]
        method = _METHOD.search(text) and _LETTER.search(text)
        return " " if method or _LETTER_FACTORIAL.search(text) else text

    return _QUOTED_FORMULA.sub(kept, message)


def _name_alone(gloss: re.Match[str]) -> str:
    return gloss[0] if _OPERATION.search(gloss[0]) else gloss[1]


def call_has_company(message: str) -> bool:
    """A counting or list call in ``message`` is one part of a calculation, not all of it."""
    message = _BLANKS.sub(lambda run: "\n" if "\n" in run[0] else " ", message)
    message = _EXPLAIN.sub("", without_quoted_formula(message))
    if _OF_ANOTHER.search(message):
        return True
    text = _NO_VALUE.sub("", _MARKS.sub("$", _GLOSS.sub(_name_alone, message)))
    text = fold_superscript_runs(text).translate(OPERATORS)
    *_, rounding = asked_rounding(text)
    if rounding is not None:
        text = f"{text[: rounding[0]]} {text[rounding[1] :]}"
    left, at = "", 0
    calls = _calls(text)
    lists = _BRACKETED_LIST.findall(text)
    if _PAIRED.search(text) and len(lists) > 1:
        if _OTHER_FIT.search(text) or any(
            _COMMAND.search(data) or _MIXED.search(data) for data in lists
        ):
            return True
        text = _BRACKETED_LIST.sub("", text)
        calls = [named.span() for named in _PAIRED.finditer(text)]
    if calls is None or _MIXED.search(text):
        return True
    asked = [text[start:end] for start, end in calls]
    both = any(map(_DIVISOR.match, asked)) and any(map(_MULTIPLE.match, asked))
    if len(asked) > (2 if both else 1):
        return True  # "5C2 and 5C3": one was answered; a gcd and an lcm both are
    if not calls:  # "How many ways can …", "the remainder of 17 divided by 5"
        rest = _DIVISION.sub("", text) if _REMAINDER.search(text) else text
        return bool(
            _OPERATION.search(rest)
            or _TIMES.search(rest)
            or _SIGNED_NUMBER.search(rest)
            or _BARE_SIGN.search(rest)
            or _FACTORED_LIST.search(_HOW_MANY.sub("", rest))
        )
    for start, end in calls:
        if _OPERATION.search(text[start:end]) and not _CALLED.match(text[start:end]):
            return True
        if _worked_value(text[start:end]) or _POWERED_INVERSE.match(text, start, end):
            return True
        said = "$" not in text and _WORD.search(text[:start]) and _SAID.match(text, end)
        if text[end - 1] in ")}" and not said and _FACTORIAL.match(text, end):
            return True  # "5C2!" is said with feeling; after a bracket the ``!`` is the maths'
        before = text[at:start]
        if "mod" in text[start:end]:
            before = _REMAINDER_OF.sub("", before)
        left += before + _HOLE
        at = end
    left = _HOW_MANY.sub("", left + text[at:])
    if (
        _OPERATION.search(left)
        or _ANOTHER_KIND.search(left)
        or _TIMES.search(left)
        or _FACTOR.search(_CALLED_NUMBER.sub("", left))
    ):
        return True
    left = _LETTER_VALUE.sub("", _NUMBERED.sub("", _LABEL.sub("", _GROUPED.sub(r"\1", left))))
    if any(
        _HOLE in formula and _ONLY_CALLS.fullmatch(formula) is None
        for formula in _SPAN.findall(left)
    ):
        return True
    return any(
        (_VALUE_OR_SIGN if _HOLE in sentence else _SIGNED_NUMBER).search(sentence)
        for sentence in _SENTENCE.split(left)
    )


def _worked_value(call: str) -> bool:
    """A value of the call is a calculation of its own (``mean(\\frac{1}{2},3)``), whose digits
    the reader would take for the data."""
    name = _CALL_NAME.match(call)
    if name is None:
        return _ROOT.search(call) is not None  # "mean of \u221a9, 5"; "5 choose 2" has none
    data = call[name.end() :]
    return _COMMAND.search(data) is not None or _CALL.search(data) is not None


def _calls(text: str) -> list[tuple[int, int]] | None:
    """Where each call starts and ends; None when one never closes, so nothing tells its end."""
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
        if end == 0:
            return None
        found.append((call.start(), end))
    return found


def _close(text: str, at: int) -> int:
    """Past the bracket that closes the one at ``at``, or 0."""
    opens, closes, depth = text[at], _CLOSES[text[at]], 0
    for index in range(at, min(len(text), at + _LONGEST_CALL)):
        depth += (text[index] == opens) - (text[index] == closes)
        if depth == 0:
            return index + 1
    return 0
