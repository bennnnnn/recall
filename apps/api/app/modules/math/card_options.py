"""The option of a practice card that says a verified maths answer in a form of its own.

A card's options are compared with the server's solve as values (``chat.quiz_values``): a
number, a few roots, a unit. An option that is an expression is no value, so a card asking
"Evaluate ∫ x cos x dx" over four antiderivatives was never solved by the app, though SymPy
had its answer. Its learner picked x sin x - cos x + C, the reply wrote "Correct … the card's
key was wrong, not you", worked it out below, and ended "Your pick was wrong" (kebede#141,
round-2 live chat, 2026-12-05).

So each option is read as SymPy reads typed LaTeX (``card_form.read_tex``) and held to the
answer at sample points (``card_form.same_value``): an antiderivative up to its constant,
anything else equal where both are real. An option is named only when it is the one equal to
the answer and every option reads: two equal options (3/4 and 6/8, (x - 2)(x - 3) and its
expansion) are a question of form, which this never settles.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.modules.math.card_form import read_tex, same_value
from app.services.solving import VerifiedMathBlock

# The constant of integration as a card writes it: "+ C", "- C", "+ c".
_CONSTANT = re.compile(r"\s*[+-]\s*[Cc]\s*$")
# What an option is no single expression with: a relation, a list, words or several
# branches ("x = 2 or x = 3", "\text{DNE}").
_NOT_ONE = re.compile(r"=|,|;|\\(?:text|mathrm|pm|mp|approx|begin)\b|≈|\b(?:and|or)\b")
# Options in words, no maths: "DNE", "Two roots".
_WORDS = re.compile(r"[A-Za-z]{3,}")
_MATHS_WORDS = re.compile(r"\\[A-Za-z]+|\b(?:sin|cos|tan|sec|csc|cot|ln|log|exp|sqrt|pi)\b")


def _expression(text: str, *, antiderivative: bool) -> Any | None:
    """``text`` as one SymPy expression, its constant of integration dropped for an
    antiderivative; None when it is not one."""
    plain = text.replace("$", "").strip()
    if antiderivative:
        if not _CONSTANT.search(plain):
            return None  # an antiderivative written without its constant is no full answer
        plain = _CONSTANT.sub("", plain)
    if not plain or _NOT_ONE.search(plain):
        return None
    if _WORDS.search(_MATHS_WORDS.sub(" ", plain)):
        return None
    try:
        return read_tex(plain)
    except Exception:  # an option SymPy cannot read is no answer it can hold
        return None


def option_holding(block: VerifiedMathBlock, options: Sequence[str]) -> int | None:
    """The module's rule: the one option equal to ``block``'s answer, or None."""
    answer = block.canonical_answer
    if not answer or len(options) < 2:
        return None
    antiderivative = block.antiderivative
    server = _expression(answer, antiderivative=antiderivative)
    if server is None or not server.free_symbols:
        return None  # a plain number is compared as a value (``quiz_values``)
    if "C" in {str(symbol) for symbol in server.free_symbols}:
        return None  # C is one of the question's own letters
    read = [_expression(option, antiderivative=antiderivative) for option in options]
    if any(expression is None for expression in read):
        return None
    holding = [
        index
        for index, expression in enumerate(read)
        if same_value(server, expression, up_to_constant=antiderivative)
    ]
    return holding[0] if len(holding) == 1 else None
