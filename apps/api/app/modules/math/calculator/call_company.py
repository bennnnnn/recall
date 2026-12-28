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
    r"|standard\s+deviation|std\s+dev|interquartile\s+range|iqr|percentile|quartiles?)"
)
_NUMBER = r"[+-]?\$?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?(?:/\d+(?:\.\d+)?)?"
_LIST = rf"{_NUMBER}(?:(?:\s*(?:,\s*and|[,;]|and|&)\s*|\s+(?![+-])){_NUMBER})+"
# ``mean of 2, 4 and 6``, ``gcd 12, 18``, ``mean of my scores: 2, 4``, ``5 choose 2``.
_WORDED = (
    rf"(?<![A-Za-z]){_LONG_NAMES}\b[^\d\n.?!+*/^\\]{{0,80}}?{_LIST}(?:\s*[)\]}}$])?"
    r"|(?<![\w.])\d+\s+(?:choose|permute|permutations?|combinations?)\s+\d+"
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
    r"|\bpearson(?:'s)?(?:\s+r)?\b",
    re.IGNORECASE,
)
_BRACKETED_LIST = re.compile(r"\[[\d\s.,;+\-]*+\]")
# Stands where a call was.
_HOLE = "\ue000"
_SPAN = re.compile(r"\$([^$\n]+)\$")
_GROUPED = re.compile(rf"[({{\[]\s*({_HOLE})\s*[)}}\]](?!\s*!)")
# A formula that is the call: ``y = …``, ``… =``, or a few with commas between.
_ONLY_CALLS = re.compile(rf"\s*(?:[A-Za-z]\w*\s*=\s*)?{_HOLE}(?:\s*,\s*{_HOLE})*\s*[=?.,:]*\s*")

