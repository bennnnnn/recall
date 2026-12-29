# ruff: noqa: RUF001 - maths signs and accented words are the content
"""The name of a chat that is only maths, written by the server.

A message with no words ("3x=3") gave the title model nothing to say, so it sent the maths
back as the title, or its LaTeX (owner, 2026-12-28). A title that is only maths says what is
sent, never what is asked: here it gets the verb, in the app's language. Read by structure
alone; no word of the user's is looked for.
"""

from __future__ import annotations

import re
import unicodedata

from app.core.validation import normalize_locale_code
from app.modules.turn_reading.readable import MATHS_FUNCTION_WORDS, in_other_script
from app.services.stem.symbolic_text import fold_superscripts
from app.services.text.glyphs import SUBSCRIPT_GLYPHS, SUPERSCRIPT_GLYPHS, TO_SUPERSCRIPT

_CALLS = (
    "sin cos tan cot sec csc sinh cosh tanh coth sech csch arcsin arccos arctan log ln exp".split()
)
_FUNCTIONS = (
    MATHS_FUNCTION_WORDS
    | set(_CALLS)
    | set("lim mean median mode mod max min range sum count stdev variance gcd lcm pi".split())
)
# The keypad's commands with one character of their own.
_GREEK_NAMES = (
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau"
    " upsilon phi chi psi omega"
).split()
_SIGNS = {
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓", "infty": "∞", "leq?": "≤",
    "geq?": "≥", "neq?": "≠", "left": "", "right": "", "circ": "°", "prime": "′", "to": "→",
    "varepsilon": "ε", "partial": "∂", "nabla": "∇", "approx": "≈", "equiv": "≡", "cong": "≅",
    "sim": "~", "in": "∈", "notin": "∉", "subseteq": "⊆", "subset": "⊂", "cup": "∪", "cap": "∩",
    "emptyset": "∅", "forall": "∀", "exists": "∃", "therefore": "∴", "angle": "∠",
    "triangle": "△", "perp": "⊥", "parallel": "∥", "Rightarrow": "⇒", "Leftrightarrow": "⇔",
    "bmod": "mod", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉",
    **{
        written: unicodedata.lookup(f"GREEK {size} LETTER {name.replace('lambda', 'lamda')}")
        for name in _GREEK_NAMES
        for written, size in ((name, "SMALL"), (name.capitalize(), "CAPITAL"))
    },
}  # fmt: skip
# Maths the keypad draws. "C:\\Users" and "\\d+" are no maths for their backslash.
_DRAWN = re.compile(
    r"\\(?:[dt]?frac|sqrt|i{1,3}nt|oint|sum|prod|lim|binom|operatorname|mathrm|begin\{cases|vec|mathbb"
    rf"|{'|'.join([*_CALLS, *_SIGNS])})(?![A-Za-z])"
)
_COMMAND = re.compile(r"\\[A-Za-z]+")
# A raised digit is a letter to ``\w``: "x²y" is two letters.
_LETTERS = re.compile(r"[^\W\d_²³¹⁰⁴-⁹⁻ⁿ]+")
_FUNCTION = re.compile(rf"\\({'|'.join(_CALLS)})(?![A-Za-z])")
_SPACED_CALL = re.compile(rf"\b({'|'.join(_CALLS)})[ ]+")
# The base in "log₂8", which is no part of the name.
_BASE = re.compile(r"(?<=log)[₀-₉]+")
# "sin 30" and "log₂8", as a calculator's keys write them.
_CALLED_ON_A_NUMBER = re.compile(rf"\b(?:{'|'.join(_CALLS)})[₀-₉]*[ ]*\d")
_DOLLARS = re.compile(r"\$([^$\n]+)\$")
_ROOT = re.compile(r"\\sqrt\{([^{}]*)\}")
_FRACTION = re.compile(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}")
# "d/dx x", not "d/dxx".
# Nor is "2 1/2" "21/2".
_AGAINST = re.compile(r"(\\[dt]?frac\{[^{}]*\}\{[^{}]*\})(?=[\w(√])|(?<=[\w)])(?=\\[dt]?frac\{)")
# Two fractions side by side are their product, not "1/23/4".
_BESIDE = re.compile(r"(\\[dt]?frac\{[^{}]*\}\{[^{}]*\})(?=\\[dt]?frac)")
_UPRIGHT = re.compile(r"\\mathrm\{([^{}\\]*)\}")
# "Wi-Fi" and "to-do" are words, "x-y" a difference.
_HYPHENATED = re.compile(r"(?<![^\W_])[^\W\d_]{2,}-[^\W\d_]{2,}(?![^\W_])")
_GREEK = re.compile(rf"\\(?:{'|'.join(_GREEK_NAMES)})(?![A-Za-z])", re.IGNORECASE)
# What is left of a layout once its sign is a character: "30^{°}", "x^{2}", "log_{2}(8)".
_DEGREE = re.compile(r"\^(?:\{°\}|°)")
_SCRIPT = re.compile(r"([\^_])\{([^{}]+)\}")
# A whole-number power, as the title model writes it ("3x^2", "10^{-3}"); "x^2.5" and
# "x^25.5" stay as they are (the digits never back off to make a whole number).
# Not in a tower: "2^3^2" raised is 2³², another number.
_CARET_POWER = re.compile(
    r"(?<!\^\d)(?<!\^\d\d)\^(?:\{(-?[0-9]+)\}|(-?[0-9]+))(?!\d|[.,]\d|\s?\^|!)"
)
_RAISED = {plain: glyph for glyph, plain in SUPERSCRIPT_GLYPHS.items()}
_LOWERED = {plain: glyph for glyph, plain in SUBSCRIPT_GLYPHS.items()}
_DIFFERENTIAL = re.compile(r"d[a-z]")
_RELATION = re.compile(r"[=<>≤≥≠]|\\(?:leq?|geq?|neq?)(?![A-Za-z])")
# An operator with something on both sides: "C++", "A+" and "F-16" are no sum. A lone "9/11"
# or "24/7" is as likely a name,
_OPERATOR = re.compile(
    r"[\w)}²³!%][ ]*[+*×÷·^/−±∓][ ]*[\w({√\\]|[\da-z)][ ]*-[ ]*[\w({√\\]|\d!|^[a-z]!$|[√∫∑∏]|^[\da-z)(]*[a-z)][²³¹⁰⁴-⁹ⁿ]+$"
)
# as a date is ("2026-12-28"),
# and so are a phone number, school years, hours and a speed.
_NAME = re.compile(
    r"\d+/\d+|\d+([-/])\d+\1\d+|\d{3,}-\d{4}|\d+:\d\d(?:-\d+:\d\d)?"
    r"|[\d.,]+ [A-Za-z]+/[A-Za-z]+[²2]?"
)
# One value with its unit ("v = 10 m/s"): a fact, with nothing asked of it.
_QUANTITY = re.compile(r"[^\W\d_]\w?\s*=\s*[-−]?[\d.,]+(?:\s+[^\W\d_]|[^\W\d_]+/)[\w/^²³]*")
# The bounds of a sum or a limit, whose "=" is no equation.
_BOUNDS = re.compile(r"[_^]\{[^{}]*\}")
# The scripts that hold no unknown: a sum's bounds, and a letter's number ("a_{n}").
_NO_UNKNOWN = re.compile(
    r"(?:\\(?:sum|prod|int|lim)(?![A-Za-z])|[∑∏∫])(?:\s*[_^]\{[^{}]*\})+|_\{[^{}]*\}"
)
# The letter a sum counts with.
_INDEX = re.compile(r"_\{\s*([A-Za-z])\s*=")
# Not the sign of "1e-3".
_BINARY = re.compile(r"(?<!\d[eE])(?<=[\w)²³!])\s*([+×÷*−±∓-])\s*(?=[\w(√])")
# "7x8" is a product, as most people type it.
_TIMES_X = re.compile(r"(?<=\d)[ ]*[xX][ ]*(?=\d)")
# But the "3x2" of "3x2+5x-2=0" and of "2x2-8=0" is 3x² as typed in a hurry.
_LETTER_X = re.compile(r"(?<![A-Za-z])[xX](?![A-Za-z])")
_SET_TO_ZERO = re.compile(r"[+−-][^=]*=\s*0\s*[?$]*$")
_CALL = re.compile(r"([A-Za-z]+)[ ]*\(")
# "2 * 3 * 4" reads as an emphasised 3 when a title is saved. A star is maths between two
# values ("(x+1)*-x"), not in "SELECT * in SQL"; an emphasis mark has an edge on one side.
_VALUE_ENDS = r"(?<=[\d)!]|\b[a-z])"
_VALUE_STARTS = r"(?=[-−(]{0,4}(?:\.?\d|[a-z]\b|√))"
_DOUBLE_STAR = re.compile(rf"{_VALUE_ENDS}\s?\*\*\s?{_VALUE_STARTS}")  # "2**3" is 2^3
_ASTERISK = re.compile(rf"{_VALUE_ENDS}(?: +\* +|\*){_VALUE_STARTS}")
# "AI/ML" and "CI/CD" are subjects, not quotients.
_ACRONYMS = re.compile(r"[A-Z]{2,}(?:/[A-Z]{2,})+")
# A formula of elements ("CO2 + H2O", "NaOH → …") is chemistry's, named by the model.
_CHEMISTRY = re.compile(r"[→⟶⇌]|->|(?<![A-Za-z\d])\d*[A-Z][a-z]?\d")
# Two relations with a comma between them, or a space where a line ended ("x+y=10 x-y=2").
_SYSTEM = re.compile(
    r"\\begin\{cases\}|[=<>≤≥][^,;=<>≤≥]*(?:[,;]|[\w)²³] +(?=[\w(]))[^,;=<>≤≥]*[=<>≤≥]"
)
# Homework's last line, the value to find: "2x+3=7, x=?", or on a line of its own.
_ASKED = re.compile(
    r"(?:[,;](?P<value>[^,;=<>≤≥]+)|(?<=[\w)²³])[. ] *(?P<letter>[A-Za-z]) *)=[ ]*\??$"
)
# Values, then what to work out with them: "x=2, x^2+1=?", or a line each.
_WITH_VALUES = re.compile(
    r"(?:[A-Za-z]\s*=\s*[-−]?\d[\d./]*(?:\s*[,;]\s*|\s+))+(?P<value>[\w(√][^,;=<>≤≥]*)=[ ]*\??"
)
_DERIVATIVE = re.compile(
    r"\\frac\{(?:d|\\partial)[^{}+-]*(?:\^\{\d\}[^{}]*)?\}\{(?:d|\\partial)\s*[A-Za-z{]"
    r"|(?<![A-Za-z])d(?:\^?\d)?/d[a-z]"
)
_INTEGRAL = re.compile(r"\\i*o?int(?![A-Za-z])|∫")
_LIMIT = re.compile(r"\\?\blim(?![A-Za-z])")
_LATEX = re.compile(r"[\\{}$]")
# What a drawer row holds beside its verb.
_SHOWN_CHARS = 40

