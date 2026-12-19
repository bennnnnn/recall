# ruff: noqa: RUF001, RUF002 - the maths signs matched below are the point
"""One piece of a reply as live talk says it: words, never the marks that draw it.

Live talk's turn asks for a spoken reply (no markdown, maths and units in words, the chat's
voice note, ``chat.prompt_constants.voice``); this is the net under it, for a model that
still writes a mark. Every language loses the markdown (headings, bold, list bullets, links
but their words, inline code marks), the emoji (``spoken_text.without_emoji``: Kokoro reads
them by name) and the LaTeX commands. English also hears its maths and units said as words:
"45 km/h" is "45 kilometres per hour", "x^2" is "x squared", "3 × 4" is "3 times 4". In
another language the signs stay (× ÷ ² ° %), which its voice reads in its own words.
"""

from __future__ import annotations

import re

from app.services.spoken.spoken_text import without_emoji

_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_HEADING = re.compile(r"^\s*#{1,6}\s+", re.MULTILINE)
_BULLET = re.compile(r"^\s*[-*+•]\s+", re.MULTILINE)
_QUOTE = re.compile(r"^\s*>\s?", re.MULTILINE)
_EMPHASIS = re.compile(r"(\*\*|__|~~)(.+?)\1")
_ITALIC = re.compile(r"(?<![\w*])[*_](?=\S)(.+?)(?<=\S)[*_](?![\w*])")
_CODE = re.compile(r"`([^`]*)`")
# Maths a reply writes as LaTeX. A single-dollar span is maths only when it holds a LaTeX
# mark (a command, a power, a brace, an equals sign): "$5 and $10" is money.
_MATHS_SPAN = re.compile(r"\$\$(.+?)\$\$|\$([^$]*[\\^_{}=][^$]*)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]")

# LaTeX to plain signs, for every language.
_FRAC = re.compile(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}")
_SQRT = re.compile(r"\\sqrt\{([^{}]*)\}")
_TEXT = re.compile(r"\\(?:text|mathrm|mathbf|operatorname|mathit)\{([^{}]*)\}")
# A command is read whole (``\left`` is never ``\le`` and "ft"): a name of letters, or one
# mark (``\,``, ``\ ``, ``\%``). Each says its sign, a function its name; any other goes.
_COMMAND = re.compile(r"\\([A-Za-z]+|[^A-Za-z])")
_SIGNS = {
    "times": "×",
    "cdot": "×",
    "div": "÷",
    "pm": "±",
    "approx": "≈",
    "leq": "≤",
    "le": "≤",
    "geq": "≥",
    "ge": "≥",
    "neq": "≠",
    "ne": "≠",
    "pi": "π",
    "theta": "θ",
    "infty": "∞",
    "to": "→",
    "rightarrow": "→",
    "degree": "°",
    "circ": "°",
    "%": "%",
    ",": " ",
    ";": " ",
    ":": " ",
    " ": " ",
    "quad": " ",
    "qquad": " ",
}
_FUNCTIONS = frozenset(
    {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "log", "ln", "exp"}
    | {"lim", "max", "min"}
)
_DEGREES = re.compile(r"\^\{?\\circ\}?")

# English words for what is left (the phone's read-aloud says the same, lib/math/speechWords).
_POWER = re.compile(r"\^\{?(-?\w+)\}?")
_SUBSCRIPT = re.compile(r"_\{?(\w+)\}?")
_UNIT_WORDS = (
    ("km/h", "kilometres per hour"),
    ("m/s²", "metres per second squared"),
    ("m/s^2", "metres per second squared"),
    ("m/s", "metres per second"),
    ("mph", "miles per hour"),
    ("km", "kilometres"),
    ("cm", "centimetres"),
    ("mm", "millimetres"),
    ("kg", "kilograms"),
    ("mg", "milligrams"),
    ("mL", "millilitres"),
    ("ml", "millilitres"),
    ("kJ", "kilojoules"),
    ("kW", "kilowatts"),
    ("Hz", "hertz"),
    ("°C", "degrees Celsius"),
    ("°F", "degrees Fahrenheit"),
    ("°", "degrees"),
    ("km²", "square kilometres"),
    ("cm²", "square centimetres"),
    ("cm³", "cubic centimetres"),
    ("mm²", "square millimetres"),
    ("m²", "square metres"),
    ("m³", "cubic metres"),
    ("min", "minutes"),
    ("h", "hours"),
    ("s", "seconds"),
    ("m", "metres"),
    ("g", "grams"),
    ("L", "litres"),
    ("N", "newtons"),
    ("J", "joules"),
    ("W", "watts"),
    ("V", "volts"),
    ("A", "amps"),
    ("Ω", "ohms"),
    ("%", "percent"),
)
# Units that are also ordinary text after a number: a capital letter before a word ("2 A
# grades", "Grade 7 B students") and the s of a decade ("the 1990s", "80s music").
_AMBIGUOUS_UNIT = {
    "A": r"(?!\s+[a-z])",
    "N": r"(?!\s+[a-z])",
    "J": r"(?!\s+[a-z])",
    "W": r"(?!\s+[a-z])",
    "V": r"(?!\s+[a-z])",
    "L": r"(?!\s+[a-z])",
    "s": "",
}


