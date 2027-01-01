"""LaTeX arithmetic as plain numbers: a side of working read and worked out, never eval-ed.

Shared by the working check (one line's arithmetic) and the systems check (values put back
into the equations they solve). ``plain_arithmetic`` turns a LaTeX side into a Python
expression of numbers, or None when it holds a letter, a word or a unit it cannot drop;
``evaluate`` walks that expression with powers capped, so a reply cannot make the server
compute a huge number.
"""

from __future__ import annotations

import ast
import math
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from app.services.text.glyphs import fold_operator_glyphs
from app.services.text.md_fence_scan import iter_fences
from app.services.text.text_match import parens_balanced

_INLINE_CODE = re.compile(r"`[^`\n]*`")
# A digit before a fraction: "1\\frac{1}{2}" is a mixed number, never one times a half.
_MIXED_NUMBER = re.compile(r"\d\s*\\[dt]?frac\b")
# A mixed number read as one value: a whole and a proper fraction, as TeX ("1\\frac{3}{4}") or
# plainly on one line ("1 3/4"); never a power's or an index's digit ("x^2\\frac{1}{2}"), and a
# sentence's full stop may follow it. Run together, "1 3/4" read as 13/4 (STEM round,
# 2026-12-06).
_NOT_AFTER = r"(?<![\w.^_{])"
_TEX_MIXED_NUMBER = re.compile(
    rf"{_NOT_AFTER}(?P<whole>\d+)[^\S\n]*\\[dt]?frac\s*\{{\s*(?P<num>[1-9]\d*)\s*\}}\s*"
    r"\{\s*(?P<den>[1-9]\d*)\s*\}"
)
_PLAIN_MIXED_NUMBER = re.compile(
    rf"{_NOT_AFTER}(?P<whole>\d+)[^\S\n]+(?P<num>[1-9]\d*)[^\S\n]*/[^\S\n]*(?P<den>[1-9]\d*)"
    r"(?!\w|\.\d)"
)
INLINE_MATH = re.compile(r"(?<![\\$])\$(?!\$)([^$\n]+?)(?<!\\)\$(?!\$)")
# 3.98 \times 10^{-19} is one number: "a * 10^-19 / b * 10^-19" divides two of them.
# A closing brace is the power's only after its opening one: "\\frac{6.245 \\times 10^7}{…}"
# keeps the fraction's own brace (the line was read as no arithmetic at all).
# It opens on a number's first digit: a search from each digit of a long run read the rest of
# it again (quadratic, the regex scan of 2026-12-14), and the first finds every match a later
# one would.
_SCIENTIFIC = re.compile(
    r"(?<!\d)(\d+(?:\.\d+)?)\s*(?:\\times|\\cdot|\u00d7|\*)\s*10\s*\^\s*"
    r"(?:\{\s*([-+]?\d+)\s*\}|([-+]?\d+))"
)
# A word inside \text{} ("and", "for x = 3") joins two statements; it is not a unit.
_TEXT_WORD = re.compile(r"\\text\s*\{\s*[A-Za-z]{2,}(?:\s+[A-Za-z]+)*\s*\}")
_UNIT_WORDS = frozenset(
    {
        "kg",
        "mol",
        "cm",
        "mm",
        "km",
        "ms",
        "min",
        "hr",
        "Hz",
        "kHz",
        "MHz",
        "Pa",
        "kPa",
        "atm",
        "mL",
        "kJ",
        "MJ",
        "kW",
        "MW",
        "kWh",
        "eV",
        "keV",
        "MeV",
        "nm",
        "rad",
        "deg",
        "mph",
        "ft",
        "in",
        "lb",
        "lbs",
        "psi",
        "mmHg",
        "torr",
        "cal",
        "kcal",
        "Wh",
        "mA",
        "kV",
        "mV",
        "kN",
        "GW",
        "GJ",
        "mg",
        "ug",
    }
)
# sin 75°, \sin(60^\circ): a sine of degrees, the one function of an angle working writes.
# Its braces and brackets are its own only in pairs: "\frac{10 \sin 60^\circ}{…}" keeps the
# fraction's brace (maths round t05, 2026-12-02), "(2 \sin 30°)" its bracket.
_DEGREES = r"(-?\d+(?:\.\d+)?)\s*(?:°|\^\s*(?:\{\s*\\circ\s*\}|\\circ))"
_TRIG_DEGREES = re.compile(rf"\\(sin|cos|tan)\s*(?:\(\s*{_DEGREES}\s*\)|{_DEGREES})")
# The names a plain side may call, longest first: "sind" is a sine of degrees, "rsin" one
# of radians; "lgx" a log with no base written (base 10, or e: ``log_readings``).
# "asind" … "ratan" are an inverse sine … tangent in degrees or radians: no reading of a
# line writes them, only a card that recovers a rounded angle (``card_lists.known_value``).
_FUNCTIONS = (
    r"asind|acosd|atand|rasin|racos|ratan|"
    r"sqrt|abs|pi|sind|cosd|tand|rsin|rcos|rtan|lgx|lg|lbin|ln|exp|euler"
)
# ln 2, \\log_{10} 1000, \\sin 0.5: a function of one bare number, its brackets left out.
_BARE_ARGUMENT = re.compile(
    r"\\(ln|log|exp|sin|cos|tan)(\s*_\s*\{?\s*(?:10|2|e)\s*\}?)?\s+(-?\d+(?:\.\d+)?)(?![\d.]|\s*[\^\\A-Za-z])"
)
_LOG_BASE = re.compile(r"\\log\s*_\s*\{?\s*(10|2|e)\s*\}?")
_FUNCTION_NAMES = {"ln": "ln", "exp": "exp", "sin": "rsin", "cos": "rcos", "tan": "rtan"}
_NAMED_FUNCTION = re.compile(r"\\(ln|exp|sin|cos|tan|log)(?![A-Za-z])(?!\s*_)")
# Euler's number: \\mathrm{e}, or an e raised to a power with no letter before it.
_EULER = re.compile(r"\\(?:mathrm|text|rm)\s*\{\s*e\s*\}|(?<![A-Za-z\\])e(?=\s*\^)")
# A power of e that is e's own: a decimal or a sign in it ("e^{-0.5}", "e^{1.2}").
_EULER_POWER = re.compile(r"\s*\^\s*\{[^{}]*[.\-\\]")
# |90 - 82.5|: an absolute value, its bars around plain maths.
_ABSOLUTE = re.compile(r"\\?\|([^|]+)\\?\|")
# \\sqrt[3]{27}: a root of another degree.
_NTH_ROOT = re.compile(r"\\sqrt\s*\[\s*(\d+)\s*\]\s*\{([^{}]*)\}")
# A unit written out: never \\operatorname, which names a function (\\operatorname{ln}(2) is
# ln 2, not 2; review, #2520).
UNIT_GROUP = re.compile(r"\\(?:text|mathrm|textrm|rm)\s*\{[^{}]*\}(?:\s*\^\s*(?:\{[^{}]*\}|-?\d))?")
_FRAC = re.compile(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_SQRT = re.compile(r"\\sqrt\s*\{([^{}]*)\}")
_POWER = re.compile(r"\^\s*\{([^{}]*)\}")
# "l_{maj} = 2(10) = 20, l_{min} = 2(6) = 12": two statements in one line, each its own chain.
# A real comma (never "\\," or 1,500) or a \\quad, then a name and its "=".
_STATEMENTS = re.compile(r"(?:(?<!\\),\s+|;\s*|\\q?quad\s*)(?=[A-Za-z\\][^,;=]{0,40}=)")
MAX_EXPONENT = 64


def plain_arithmetic(tex: str) -> str | None:
    """A LaTeX side as a Python arithmetic expression, or None when it is not numbers."""
    # "1\\frac{1}{2}" is a mixed number, one and a half, never one times a half: no
    # arithmetic is read for it (review, #2520), nor for "1 1/2".
    if _MIXED_NUMBER.search(tex) or any(_proper(m) for m in _PLAIN_MIXED_NUMBER.finditer(tex)):
        return None
    text = tex.replace("\\left", "").replace("\\right", "")
    text = _SCIENTIFIC.sub(lambda m: f"({m[1]}e{m[2] or m[3]})", text)
    text = _TRIG_DEGREES.sub(lambda m: f" {m[1]}d({m[2] or m[3]})", text)
    text = _named_functions(text)
    text = re.sub(r"\\pi(?![A-Za-z])", " pi ", text)
    text = _TEXT_WORD.sub(lambda m: m.group(0) if _is_unit(m.group(0)) else "#", text)
    text = UNIT_GROUP.sub(" ", text)
    text = _ABSOLUTE.sub(r" abs(\1) ", text)
    for _ in range(4):
        text = _FRAC.sub(r"((\1)/(\2))", text)
        text = _NTH_ROOT.sub(r"((\2)**(1/(\1)))", text)
        text = _SQRT.sub(r"sqrt(\1)", text)
        text = _POWER.sub(r"**(\1)", text)
    text = fold_operator_glyphs(text)
    for latex, plain in (
        ("\\times", "*"),
        ("\\cdot", "*"),
        ("\\div", "/"),
        ("\\,", ""),
        ("\\;", ""),
        ("\\!", ""),
        ("\\ ", ""),
    ):
        text = text.replace(latex, plain)
    # 1{,}200 is a thousands mark; 2{,}5 a decimal comma (German, French working).
    text = re.sub(r"\{,\}(?=\d{3}(?!\d))", "", text)
    text = text.replace("{,}", ".")
    text = text.replace("^", "**").replace("{", "(").replace("}", ")")
    # Remove thousands separators before whitespace. In a measurement list
    # the three digits after a spaced comma are another observation.
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"\s+", "", text)
    letters = re.sub(rf"{_FUNCTIONS}|(?<=\d)e(?=[-+]?\d)", "", text)
    if not text or re.search(r"[A-Za-z\\%°',#]", letters):
        return None
    if not parens_balanced(text):
        # "3)" cut from "P(X=3)" is no number: a side not read whole is never checked.
        return None
    # 2(3), (2)(3), 25sqrt(73), 2pi, pi(3): a product written without a sign.
    text = re.sub(
        rf"(?<=[\d)])(?=\(|{_FUNCTIONS})|(?<=\))(?=\d)|(?<=pi|er)(?=[\d(]|{_FUNCTIONS})",
        "*",
        text,
    )
    return text


