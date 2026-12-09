"""The learner's pick quoted as they gave it, in the verdict that opens a graded reply.

The live chat (2026-12-09): "B" to a card whose B was $(2x + 6)(x - 3)$, graded wrong, came
back "Not quite. $2(x + 2)(x - 3)$ is wrong as a factoring of the expression": an answer the
card never offered, beside a note that named the pick in its own words (``card_grading``).
Told what they chose, the reply still misquoted it, and a learner reading it cannot tell what
they did wrong.

So on a turn whose grading note grades one answer, an option, and grades it wrong, the
reply's opening paragraph (where the verdict goes) is read for the answer it calls wrong, or
says they picked: one that is none of the card's options, written in any notation, becomes
the option they gave. An option the reply names, in any notation, a letter, a verdict word
("your answer was **wrong**") and a part of the card's question stay as written, and so does
anything the reply calls right: a wrong pick is never what it calls right. Part of an option
or of the question is the reply's own point, and bold prose its own words.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.modules.chat.answered_window import answered_window
from app.modules.chat.card_grading import named_option, wrong_pick
from app.modules.chat.quiz_cards import last_reply_cards
from app.modules.chat.quiz_tex import tex_roots

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState


def _span(n: int) -> str:
    """An answer as a reply sets it, maths or bold words, in groups ``tex{n}``, ``bold{n}``."""
    return rf"(?:\$(?P<tex{n}>[^$\n]{{1,160}}+)\$|\*\*(?P<bold{n}>[^*\n]{{1,160}}+)\*\*)"


# "not", or "n't" with either apostrophe.
_NOT = "(?:\\s++not|n['\u2019]t)"
# What a verdict says of a wrong answer: "$X$ is wrong", "**X** isn't right".
_CALLED = rf"\s++(?:is|was)\s++(?i:wrong|incorrect)\b|\s++(?:is|was){_NOT}\s++(?i:right|correct)\b"
# What a verdict says the learner gave: "you picked $X$", "your answer, **X**".
_THEIRS = (
    r"\b(?i:you\s++(?:picked|chose|went\s++with)|your\s++(?:answer|pick|choice))"
    r"(?:\s++(?:of|was))?[\s,:]*+"
)
_QUOTED = re.compile(f"(?:{_span(1)}(?:{_CALLED})|{_THEIRS}{_span(2)})")
# A verdict's own words in bold ("**not quite right**"): no answer of theirs.
_VERDICT = re.compile(r"\b(?i:right|wrong|correct|incorrect|quite|close)\b")
# Maths in a bold answer: a digit, a sign, a bracket.
_MATHS = re.compile(r"[\d=+*/^()\u00b2\u00b3\u221a\u2212\u00d7\u00f7]")
# A TeX command's name: none of an answer's own characters.
_COMMAND = re.compile(r"\\[A-Za-z]++")
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
# An option set in bold, never as maths: words, a unit after a number, a sum of money.
_NOT_MATHS = re.compile(r"[A-Za-z]{3,}+|\d\s++[A-Za-z\u00b5\u03a9\u00b0]|[$\u20ac\u00a3%]")
_TEX_SIGNS = (
    ("²", "^{2}"),
    ("³", "^{3}"),
    ("\u2212", "-"),
    ("\u00d7", r"\times "),
    ("\u00b7", r"\cdot "),
)


def quote_the_pick_pass(state: FinalizeState) -> str:
    """The finalize pass: the module docstring. The note names the pick by its card's
    options, so the pick is that card's."""
    if state.server_text or (given := wrong_pick(state.ctx.prompt_messages)) is None:
        return state.text
    cards = last_reply_cards(answered_window(state.ctx))
    options = [option for card in cards for option in card.options]
    picked = next((found for card in cards if (found := named_option(given, card.options))), None)
    if picked is None:
        return state.text
    questions = [card.question for card in cards]
    return quoted_as_given(state.text, picked, options, questions)


def quoted_as_given(text: str, picked: str, options: list[str], questions: list[str]) -> str:
    """``text`` with each answer its opening paragraph calls wrong, or says the learner gave,
    that is none of ``options`` nor part of a card's question, written as ``picked``."""
    opening, gap, rest = text.partition("\n\n")
    keys = [_key(option) for option in options]
    asked = [_key(question) for question in questions]
    # A bold answer is one with maths in it, unless the pick itself is set in words.
    in_words = _NOT_MATHS.search(picked) is not None

    def as_given(found: re.Match[str]) -> str:
        for group in ("tex1", "bold1", "tex2", "bold2"):
            quoted = found.group(group)
            if quoted is None:
                continue
            # A letter names the option by the card's own letters; the note's grade holds it.
            key = _key(quoted)
            # Part of an option or of the question is the reply's own point ("$2x + 6$ is
            # wrong to leave", review of #2964), and bold prose its own words.
            if (
                len(key) <= 1
                or any(key in option for option in keys)
                or any(key in question for question in asked)
                or (group.startswith("bold") and not (in_words or _MATHS.search(quoted)))
                or _VERDICT.search(quoted)
            ):
                return found.group()
            start, end = found.span(group)
            # The delimiters around the answer: "$" or "**".
            width = 1 if group.startswith("tex") else 2
            head = found.string[found.start() : start - width]
            tail = found.string[end + width : found.end()]
            return f"{head}{_written(picked)}{tail}"
        return found.group()

    return _QUOTED.sub(as_given, opening) + gap + rest


def _key(answer: str) -> str:
    """An answer's letters and digits in order, whatever its notation: $2x^{2}$ and 2x²,
    $\\frac{1}{2}$ and 1/2 read alike."""
    plain = _COMMAND.sub("", answer).translate(_SUPERSCRIPTS).casefold()
    return "".join(character for character in plain if character.isalnum())


def _written(option: str) -> str:
    """An option set in the reply: maths, or in bold (``_NOT_MATHS``), its dollar signs
    escaped so no maths opens."""
    if _NOT_MATHS.search(_COMMAND.sub("", option)):
        return "**" + option.strip().replace("$", "\\$") + "**"
    maths = option.strip()
    for sign, tex in _TEX_SIGNS:
        maths = maths.replace(sign, tex)
    return f"${tex_roots(maths)}$"
