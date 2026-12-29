"""Subject-neutral normalization for symbolic math and physics requests."""

from __future__ import annotations

import re

from app.services.text.script_runs import fold_operator_subscripts, fold_superscript_runs
from app.services.text.text_normalize import collapse_ws

_MAX_SYMBOLIC_REQUEST = 1000
# A physics problem and its givens fit in a few hundred characters. Four
# thousand leaves room for a worksheet problem pasted whole, and keeps the
# extractor chain, which scans the text dozens of times, inside a turn's budget.
_MAX_PHYSICS_REQUEST = 4_000
# The longest message a subject gate reads at all. Past this it is a document,
# and only its head and tail are worth looking at.
_MAX_SUBJECT_TEXT = 20_000


_MATH_SPAN = re.compile(r"\$([^$]+)\$")
# A factorial closing a span (``2+3!``), and what comes before it.
# The whole number must start after a sign or a command: ``2+13!``, not ``2+1(3!)``; and
# not after a point (``2.5!`` is no factorial). Or one letter by itself, the n of ``∑ n!``.
_CLOSING_FACTORIAL = re.compile(r"^(.*[^\s\d.])(\s*)(\d+|(?<![A-Za-z\\])[A-Za-z])!\s*$", re.DOTALL)


def pin_closing_factorial(tex: str) -> str:
    """``2+3!`` → ``2+(3!)``: the math keyboard's n! key, never an exclamation mark.

    A closing ``!`` reads as punctuation in prose ("what is 2+3!"), and the readers drop
    it once the ``$`` are gone, so ``$2+3!$`` was verified as 5
    and the sum of n! from 1 to 4 as 10. Inside a span it was
    typed with the n! key; bracketed, no reader takes it for punctuation. A span that is
    only ``5!`` stays as it is: the factorial reader has it whole.
    """
    match = _CLOSING_FACTORIAL.match(tex)
    if match is None:
        return tex
    before, space, number = match.groups()
    return f"{before}{space}({number}!)"


def strip_inline_math_delimiters(text: str) -> str:
    """Remove composer delimiters without changing the enclosed expression."""
    if "!$" in text.replace(" ", ""):
        text = _MATH_SPAN.sub(lambda span: f"${pin_closing_factorial(span.group(1))}$", text)
    return (
        text.replace("$$", "")
        .replace("$", "")
        .replace("\\(", "")
        .replace("\\)", "")
        .replace("\\[", "")
        .replace("\\]", "")
    )


# Marks the math keypad types as LaTeX: ``20\\%`` is a percent, ``f^{\\prime}`` a prime.
# Longest first, so a double prime is not read as two singles with a brace left over.
_LATEX_MARKS = (
    ("^{\\prime\\prime}", "''"),
    ("^{\\prime}", "'"),
    ("^\\prime", "'"),
    ("\\prime", "'"),
    ("\\%", "%"),
)


def fold_latex_marks(text: str) -> str:
    """``20\\%`` → ``20%`` and ``f^{\\prime}(x)`` → ``f'(x)``, as a student would type them."""
    if "\\" not in text:
        return text
    for latex, plain in _LATEX_MARKS:
        text = text.replace(latex, plain)
    return text


def fold_superscripts(text: str) -> str:
    """Unicode and braced numeric powers in caret notation: ``x²`` → ``x^2``, ``eˣ`` →
    ``e^x``, ``e⁻ˣ`` → ``e^(-x)``, ``x^{2}`` → ``x^2`` (``services/text/script_runs.py``)."""
    return fold_braced_powers(fold_superscript_runs(text))


def fold_braced_powers(text: str) -> str:
    """The keypad's braced whole-number powers in caret notation: ``x^{2}`` → ``x^2``. Before a
    number the braces stay: ``3^{2}2`` is 9 times 2, not 3 to the 22."""
    if "^{" not in text:
        return text
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "^" and index + 1 < len(text) and text[index + 1] == "{":
            close = text.find("}", index + 2)
            if close != -1:
                inner = text[index + 2 : close]
                # "3^{2}.2" too; never a ³.
                before_number = text[close + 1 : close + 3].removeprefix(".")[:1].isdecimal()
                if inner.isdigit() and not before_number and (not out or out[-1] != "}"):
                    out.append("^" + inner)
                    index = close + 1
                    continue
        out.append(char)
        index += 1
    return "".join(out)


def collapse_repeated_si_unit_powers(text: str) -> str:
    """Collapse repeated keyboard inserts such as ``m/s^2^2.^2``."""
    if "m/s^" not in text:
        return text
    out: list[str] = []
    index = 0
    while index < len(text):
        if index + 4 <= len(text) and text[index : index + 4] == "m/s^":
            end = index + 4
            if end < len(text) and text[end].isdigit():
                digit_end = end + 1
                while digit_end < len(text) and text[digit_end].isdigit():
                    digit_end += 1
                out.append(text[index:digit_end])
                index = digit_end
                while index < len(text):
                    repeat = index + (1 if text[index : index + 1] == "." else 0)
                    if (
                        repeat + 1 < len(text)
                        and text[repeat] == "^"
                        and text[repeat + 1].isdigit()
                    ):
                        repeat += 2
                        while repeat < len(text) and text[repeat].isdigit():
                            repeat += 1
                        index = repeat
                        continue
                    break
                continue
        out.append(text[index])
        index += 1
    return "".join(out)


def normalize_symbolic_request(text: str, *, limit: int = _MAX_SYMBOLIC_REQUEST) -> str | None:
    """Normalize bounded user text without applying subject semantics.

    Math keeps the default 1,000-character cap. Physics passes a higher limit,
    and no limit can exceed ``_MAX_SUBJECT_TEXT``.
    """
    ceiling = min(max(limit, 1), _MAX_SUBJECT_TEXT)
    cleaned = collapse_ws(fold_latex_marks(strip_inline_math_delimiters(text)))
    if len(cleaned) > ceiling:
        return None
    # A lowered limit first, so the raised one after it stands on a number: ``∫₀¹`` → ``∫_0^1``.
    return collapse_repeated_si_unit_powers(fold_superscripts(fold_operator_subscripts(cleaned)))