def _proper(mixed: re.Match[str]) -> bool:
    """A mixed number's match is one: its fraction proper ("12 500/25" is 12500/25)."""
    return int(mixed["num"]) < int(mixed["den"])


def improper(text: str) -> str:
    """``text`` with each mixed number as one fraction: "1 3/4" and "1\\frac{3}{4}" are
    "\\frac{7}{4}". ``plain_arithmetic`` reads none (above); a reader of values reads this."""

    def one(mixed: re.Match[str]) -> str:
        if not _proper(mixed):
            return mixed[0]
        den = int(mixed["den"])
        return f"\\frac{{{int(mixed['whole']) * den + int(mixed['num'])}}}{{{den}}}"

    return _PLAIN_MIXED_NUMBER.sub(one, _TEX_MIXED_NUMBER.sub(one, text))


# A log of any number base: "\log_{5} 20", "\log_3(50)".
_ANY_LOG_BASE = re.compile(
    r"\\log\s*_\s*\{?\s*(?P<base>\d+(?:\.\d+)?)\s*\}?\s*"
    r"(?:\{(?P<braced>[^{}]+)\}|\\left\((?P<left>[^()]+)\\right\)|\((?P<round>[^()]+)\)"
    # A bare argument ends the number: never a power's base or a thousands group ("2^{3}").
    r"|(?P<bare>\d+(?:\.\d+)?)(?![\d.{]|\s*[\^\\A-Za-z]))"
)