_NAMES: dict[str, dict[str, str]] = {
    "en": {
        "solve": "Solving {}", "check": "Checking {}", "simplify": "Simplifying {}",
        "work_out": "Calculating {}", "relate": "Equation {}", "equation": "Solving an equation",
        "system": "System of equations", "derivative": "Finding a derivative",
        "integral": "Finding an integral", "limit": "Finding a limit",
        "calculation": "Maths calculation",
    },
    "es": {
        "solve": "Resolver {}", "check": "Comprobar {}", "simplify": "Simplificar {}",
        "work_out": "Calcular {}", "relate": "Ecuación {}", "equation": "Resolver una ecuación",
        "system": "Sistema de ecuaciones", "derivative": "Calcular una derivada",
        "integral": "Calcular una integral", "limit": "Calcular un límite",
        "calculation": "Cálculo matemático",
    },
    "fr": {
        "solve": "Résoudre {}", "check": "Vérifier {}", "simplify": "Simplifier {}",
        "work_out": "Calculer {}", "relate": "Équation {}", "equation": "Résoudre une équation",
        "system": "Système d'équations", "derivative": "Calculer une dérivée",
        "integral": "Calculer une intégrale", "limit": "Calculer une limite",
        "calculation": "Calcul mathématique",
    },
    "pt": {
        "solve": "Resolver {}", "check": "Verificar {}", "simplify": "Simplificar {}",
        "work_out": "Calcular {}", "relate": "Equação {}", "equation": "Resolver uma equação",
        "system": "Sistema de equações", "derivative": "Calcular uma derivada",
        "integral": "Calcular uma integral", "limit": "Calcular um limite",
        "calculation": "Cálculo matemático",
    },
    "ru": {
        "solve": "Решение {}", "check": "Проверка {}", "simplify": "Упрощение {}",
        "work_out": "Вычисление {}", "relate": "Уравнение {}", "equation": "Решение уравнения",
        "system": "Система уравнений", "derivative": "Нахождение производной",
        "integral": "Вычисление интеграла", "limit": "Вычисление предела",
        "calculation": "Математический расчёт",
    },
    "tr": {
        "solve": "{} çözümü", "check": "{} kontrolü", "simplify": "{} sadeleştirme",
        "work_out": "{} hesabı", "relate": "{} denklemi", "equation": "Denklem çözme",
        "system": "Denklem sistemi", "derivative": "Türev bulma",
        "integral": "İntegral hesaplama", "limit": "Limit hesaplama",
        "calculation": "Matematik hesabı",
    },
    "am": {
        "solve": "{} መፍታት", "check": "{} ማረጋገጥ", "simplify": "{} ማቃለል",
        "work_out": "{} ማስላት", "relate": "እኩልታ {}", "equation": "እኩልታ መፍታት",
        "system": "የእኩልታዎች ሥርዓት", "derivative": "ዴሪቬቲቭ ማግኘት",
        "integral": "ኢንቴግራል ማስላት", "limit": "ሊሚት ማስላት",
        "calculation": "የሂሳብ ስሌት",
    },
    "hi": {
        "solve": "{} हल करना", "check": "{} की जाँच", "simplify": "{} सरल करना",
        "work_out": "{} की गणना", "relate": "समीकरण {}", "equation": "समीकरण हल करना",
        "system": "समीकरण निकाय", "derivative": "अवकलज निकालना",
        "integral": "समाकल निकालना", "limit": "सीमा निकालना",
        "calculation": "गणित की गणना",
    },
}  # fmt: skip