def _unit_pattern(unit: str) -> str:
    if unit == "s":
        return r"(?<!0)s"
    return re.escape(unit) + _AMBIGUOUS_UNIT.get(unit, "")


# A unit right after a number ("45 km/h", "9.8m/s²", "20%"), never inside a word.
_UNIT_AFTER_NUMBER = re.compile(
    r"(?<=\d)\s?("
    + "|".join(_unit_pattern(unit) for unit, _ in sorted(_UNIT_WORDS, key=lambda u: -len(u[0])))
    + r")(?![\w/²³^])"
)
_UNIT_SAY = dict(_UNIT_WORDS)
_ENGLISH_SIGNS = (
    ("²", " squared"),
    ("³", " cubed"),
    ("×", " times "),
    ("÷", " divided by "),
    ("±", " plus or minus "),
    ("≈", " is about "),
    ("≤", " is at most "),
    ("≥", " is at least "),
    ("≠", " is not "),
    ("=", " equals "),
    ("π", "pi"),
    ("√", "the square root of "),
    ("∞", "infinity"),
    ("→", " to "),
    ("−", " minus "),
)
_MINUS_BETWEEN_NUMBERS = re.compile(r"(?<=\d)\s+-\s+(?=\d)")
# A slash between numbers is a fraction ("3/4"), never a date's (12/25/2026) nor "24/7".
_SLASH_BETWEEN_NUMBERS = re.compile(r"(?<=[\d)])\s*/\s*(?=[\w(])")
_DATE = re.compile(r"\b\d{1,4}/\d{1,2}/\d{1,4}\b")
_AROUND_THE_CLOCK = re.compile(r"\b24/7\b")


def _over(text: str) -> str:
    """Each fraction's slash said "over"; a date's slashes left for the voice to read."""
    dates = [match.span() for match in _DATE.finditer(text)]

    def said(match: re.Match[str]) -> str:
        if any(start <= match.start() < end for start, end in dates):
            return match.group(0)
        return " over "

    return _SLASH_BETWEEN_NUMBERS.sub(said, text)


def _fraction(match: re.Match[str]) -> str:
    """``a/b``, each side in brackets only when it is more than one term."""
    sides = [part if re.fullmatch(r"[\w.]+", part) else f"({part})" for part in match.groups()]
    return "/".join(sides)


def _command(match: re.Match[str]) -> str:
    name = match.group(1)
    if name in _FUNCTIONS:
        return f"{name} "
    return _SIGNS.get(name, "")


def _latex_to_signs(maths: str) -> str:
    text = _DEGREES.sub("°", _TEXT.sub(r"\1", maths))
    # Innermost first, until nothing is left to fold: ``\frac{\sqrt{3}}{2}`` is a fraction
    # once its root is folded, and a root may hold a fraction.
    while True:
        folded = _SQRT.sub(r"√(\1)", _FRAC.sub(_fraction, text))
        if folded == text:
            break
        text = folded
    text = _COMMAND.sub(_command, text)
    return text.replace("{", "").replace("}", "")


def _power_words(match: re.Match[str]) -> str:
    power = match.group(1)
    if power == "2":
        return " squared"
    if power == "3":
        return " cubed"
    return f" to the power of {power}"


def _english_words(text: str) -> str:
    text = _UNIT_AFTER_NUMBER.sub(lambda m: f" {_UNIT_SAY[m.group(1)]}", text)
    text = _POWER.sub(_power_words, text)
    text = _SUBSCRIPT.sub(r" \1", text)
    text = _MINUS_BETWEEN_NUMBERS.sub(" minus ", text)
    text = text.replace("+", " plus ")
    text = _AROUND_THE_CLOCK.sub("twenty-four seven", text)
    text = _over(text)
    for sign, words in _ENGLISH_SIGNS:
        text = text.replace(sign, words)
    return text


def _maths(match: re.Match[str]) -> str:
    inner = next(group for group in match.groups() if group is not None)
    return _latex_to_signs(inner)


def spoken(piece: str, language: str | None) -> str:
    """``piece`` as words to say in ``language`` (an ISO 639-1 code; None: unclear)."""
    text = _MATHS_SPAN.sub(_maths, piece)
    text = _LINK.sub(r"\1", text)
    text = _URL.sub("", text)
    text = _CODE.sub(r"\1", text)
    text = _HEADING.sub("", text)
    text = _BULLET.sub("", text)
    text = _QUOTE.sub("", text)
    for _ in range(2):
        text = _EMPHASIS.sub(r"\2", text)
    text = _ITALIC.sub(r"\1", text)
    text = without_emoji(text)
    if language == "en":
        text = _english_words(text)
    return " ".join(text.split()).strip()