def change_of_base(tex: str) -> str:
    """``tex`` with each log of a number base written by the change of base, so
    ``plain_arithmetic`` reads it: "\\log_{5} 20" is "\\frac{\\ln(20)}{\\ln(5)}". A side of
    working keeps its log unread (``_named_functions``); an answer card's value is read so
    (``card_decimals``)."""

    def natural(match: re.Match[str]) -> str:
        argument = next(group for group in match.group("braced", "left", "round", "bare") if group)
        return rf"\frac{{\ln({argument})}}{{\ln({match['base']})}}"

    return _ANY_LOG_BASE.sub(natural, tex)


def _named_functions(text: str) -> str:
    """ln, log, exp, sin, cos and tan as the names a plain side calls (``_FUNCTIONS``); a
    bare number after one is its argument ("\\ln 2" is ln(2)). A log of another base than
    10, 2 or e stays as written, so the side is not read."""
    text = _EULER.sub(lambda m: " euler " if _is_euler(text, m) else m.group(0), text)
    text = _BARE_ARGUMENT.sub(lambda m: f"\\{m.group(1)}{m.group(2) or ''}({m.group(3)})", text)
    text = _LOG_BASE.sub(lambda m: {"10": " lg ", "2": " lbin ", "e": " ln "}[m.group(1)], text)
    return _NAMED_FUNCTION.sub(lambda m: f" {_FUNCTION_NAMES.get(m.group(1), 'lgx')} ", text)