# What may be done to a value or to each value of a list, by name: one list for the words beside
# a call, inside it and in a sentence after it. Not what only describes the data: "the negative
# numbers -2, -4", "the areas in square metres", "the floor areas".
_FUNCTION_OF = (
    r"(?:arc)?(?:sine|cosine|tangent|cosecant|secant|cotangent)s?|log(?:arithm)?s|log(?:arithm)?\s+of"
    r"|exponentials?|reciprocals?|inverses?|negatives|opposites|(?:negative|opposite)\s+of|negations?"
    r"|complements?|factorials|roots?(?!\s+lengths?\b)|(?:third|fourth|fifth|n-?th)\s+powers?"
    r"|(?:square|cube)s?(?!\s+(?:numbers?|units?|feet|foot|ft|inch(?:es)?|yards?|miles?|[ckm]?m"
    r"|(?:centi|milli|kilo)?met(?:re|er)s?)\b)"
    r"|absolute|modul(?:us|i)|(?:floor|ceiling)s?\s+of"
)
_CHANGES = (
    r"plus|minus|twice|thrice|double[ds]?|triple[ds]?|quadruple[ds]?|treble[ds]?|halve[ds]?|squared|cubed"
    r"|multipl(?:y|ied)|divided?|increased|decreased|reduced|scaled|added|subtracted|deducted|raised\s+(?:to|by)"
)
# Arithmetic in words beside the call ("Double the …", "… squared"). "Lap times" and "half
# marathon" are no arithmetic: those two words must act on something.
_ARITHMETIC = re.compile(
    rf"\b(?:{_CHANGES}|{_FUNCTION_OF}|factorial|percent|add|subtract|deduct|increase|decrease|raise"
    r"|difference|product|ratio|quotient|(?:more|less|greater|fewer)\s+than|(?:in|by)\s+half"
    r"|powers?|exponent|mod|remainder|take\s+away|(?:arc)?(?:sin|cos|tan)|ln|exp"
    r"|(?:third|quarter|fourth|fifth|sixth|seventh|eighth|ninth|tenth)s?\s+of)\b"
    rf"|\bhalf\s+(?:of\s+)?(?:the\s+)?(?:\w+\s+)?[({{$]*{_HOLE}"
    rf"|(?:[\d)$}}{_HOLE}]|\b(?:two|three|four|five|six|seven|eight|nine|ten))\s*times\b"
    rf"|\btimes\s+(?:the\s+)?(?:\w+\s+)?[\d({{$\\{_HOLE}]",
    re.IGNORECASE,
)
# A later sentence that works on the answer: "Use the result + 1".
_THE_ANSWER = re.compile(rf"\b(?:it|its|result|answer|value|{_LONG_NAMES})\b", re.IGNORECASE)
_WORKED_ON = re.compile(
    rf"\b(?:{_CHANGES}|{_FUNCTION_OF}|percent(?:age)?\s+of|(?:more|less)\s+than\s+(?:it|this|that|the)"
    r"|(?:difference|product|ratio|quotient|sum)\b[^\n]{0,60}?\d)",
    re.IGNORECASE,
)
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
    rf"\b(?:explain(?:ing)?|show(?:ing)?|describe|say|tell)\s+(?:me\s+)?(?:why|how|what|when)\b"
    rf"[^.\n?!{_HOLE}]*(?=[.\n?!]|$)",
    re.IGNORECASE,
)
# In a sentence of its own: "Then double it."
_THEN = re.compile(
    r"\b(?:double|triple|quadruple|halve|square|cube|multiply|divide|add|subtract|deduct|increase"
    r"|decrease|reduce|scale|raise|negate|invert)\b|\btake\s+(?:away|half|twice)\b"
    r"|\b(?:for|to|on|from)\s+(?:each|every)\s+(?:value|number|score|term|one)\b"
    rf"|\b(?:its|the|this|that|their)\s+(?:{_FUNCTION_OF}|factorial|(?:square|cube)\s+root|double|triple|half)\b"
    rf"|\b(?:twice|thrice|half|{_FUNCTION_OF})\s+(?:of\s+)?(?:it|this|that|the\s+(?:result|answer|value))\b",
    re.IGNORECASE,
)
# Inside a call an operation works on the data ("the squares of 2, 4", "the roots of the numbers
# 4, 9", "twice 2, 4", "the squared values 2, 4"); a description does not ("the reduced prices 20,
# 30", "the roots of the plants 20, 30").
_CHANGED_DATA = re.compile(
    rf"\b(?:{_FUNCTION_OF}|double|triple|half|(?:square|cube)\s+roots?|(?:squared|cubed|absolute|doubled"
    r"|halved|tripled)\s+(?:values?|numbers?))(?:\s*\([^()\n]{0,40}\))?(?<!\bof)\s+(?:of|values\s+of|numbers\s+of)"
    r"(?:\s+(?:the|these|all|following|given|first|data|set|list|numbers?|values?|integers?))*+\s*:?\s*[-+(\[{$]*\d"
    r"|\b(?:squared|cubed|absolute|doubled|halved|tripled)\s+(?:values?|numbers?|data)\b"
    r"|\b(?:plus|minus|twice|thrice|half\s+of|(?:multiplied|divided|increased|decreased|reduced|scaled)\s+by"
    r"|added\s+to|subtracted\s+from|raised\s+(?:to|by))\b"
    r"|\b(?:double|triple|half)\s+[-+]?\d"
    # An operation whatever the data are called: "the squares of the scores 2, 4".
    r"|\b(?:squares|cubes|(?:square|cube)\s+roots|reciprocals|negatives|(?:co)?sines|logarithms|logs"
    r"|(?:absolute|squared|cubed)\s+values)\s+of\b[^\d\n.?!]{0,60}\d",
    re.IGNORECASE,
)
# A sentence that makes the final answer out of the call's value: "Use its reciprocal as the final
# answer", "add 5 to the result to get the final answer".
_ANOTHER_FINAL = re.compile(
    r"\b(?:as|for|get|gives?|is)\s+(?:the|your|my)\s+final\s+(?:answer|result)\b", re.IGNORECASE
)
# "For these 3 scores": how many there are, no part of the sum.
_HOW_MANY = re.compile(
    r"\b(?:these|those|the\s+following|all)\s+\d+\s+(?!times\b)[A-Za-z]+s\b", re.IGNORECASE
)
# With no call to take out ("How many ways can …"): the count itself is worked on.
_COUNT_CHANGED = re.compile(
    r"\b(?:twice|thrice)\b|\b(?:plus|minus|times|double|triple|half(?:\s+of)?|root\s+of|square|cube|than"
    r"|divide|to|from)\s+the\s+(?:total\s+)?number\s+of\b"
    # "What is half the totient of 10?", "Find the square of the remainder of 17 mod 5".
    r"|\b(?:what\s+is|what's|find|calculate|compute|evaluate|work\s+out|give|determine)\s+(?:the\s+)?"
    r"(?:half|double|triple|(?:square|cube)(?:\s+root)?\s+of|(?:reciprocal|negative|factorial)\s+of)"
    r"\s+(?:of\s+)?the\b",
    re.IGNORECASE,
)
# "the sum of the mean of 2, 4 and 6 and 3", "the mean of the sample variance of …".
_OF_ANOTHER = re.compile(
    rf"\b(?:{_LONG_NAMES}|total|factorial)\s+of\s+(?:the\s+)?"
    rf"(?:(?:sample|population)\s+)?(?:{_LONG_NAMES}|factorial)\b",
    re.IGNORECASE,
)
# "the mean (of the squared values) of", not "the mean (sum divided by count) of".
_CHANGING_GLOSS = re.compile(
    rf"\(\s*(?:(?:of|after|once|when|with|for)\b[^()]*\b)?(?:the\s+)?(?:{_CHANGES}|{_FUNCTION_OF})\b",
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


def call_has_company(message: str) -> bool:
    """A counting or list call in ``message`` is one part of a calculation, not all of it."""
    if _ANOTHER_FINAL.search(message):
        return True
    message = without_quoted_formula(message)
    if any(_CHANGING_GLOSS.search(gloss[0]) for gloss in _GLOSS.finditer(message)):
        return True  # "the mean (of the squared values) of"
    message = _GLOSS.sub(r"\1", message)
    if _OF_ANOTHER.search(message):
        return True
    text = _NO_VALUE.sub("", _MARKS.sub("$", message))
    left, at = "", 0
    calls = _calls(text)
    if _PAIRED.search(text) and len(_BRACKETED_LIST.findall(text)) > 1:
        text = _BRACKETED_LIST.sub("", text)
        calls = [named.span() for named in _PAIRED.finditer(text)]
    if not calls:
        return _COUNT_CHANGED.search(text) is not None
    for start, end in calls:
        if _CHANGED_DATA.search(text[start:end]):
            return True
        if text[end - 1] in ")}" and _FACTORIAL.match(text, end):
            return True  # "5C2!" is said with feeling; after a bracket the ``!`` is the maths'
        left += text[at:start] + _HOLE
        at = end
    left = _HOW_MANY.sub("", _EXPLAIN.sub("", left + text[at:]))
    if _FACTOR.search(_CALLED_NUMBER.sub("", left)):
        return True
    left = _LETTER_VALUE.sub("", _NUMBERED.sub("", _LABEL.sub("", _GROUPED.sub(r"\1", left))))
    if any(
        _HOLE in formula and _ONLY_CALLS.fullmatch(formula) is None
        for formula in _SPAN.findall(left)
    ):
        return True
    return any(
        _VALUE_OR_SIGN.search(sentence) or _ARITHMETIC.search(sentence)
        if _HOLE in sentence
        else _THEN.search(sentence) or _works_on_the_answer(sentence)
        for sentence in _SENTENCE.split(left)
    )


def _works_on_the_answer(sentence: str) -> bool:
    if _THE_ANSWER.search(sentence) is None:
        return False
    return bool(_SIGNED_NUMBER.search(sentence) or _WORKED_ON.search(sentence))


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