def _is_word(token: str) -> bool:
    """A word of prose, not a letter, a product of letters ("ma" in "F=ma") or a function."""
    if _HYPHENATED.search(token):
        return True
    if in_other_script(token):  # a Hindi vowel sign ends a run of letters: "का" is one
        return True
    runs = _LETTERS.findall(_BASE.sub(" ", token))
    prose = [run for run in runs if run.casefold() not in _FUNCTIONS]
    if any(len(run) > 2 for run in prose):
        return True
    alone = token.strip(".,;:?!()[]")
    return alone.isalpha() and len(alone) > 1 and alone in prose and not _DIFFERENTIAL.match(alone)


def _times(text: str, sign: str) -> str:
    """``text`` with "7x8" as a product, unless x is its unknown."""
    if _LETTER_X.search(_TIMES_X.sub(" ", text)) or _SET_TO_ZERO.search(text):
        return text
    return _TIMES_X.sub(sign, text)


def only_maths(text: str) -> bool:
    """``text`` is a sum, an equation or a formula, with no word beside it."""
    # "F = ma" and "xy + xy" as "F=ma" and "xy+xy": beside a sign, two letters are a product.
    text = re.sub(r"\s*([=<>≤≥≠+*×÷·^/])\s*", r"\1", _times(text.strip(), "×"))
    if not text or any(name.fullmatch(text) for name in (_NAME, _QUANTITY, _ACRONYMS)):
        return False
    if _CHEMISTRY.search(text) and not _LIMIT.search(text):  # a limit's arrow makes nothing
        return False
    plain = re.sub(r"\\(?:begin|end|operatorname|text|mathrm)\{([^{}]*)\}", _named, text)
    if any(_is_word(token) for token in _COMMAND.sub(" ", plain).split()):
        return False
    called = any(name.casefold() in _FUNCTIONS for name in _CALL.findall(plain))
    called = called or _CALLED_ON_A_NUMBER.search(plain) is not None
    return bool(called or _DRAWN.search(text) or _RELATION.search(text) or _OPERATOR.search(text))