def _is_euler(text: str, match: re.Match[str]) -> bool:
    """An e that is Euler's number: written upright, or raised to a decimal or a negative
    power ("e^{-0.5}"). "e^2", "1 - e^2" are a name squared (an eccentricity, a coefficient
    of restitution), never 7.39 (review, #2576)."""
    if match.group(0) != "e":
        return True
    return _EULER_POWER.match(text, match.end()) is not None


def plain_branches(tex: str) -> list[str] | None:
    """A side with one ± as its two plain sides, + first ("\\frac{4 \\pm 2}{2}" is "(4+2)/2"
    and "(4-2)/2"); a side without one as itself. None when it is not numbers."""
    signs = re.findall(r"\\pm|\\mp|\u00b1|\u2213", tex)
    if len(signs) > 1:
        return None
    if not signs:
        plain = plain_arithmetic(tex)
        return [plain] if plain is not None else None
    first, second = ("+", "-") if signs[0] in ("\\pm", "\u00b1") else ("-", "+")
    sides = [plain_arithmetic(tex.replace(signs[0], sign, 1)) for sign in (first, second)]
    return [side for side in sides if side is not None] if all(sides) else None


# The SI symbols of one or two letters, beside the longer unit words.
_SI_SYMBOLS = frozenset(
    {"m", "s", "g", "A", "V", "W", "J", "N", "K", "L", "C", "F", "T", "h", "Pa", "Hz", "Ω"}
)


def is_unit_word(word: str) -> bool:
    """``word`` is a unit's symbol or short name ("cm", "kJ", "m", "Ω")."""
    return word in _UNIT_WORDS or word in _SI_SYMBOLS


def _is_unit(text_group: str) -> bool:
    inner = text_group[text_group.index("{") + 1 : -1].strip()
    return inner in _UNIT_WORDS


