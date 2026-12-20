# ruff: noqa: RUF001, RUF002 -- the characters a LaTeX command names (times, theta, ell).
"""A follow-up question is plain text: its maths as a phone keyboard writes it.

A chip is read where nothing typesets: the push that offers it back days later, the composer
it fills, the chat's record of what it showed. The model writes its follow-ups from a reply
typeset in LaTeX and copies the source: "What if $\\theta$ was $45^\\text{\\textdegree}$
instead?" (2026-11-08) and "What if $v_i = 20\\ \\text{m/s}$?" (round 2, 2026-12-06).
``chip_text`` writes each maths span as text: a command that names a character as it (θ, °,
×, ≤), a text group as its words, a fraction or a root by the one LaTeX converter
(``latex_markup.without_markup``), and a script as raised or lowered characters (x², v₀,
eˣ). A span that keeps markup no character writes (a word as a subscript, a power on a
power) leaves the chip out. A sum of money is no maths: "$150 instead of $100" keeps both
dollars, where it read as one span (round 2: "of$100"). Code keeps its backslashes; a
command in the words outside maths and code is source, and leaves the chip out.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from app.services.stem.latex_markup import GREEK_LETTERS, SIGN_GLYPHS, without_markup
from app.services.text.glyphs import SUBSCRIPT_GLYPHS, SUPERSCRIPT_GLYPHS
from app.services.text.inline_maths import maths_pair_end

# Commands that name one character, as a reader writes it; a bare ``\circ`` is a degree here.
_SYMBOLS = {
    **GREEK_LETTERS,
    **SIGN_GLYPHS,
    "textdegree": "°",
    "circ": "°",
    "ell": "ℓ",
    "hbar": "ℏ",
    "int": "∫",
    "sum": "∑",
    "partial": "∂",
    "lim": "lim",
}
# A degree written as a power (``45^\\circ``, ``45^{\\textdegree}``) is the degree sign.
_DEGREE = re.compile(r"\^\s*(?:\{\s*)?(?:\\(?:circ|textdegree|degree)(?![A-Za-z])|°)(?:\s*\})?")
_TEXT_GROUP = re.compile(r"\\(?:text|textrm|mathrm|operatorname|mbox)\s*\{([^{}]*)\}")
_SPACING = re.compile(r"\\(?:quad|qquad|[,;: ])")
_COMMAND = re.compile(r"\\([A-Za-z]+)(?![A-Za-z])")
# A command, and the blanks after its name when a letter or a digit follows them.
_NAMED_COMMAND = re.compile(r"\\([A-Za-z]+)(?![A-Za-z])([ \t]+(?=\w))?")
# An inline maths span, "$x^2$" (the other follow-up rules read it too). Its opener is
# followed and its closer preceded by no space, and money is none, as the phone reads a
# reply: no digit follows its closer ("$150 instead of $100": the second dollar opens a sum),
# and a dollar after a digit opens nothing ("20$/month").
MATH_SPAN = re.compile(r"(?<![\\$\d])\$(?![\s$])([^$\n]*?[^\s$\\])\$(?![\d$])")
# An inline code span, kept whole (its backticks included) when the question is split on it.
_CODE_SPAN = re.compile(r"(`+[^`\n]*`+)")
# A script: its mark, then a group with no group inside, a bracketed run (the converter
# writes ``x^{n+1}`` as ``x^(n+1)``), or one token: in maths TeX raises a lone sign ([H^+]);
# in prose a sign goes with what follows it ("e^-x" is e⁻ˣ, never e⁻x).
_SCRIPT = r"(MARK)(?:\{([^{}]*)\}|\(([^()]*)\)|(ONE))"
_ONE_CHARACTER = r"[+-]?(?:\d+(?:\.\d+)?|[A-Za-z])"
# A script inside a script's group: a power on a power (``e^{x^2}``), which raised characters
# misread (eˣ² is (eˣ)²).
_NESTED = re.compile(r"[\^_]\s*\{[^{}]*[\^_]")
_SCRIPTS = re.compile(_SCRIPT.replace("MARK", r"[\^_]").replace("ONE", _ONE_CHARACTER + "|[+-]"))
# Prose raises only a caret's power on what it stands against: "x_train" is a name, and
# "what does ^ do?" raises nothing.
_POWERS = re.compile(r"(?<=[\w)])" + _SCRIPT.replace("MARK", r"\^").replace("ONE", _ONE_CHARACTER))
_POWER_LEFT = re.compile(r"[\w)]\^")
_ROOT = re.compile(r"sqrt\(([^()]*)\)")
_RAISED = {plain: glyph for glyph, plain in SUPERSCRIPT_GLYPHS.items() if len(glyph) == 1}
_LOWERED = {plain: glyph for glyph, plain in SUBSCRIPT_GLYPHS.items()}
_BLANK_BEFORE_SCRIPT = re.compile(
    # From where the run of blanks opens (from each blank of a long run the search read the
    # rest of it again: quadratic, the regex scan of 2026-12-14).
    "(?<![ \t])[ \t]+(?=[" + re.escape("".join({*_RAISED.values(), *_LOWERED.values()})) + "])"
)
# What only typesetting draws: a command, a group or a script no character writes.
_MARKUP = re.compile(r"[\\^_{}]")


# A backslash the model typed as a character where a command's own backslash goes:
# "30\text{\textbackslash}\text%" for "30\%", "50\text{\textbackslash}\text USD" for
# "50 USD" (a chip, 2026-12-01). It is no character of the question; the command after it is.
_TYPED_BACKSLASH = re.compile(
    r"\\text\{\s*\\textbackslash\s*(?:\{\s*\})?\s*\}|\\textbackslash\s*(?:\{\s*\})?"
)
# A word command with no group after it ("\text%", "\text USD"): TeX takes one token, and
# a percent sign starts a comment. Its words in their group, the sign escaped.
_UNGROUPED = re.compile(r"\\(text|textrm|mathrm)(?![A-Za-z{])[ \t]*(%|[A-Za-z]+)")


def _regrouped(found: re.Match[str]) -> str:
    if found.group(2) == "%":
        return r"\%"
    return rf"\{found.group(1)}{{ {found.group(2)}}}"


def repaired_tex(tex: str) -> str:
    """``tex`` without a backslash typed as a character, each word command with its group."""
    return _UNGROUPED.sub(_regrouped, _TYPED_BACKSLASH.sub("", tex))


def _named(tex: str) -> str:
    """Text groups as their words, spacing as a space, each named character as itself."""
    # Named characters before the groups open, so a text group's own blank stays a space.
    text = _NAMED_COMMAND.sub(_character, _DEGREE.sub("°", tex))
    for _ in range(3):  # a text group in a text group
        text = _TEXT_GROUP.sub(r"\1", text)
    text = _DEGREE.sub("°", text)  # a degree in a group: "45^\\text{\\textdegree}"
    return _SPACING.sub(" ", text).replace("\\%", "%")


def _character(found: re.Match[str]) -> str:
    """The character a command names. A letter's name ends at the blank TeX drops before
    the next letter or digit, so that blank goes too: "\\Delta t" is Δt, "\\pi r" is πr;
    a sign keeps its spaces ("2 \\times 3")."""
    glyph = _SYMBOLS.get(found.group(1))
    if glyph is None:
        return found.group(0)
    letter = len(glyph) == 1 and (glyph.isalpha() or glyph == "∂")  # not "lim x"
    return glyph if letter else glyph + (found.group(2) or "")


def _script(found: re.Match[str]) -> str:
    """One script as raised or lowered characters; as written when some character has no
    such form. A subscript is a count or one letter (v₀, vᵢ): "rate" lowered reads as a word."""
    mark, body = found.group(1), next(g for g in found.groups()[1:] if g is not None).strip()
    table = _RAISED if mark == "^" else _LOWERED
    one_name = mark == "^" or body.isdigit() or len(body) == 1
    if body and one_name and all(char in table for char in body):
        return "".join(table[char] for char in body)
    return found.group(0)


def _scripts(text: str, pattern: re.Pattern[str] = _SCRIPTS) -> str:
    """Every script, innermost first: ``e^{x^2}`` keeps its outer caret, which no character
    writes (a power on a power)."""
    for _ in range(4):
        written = pattern.sub(_script, text)
        if written == text:
            break
        text = written
    return text


def _root(found: re.Match[str]) -> str:
    inner = found.group(1).strip()
    return f"√{inner}" if re.fullmatch(r"[\w.]+", inner) else f"√({inner})"


def plain_maths(tex: str) -> str | None:
    """One maths span as plain text, or None when it needs typesetting to read."""
    if _NESTED.search(tex):
        return None
    text = _scripts(_named(repaired_tex(tex)))
    if "\\" in text:
        text = _scripts(without_markup(text))
    text = re.sub(r"[ \t]{2,}", " ", _ROOT.sub(_root, text)).strip()
    # A function's script stays on its name: "sin² x", "log₂ 8", never "sin ² x".
    text = _BLANK_BEFORE_SCRIPT.sub("", text)
    return None if not text or _MARKUP.search(text) else text


def _map_spans(text: str, write: Callable[[str], str]) -> str:
    """``text`` with each ``$…$`` span's body written by ``write``, the dollars paired left
    to right as the phone pairs them (``maths_pair_end``, held to ``readInlineMathSpan``), so
    the words between two spans are never one. A pair both of whose dollars follow a number
    ("20$/month and 5$/day") is two prices."""
    out: list[str] = []
    done = at = 0
    while (at := text.find("$", at)) >= 0:
        end = maths_pair_end(text, at)
        if end is None or (text[at - 1 : at].isdigit() and text[end - 2 : end - 1].isdigit()):
            at += 1
            continue
        out += [text[done:at], write(text[at + 1 : end - 1])]
        done = at = end
    return "".join([*out, text[done:]])


def chip_text(question: str) -> str | None:
    """``question`` with every maths span written as plain text, and the powers its prose
    writes with a caret (``x^2``) raised; None when some maths has no plain form, or the
    words hold a LaTeX command outside maths ("4\\,\\Omega"). Code keeps every backslash:
    "How do I use `\\frac` in LaTeX?"."""
    unclear = False

    def span(body: str) -> str:
        nonlocal unclear
        plain = plain_maths(body.strip())
        unclear = unclear or plain is None
        return plain or f"${body}$"

    def prose(piece: str) -> str:
        nonlocal unclear
        # A command outside maths is LaTeX source the model left in the words.
        unclear = unclear or _COMMAND.search(_map_spans(piece, lambda _: " ")) is not None
        text = _map_spans(piece, span)
        if "^" not in text:
            return text
        text = _scripts(text, _POWERS)
        unclear = unclear or _POWER_LEFT.search(text) is not None
        return text

    pieces = _CODE_SPAN.split(question)
    # The split keeps each code span at an odd index; only the prose around them holds maths.
    plain = "".join(piece if at % 2 else prose(piece) for at, piece in enumerate(pieces))
    return None if unclear else re.sub(r"[ \t]{2,}", " ", plain)