def states(maths: str) -> bool:
    """``maths`` is an equation or an inequality, whose verb is no guess."""
    return _RELATION.search(maths) is not None


def is_drawn(text: str) -> bool:
    """``text`` holds keypad LaTeX, which no title shows."""
    return _DRAWN.search(text) is not None


def undrawn(words: str) -> str:
    """The keypad's LaTeX in ``words`` as characters: "why is √2 irrational". What has none
    (a sum's bounds, a system) stays, for ``is_drawn`` to find."""
    words = _DOLLARS.sub(
        lambda m: keyed(m[1]) if only_maths(m[1]) or len(m[1]) == 1 else m[0], words
    )
    for command, sign in _SIGNS.items():
        # A sign between two values takes the space after it; "\\pi is" keeps its own.
        # The key's own space goes before what closes or acts on it: "\\cos(\\pi )".
        gap = "[ ]?" if sign in "×·÷±" else "(?:[ ](?=[]),/^!%}]))?"
        words = re.sub(rf"\\{command}(?![A-Za-z]){gap}", sign, words)
    words = _UPRIGHT.sub(r"\1", _FUNCTION.sub(r"\1", words))
    before = ""
    while words != before:  # the innermost box first
        before = words
        words = _BESIDE.sub(r"\1·", _ROOT.sub(_root, words))
        words = _AGAINST.sub(lambda m: f"{m[1] or ''} ", words)
        words = _FRACTION.sub(_fraction, words)
    words = starless(_DEGREE.sub("°", words))
    return _SCRIPT.sub(_script, words)