def evaluate(expression: str, *, natural_log: bool = False) -> float | None:
    """``expression`` worked out, or None. ``natural_log``: a log with no base written is ln,
    not the base-10 log school working means by it (``log_readings``)."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError:
        return None
    try:
        value = _walk(tree.body, natural_log)
    except (ArithmeticError, ValueError):
        return None
    return value if value is not None and math.isfinite(value) else None


# Float arithmetic's error, as a part of the size of the terms it works with.
FLOAT_EDGE = 1e-12
_BOUNDED = frozenset({"sind", "cosd", "rsin", "rcos"})


def magnitude(expression: str) -> float | None:
    """The size of the terms ``expression`` works with: what ``evaluate``'s float error is a
    tiny part of. A sum is as large as its terms together, and a sine or cosine as 1, so
    300 cos 90° is of size 300 though worth 1.8e-14, float's residue of 0 (QA, 2026-12-17:
    "W_g = 300(0)" was called a slip of 300 cos 90°)."""
    try:
        tree = ast.parse(expression, mode="eval")
        size = _size(tree.body)
    except (SyntaxError, ArithmeticError, ValueError):
        return None
    return size if size is not None and math.isfinite(size) else None


def _size(node: ast.AST) -> float | None:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        return _size(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Sub | ast.Mult):
        left, right = _size(node.left), _size(node.right)
        if left is None or right is None:
            return None
        return left * right if isinstance(node.op, ast.Mult) else left + right
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left, right = _size(node.left), _walk(node.right)
        return None if left is None or not right else left / abs(right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _BOUNDED:
        return 1.0
    value = _walk(node)
    return None if value is None else abs(value)


def log_readings(expression: str) -> list[float]:
    """The values ``expression`` may mean: a log with no base is base 10 in school working
    (pH, decibels) and e in calculus, so it has both; anything else has one."""
    values = [evaluate(expression)]
    if "lgx(" in expression:
        values.append(evaluate(expression, natural_log=True))
    return [value for value in values if value is not None]


def _walk(node: ast.AST, natural_log: bool = False) -> float | None:

    def walk(child: ast.AST) -> float | None:
        return _walk(child, natural_log)

    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        operand = walk(node.operand)
        if operand is None:
            return None
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp):
        left, right = walk(node.left), walk(node.right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return power(left, right)
        return None
    if isinstance(node, ast.Name) and node.id in CONSTANTS:
        return constant(node.id)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in CALLS
        and len(node.args) == 1
        and not node.keywords
    ):
        if node.func.id in ANGLE_CALLS:
            # An angle of π is a turn's part, never the question's approximation of it:
            # sin(π/6) is 0.5 under "Use π = 22/7" (review of #2896).
            with taking_pi_as(math.pi):
                inner = walk(node.args[0])
        else:
            inner = walk(node.args[0])
        if inner is None or not in_domain(node, inner):
            return None
        if node.func.id == "lgx" and natural_log:
            return math.log(inner)
        return CALLS[node.func.id](inner)
    return None


def _sind(degrees: float) -> float:
    return math.sin(math.radians(degrees))


def _cosd(degrees: float) -> float:
    return math.cos(math.radians(degrees))


def _tand(degrees: float) -> float:
    return math.tan(math.radians(degrees))


def power(base: float, exponent: float) -> float | None:
    """``base ** exponent`` with the exponent capped; an odd root of a negative number is
    negative (the cube root of -8 is -2), any other fractional power of one is not read."""
    if abs(exponent) > MAX_EXPONENT:
        return None
    if base < 0 and not float(exponent).is_integer():
        degree = 1 / exponent if exponent else 0.0
        if not (math.isclose(degree, round(degree)) and round(degree) % 2 == 1):
            return None
        return -float((-base) ** exponent)
    return float(base**exponent)


# A sine of radians past a full turn is degrees with the sign left out ("\\sin(30)"): not read.
_FULL_TURN = 2 * math.pi + 1e-9
# e^x past this is no school number, and is not worked out.
_MAX_EXP = 150.0


def in_domain(node: ast.Call, inner: float) -> bool:
    name = node.func.id if isinstance(node.func, ast.Name) else ""
    if name == "sqrt":
        return inner >= 0
    if name in ("ln", "lg", "lgx", "lbin"):
        return inner > 0
    if name == "exp":
        return abs(inner) <= _MAX_EXP
    if name in ("rsin", "rcos", "rtan"):
        return abs(inner) <= _FULL_TURN or _names_pi(node.args[0])
    return True


def _names_pi(node: ast.AST) -> bool:
    return any(isinstance(sub, ast.Name) and sub.id == "pi" for sub in ast.walk(node))


CONSTANTS = {"pi": math.pi, "euler": math.e}
# The value π stands for while a question's working is checked: the question's own
# approximation of it ("Use π = 22/7", "3.14 x 25"), else π (``question_values.stated_pi``).
_PI: ContextVar[float] = ContextVar("pi", default=math.pi)


def constant(name: str) -> float:
    """A constant's value as the working being checked takes it."""
    return _PI.get() if name == "pi" else CONSTANTS[name]


