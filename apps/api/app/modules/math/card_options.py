"""The option of a practice card that says a verified antiderivative in a form of its own.

A card's options are compared with the server's solve as values (``chat.quiz_values``): a
number, a few roots, a unit. An antiderivative is no value, so a card asking "Evaluate
∫ x cos x dx" over four of them was never solved by the app, though SymPy had its answer.
Its learner picked x sin x - cos x + C, the reply wrote "Correct … the card's key was wrong,
not you", worked it out below, and ended "Your pick was wrong" (kebede#141, round-2 live
chat, 2026-12-05).

So each option is held to the answer by ``card_form``'s own rule for an antiderivative's
other form (the same up to a constant, written as a finished answer). Only antiderivatives:
for every other card (a factorisation, an expansion, a simplification) the form is the
answer, and an option equal in value but written otherwise ((x + 1)(x + 1) for "Expand
(x + 1)²") answers nothing (``card_form``). An option is named only when it is the one that
holds and every option reads as an antiderivative.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.modules.math.card_form import CONSTANT, read_tex, same_antiderivative
from app.services.solving import VerifiedMathBlock


def _antiderivative(text: str) -> str | None:
    """``text`` without its $…$, when it is written with its constant of integration."""
    plain = text.replace("$", "").strip()
    return plain if CONSTANT.search(plain) else None


def option_holding(block: VerifiedMathBlock, options: Sequence[str]) -> int | None:
    """The module's rule: the one option that is ``block``'s antiderivative, or None."""
    answer = block.canonical_answer
    if not block.antiderivative or not answer or len(options) < 2:
        return None
    if not CONSTANT.search(answer):
        return None
    server = read_tex(CONSTANT.sub("", answer))
    if server is None or "C" in {str(symbol) for symbol in server.free_symbols}:
        return None  # C is one of the question's own letters
    written = [_antiderivative(option) for option in options]
    if any(text is None or read_tex(CONSTANT.sub("", text)) is None for text in written):
        return None  # an option in words, or one with no constant, is no antiderivative
    holding = [
        index for index, text in enumerate(written) if text and same_antiderivative(text, server)
    ]
    return holding[0] if len(holding) == 1 else None