def starless(text: str) -> str:
    """Stars that are maths as its signs, before a title's clean-up takes them for emphasis."""
    return _ASTERISK.sub(" × ", _DOUBLE_STAR.sub("^", text))


def superscript_powers(title: str) -> str:
    """Powers as a book prints them, in the drawer: "3x^2 - 2x = 8" → "3x² - 2x = 8"."""
    return _CARET_POWER.sub(
        lambda power: (power.group(1) or power.group(2)).translate(TO_SUPERSCRIPT), title
    )


def keyed(maths: str) -> str:
    """The keypad's "n!=120" is n! = 120: the phone sends an unequal sign as LaTeX."""
    return maths.replace("!=", "! =")


# What takes the whole value before it.
_POSTFIX = ("^", "!", "%")


def _fraction(fraction: re.Match[str]) -> str:
    """ "x/2", in brackets where a power, "!" or "%" is the whole fraction's, "(x/2)²", or it divides:
    "2/(1/2)"."""
    written = f"{_boxed(fraction[1])}/{_boxed(fraction[2])}"
    whole = fraction.string[fraction.end() :].startswith(_POSTFIX)
    divides = fraction.string[: fraction.start()].rstrip().endswith(("/", "÷"))
    return f"({written})" if whole or divides else written


def _script(script: re.Match[str]) -> str:
    """Its raised or lowered characters ("x²", "aₙ"), else the sign and what it holds."""
    glyphs = _RAISED if script[1] == "^" else _LOWERED
    held = script[2]
    if all(character in glyphs for character in held):
        return "".join(glyphs[character] for character in held)
    return f"{script[1]}{_boxed(held)}"


def _root(root: re.Match[str]) -> str:
    """ "√2", its brackets kept where a factor follows: "√xy" could be the root of both."""
    inner = _boxed(root[1])
    after = root.string[root.end() :]
    followed = after[:1].isalnum() or after.startswith(_POSTFIX)
    return f"√({inner})" if followed and inner[0] != "(" else f"√{inner}"


def _boxed(inner: str) -> str:
    inner = inner.strip()
    # "√16x" would be √16 times x, and "1/2x" half of x; "dx" is one sign.
    return inner if re.fullmatch(r"[\d.]+|d?[^\W\d_][²³]?", inner) else f"({inner})"


def maths_in(words: str) -> str:
    """``words`` without their prose."""
    kept = (part for part in words.split() if not _is_word(_COMMAND.sub(" ", part)))
    return " ".join(kept)


def _typed(text: str) -> str:
    """The characters alone, one way of writing powers and of the minus: "x² - 4" is "x^2-4"."""
    signs = _times(fold_superscripts(text), "×").replace("−", "-")
    return re.sub(r"\s+", "", signs).casefold()