@contextmanager
def taking_pi_as(value: float | None) -> Iterator[None]:
    """π evaluated as ``value`` inside the block; None leaves the value around it (π itself,
    or the question's set by ``checked_working``)."""
    token = _PI.set(_PI.get() if value is None else value)
    try:
        yield
    finally:
        _PI.reset(token)


def pi_is_stated() -> bool:
    """π stands for the question's own approximation of it here (``taking_pi_as``)."""
    return _PI.get() != math.pi


# The calls whose argument is an angle in radians.
ANGLE_CALLS = frozenset({"rsin", "rcos", "rtan"})


CALLS: dict[str, Callable[[float], float]] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "sind": _sind,
    "cosd": _cosd,
    "tand": _tand,
    "rsin": math.sin,
    "rcos": math.cos,
    "rtan": math.tan,
    "ln": math.log,
    "lg": math.log10,
    "lgx": math.log10,
    "lbin": math.log2,
    "exp": math.exp,
    "asind": lambda x: math.degrees(math.asin(x)),
    "acosd": lambda x: math.degrees(math.acos(x)),
    "atand": lambda x: math.degrees(math.atan(x)),
    "rasin": math.asin,
    "racos": math.acos,
    "ratan": math.atan,
}


def math_statements(reply: str) -> Iterator[str]:
    """Each statement of the reply's inline maths, in reading order: never one in a code fence
    or inline code, and a line of two ("I_1 = 2, I_2 = 3") read as two."""
    for statement, _follows, _start in math_statement_spans(reply):
        yield statement


def math_statement_spans(reply: str) -> Iterator[tuple[str, bool, int]]:
    """``math_statements`` with breaks, each with where it starts in ``reply``."""
    prose = masked(reply)
    end: int | None = None
    for match in INLINE_MATH.finditer(prose):
        follows = end is not None and not prose[end : match.start()].strip()
        end = match.end()
        inside, start = match.group(1), match.start(1)
        cuts = [0, *(cut for split in _STATEMENTS.finditer(inside) for cut in split.span())]
        cuts.append(len(inside))
        for index in range(0, len(cuts), 2):
            yield inside[cuts[index] : cuts[index + 1]], follows or index > 0, start + cuts[index]


# Display maths: "$$ … $$" and "\\[ … \\]", over one line or several.
DISPLAY_MATH = re.compile(r"\$\$(?P<dollars>.+?)\$\$|\\\[(?P<brackets>.+?)\\\]", re.DOTALL)
# Where a display block breaks into lines: a TeX line break or a newline.
_DISPLAY_BREAK = re.compile(r"\\\\|\n")


def maths_lines(text: str) -> list[str]:
    """Every line of maths ``text`` writes, inline (``$…$``) and display (``$$…$$``,
    ``\\[…\\]``, a block of several lines read line by line), in reading order."""
    found: list[tuple[int, str]] = []
    for match in DISPLAY_MATH.finditer(text):
        block = match.group("dollars") if match.group("dollars") is not None else match["brackets"]
        found += [(match.start(), line) for line in _DISPLAY_BREAK.split(block) if line.strip()]
    blanked = DISPLAY_MATH.sub(lambda match: " " * len(match.group(0)), text)
    found += [(match.start(), match.group(1)) for match in INLINE_MATH.finditer(blanked)]
    return [line for _at, line in sorted(found, key=lambda pair: pair[0])]


def masked(reply: str) -> str:
    """``reply`` with each closed code fence and inline code blanked, every offset kept."""
    pieces: list[str] = []
    cursor = 0
    for fence in iter_fences(reply):
        if fence.closed:
            pieces += [reply[cursor : fence.start], _blank(reply[fence.start : fence.end])]
            cursor = fence.end
    pieces.append(reply[cursor:])
    return _INLINE_CODE.sub(lambda m: _blank(m.group(0)), "".join(pieces))


def prose_only(reply: str) -> str:
    """``reply`` with its fences, inline code and inline maths blanked, every offset kept."""
    return INLINE_MATH.sub(lambda m: _blank(m.group(0)), masked(reply))


def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)