def holds(words: str, maths: str) -> bool:
    """``words`` hold this same maths: "graph y=2x+1" holds "y = 2x + 1"."""
    return _typed(maths) in _typed(words)


def without_answer(words: str, maths: str) -> str:
    """The model's "2 + 2 = 4" for "what is 2+2?" as "2 + 2": the words ask it, and state none."""
    asked = _RELATION.split(maths)[0].strip()
    if asked.isalpha():  # "y" of "y = 2x + 1", which "can you" holds too
        return maths
    stated = _RELATION.search(_BOUNDS.sub("", words))
    return maths if stated or not (holds(words, asked) or is_drawn(words)) else asked


def _named(command: re.Match[str]) -> str:
    """A layout's name is dropped, a function's kept; "\\text{cats}" is a word."""
    return " " if command.group(1) in {"cases", "aligned", "matrix"} else f" {command.group(1)} "


def _unknowns(text: str) -> set[str]:
    drawn = {sign.group(0) for sign in _GREEK.finditer(text)} - {r"\pi"}
    runs = _LETTERS.findall(_BASE.sub(" ", _COMMAND.sub(" ", text)))
    letters = {c for run in runs if run.casefold() not in _FUNCTIONS for c in run}
    return (letters - {"e", "π"}) | drawn


def _kind(maths: str) -> tuple[str, str]:
    """The verb the maths goes in, and the name for maths too long or drawn to write out."""
    # "0 < sin x < 1" is one line: the space is the function's.
    if _SYSTEM.search(_SPACED_CALL.sub(r"\1", maths)):
        return "system", "system"
    for sign, kind in ((_LIMIT, "limit"), (_INTEGRAL, "integral"), (_DERIVATIVE, "derivative")):
        if sign.search(maths):
            return kind, kind
    counted = set(_INDEX.findall(maths))
    maths = _NO_UNKNOWN.sub("", maths)
    unknowns = len(_unknowns(maths) - counted)
    if _RELATION.search(maths.rstrip("= $?")):
        if not unknowns:
            return "check", "calculation"
        return ("solve" if unknowns == 1 else "relate"), "equation"
    return ("simplify" if unknowns else "work_out"), "calculation"


def _written(maths: str) -> str | None:
    """The maths as a title shows it, or None for LaTeX and for more than a row holds."""
    if maths.lstrip().startswith("$"):
        maths = keyed(maths)
    text = _BINARY.sub(r" \1 ", maths.replace("!=", "≠").strip().strip("$").rstrip("= ?"))
    text = text.replace(" * ", " × ")  # "2 * 3 * 4" reads as an emphasised 3 when it is saved
    if _LATEX.search(text) or len(text) > _SHOWN_CHARS:
        return None
    return re.sub(r"\s*([=≤≥≠]|[<>]=?)\s*", r" \1 ", text).strip()


def maths_title(message: str, model_title: str | None, locale: str | None) -> str:
    """The name for ``message``, all maths. ``model_title``, when it is the same maths, holds
    keypad LaTeX as characters."""
    names = _NAMES[normalize_locale_code(locale)]
    message = starless(_times(message, " × "))
    written = message.strip().strip("$")
    with_values = _WITH_VALUES.fullmatch(undrawn(written))
    if with_values and not re.fullmatch("[a-z]", with_values["value"].strip()):
        shown = _written(with_values["value"])  # "a=3, b=4, a+b=?"
        return names["work_out"].format(shown) if shown else names["calculation"]
    asked = _ASKED.search(written)
    if asked and _RELATION.search(written[: asked.start()]):
        message = written[: asked.start()]
        value = (asked["value"] or asked["letter"]).strip()
        if _SYSTEM.search(message) and not re.fullmatch("[a-z]", value):
            shown = _written(undrawn(value))  # "x+y=10, x-y=2, xy=?"
            return names["work_out"].format(shown) if shown else names["calculation"]
    verb, bare = _kind(message)
    shown = _written(undrawn(message))
    if shown is None and model_title and only_maths(model_title):
        shown = _written(without_answer(message, model_title))
    return names[verb].format(shown) if shown and "{}" in names[verb] else names[bare]
