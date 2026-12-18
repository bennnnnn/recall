"""The cards of the STEM live round of 2026-12-17, each from its real turn: a pH card left a
pH, an Answer always carded in any language, "just the answer" honoured in every subject, a
precision asked of a chemistry card, a gas law's own card graded, and the working's symbols,
roundings and fractions written as a textbook does."""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.modules.chat.finalize.finalize_subjects import card_left_answers
from app.modules.chat.prompt_constants.worked import ANSWER_ONLY_NOTE, WORKED_BLOCK_CONTRACT
from app.modules.chat.rounded_end import rounded_ends
from app.modules.chat.worked.card_numbers import card_numbers, format_card_numbers
from app.modules.chat.worked.worked_language import WORKED_WORDS
from app.modules.chat.worked.worked_solution import _fields
from app.modules.chat.worked.worked_turn import with_layout_contract, worked_layout
from app.modules.chat.worked.working_check import is_worked_solution
from app.modules.chemistry.tex import chemistry_tex, law_symbols
from app.modules.physics.data_precision import own_card_precision
from app.services.stem.answer_fence import land_answer_card
from app.services.stem.rounding_rule import Precision, asked_precision
from app.services.stem.workout import ANSWER_WORDS
from app.tests.behavior.finalize_probe import finalize_reply
from app.tests.behavior.harness import battery_settings

pytestmark = pytest.mark.usefixtures("thread_sympy_executor")


def _cards(text: str) -> list[str]:
    return re.findall(r"```answer\n(.*?)```", text, re.DOTALL)


def _read_as(subject: str) -> asyncio.Future[object]:
    read: asyncio.Future[object] = asyncio.new_event_loop().create_future()
    read.set_result(SimpleNamespace(subject=subject, follow=None))
    return read


# C2, chem #27: a pH worked to 11.778 under a card of the bare number.
_PH_WORKING = (
    "**Substitution**  \n"
    "$[H^+] = \\frac{1.0 \\times 10^{-14}}{6.0 \\times 10^{-3}}$  \n"
    "$[H^+] = 1.6667 \\times 10^{-12}\\,\\mathrm{mol/L}$  \n"
    "$pH = -\\log_{10}(1.6667 \\times 10^{-12})$  \n"
    "$pH = 11.778$\n\n**Answer**\n\n"
)


def test_a_bare_card_under_a_ph_working_keeps_the_ph_s_decimals() -> None:
    """A pH is on a log scale: its data's two figures are two decimals, 11.78, never the two
    significant figures of 12 (STEM live QA, 2026-12-17, chem #27)."""
    question = "what is the pH of a solution with [OH-] = 6.0 x 10^-3 M"
    reply = _PH_WORKING + "```answer\nverified: false\n11.78\n```"
    ctx = SimpleNamespace(
        user_message_content=question,
        verified_subject=None,
        photo_uncertain=None,
        live_read=_read_as("chemistry"),
    )
    shown = format_card_numbers(cast(Any, SimpleNamespace(text=reply, ctx=ctx)))
    assert _cards(shown) == ["verified: false\n11.78\n"]


# C6: a checked answer, or one in another language, left as a plain line.
_WAVE = (
    "A wave has a frequency of 250 Hz and wavelength of 1.4 m. what is its speed? and the period"
)
_WAVE_REPLY = (
    "**Given**  \n$f = 250\\,\\mathrm{Hz}$  \n$\\lambda = 1.4\\,\\mathrm{m}$\n\n"
    "**Required**  \n(a) $v$ (wave speed)  \n(b) $T$ (period)\n\n**Solution**\n\n"
    "**(a) Wave speed**\n\n**Wave equation formula**  \n$v = f\\lambda$\n\n"
    "**Substitution**  \n$v = 250\\,\\mathrm{Hz} \\times 1.4\\,\\mathrm{m}$  \n"
    "$v = 350\\,\\mathrm{m/s}$\n\n**Answer (a)**\n\n$350\\,\\mathrm{m/s}$\n\n---\n\n"
    "**(b) Period**\n\n**Period formula**  \n$T = \\frac{1}{f}$\n\n"
    "**Substitution**  \n$T = \\frac{1}{250\\,\\mathrm{Hz}}$  \n$T = 0.004\\,\\mathrm{s}$\n\n"
    "**Answer (b)**\n\n$0.004\\,\\mathrm{s}$\n"
)


async def test_each_part_of_a_checked_reply_gets_its_card() -> None:
    """Phys #11: the checked speed lands under its own part, the period the server did not
    solve gets the reply's own card, and no closing Answer repeats the speed."""
    _route, saved = await finalize_reply(_WAVE, _WAVE_REPLY)
    assert _cards(saved) == [
        "verified: true\n350\\,\\mathrm{m/s}\n",
        "verified: false\n0.004\\,\\mathrm{s}\n",
    ]
    assert "\n**Answer**\n" not in saved


def test_a_checked_turn_s_answer_left_plain_is_carded_unchecked() -> None:
    """Maths #5: the solve was checked, the reply's Answer kept "$x = 5$" as a line."""
    text = "**Steps**  \n$x^2 = 25$  \n$x = 5$\n\n**Answer**\n\n$x = 5$\n"
    state = SimpleNamespace(
        text=text,
        server_text=False,
        was_cancelled=False,
        ctx=SimpleNamespace(verified_subject=object()),
    )
    assert _cards(card_left_answers(cast(Any, state))) == ["verified: false\nx = 5\n"]
    # A value in words around its maths is no card's: the vertex and the intercepts.
    words = "**Answer**\n\nVertex: $(2, -9)$  \nx-intercepts: $x = -1$ and $x = 5$\n"
    assert card_left_answers(cast(Any, replace_text(state, words))) == words


def replace_text(state: SimpleNamespace, text: str) -> SimpleNamespace:
    return SimpleNamespace(**{**vars(state), "text": text})


@pytest.mark.parametrize(
    ("heading", "value"),
    [
        ("**Réponse**", "$M = 249.7\\,\\mathrm{g/mol}$"),  # chem #16
        ("**መልስ**", "$m = 88.02\\,\\mathrm{g}$"),  # chem #17
    ],
)
def test_an_answer_in_any_app_language_gets_its_card(heading: str, value: str) -> None:
    reply = f"**Substitution**  \n$m = 2 \\times 44.01$\n\n{heading}\n\n{value}\n"
    assert is_worked_solution(reply)
    landed = land_answer_card(reply, None, school=True)
    assert f"{heading}\n\n```answer\nverified: false\n{value.strip('$')}\n```" in landed


def test_the_answer_words_are_the_worked_layout_s() -> None:
    assert set(ANSWER_WORDS) == {words["answer"] for words in WORKED_WORDS.values()}


# C7: "just the answer" in physics and chemistry; a precision asked of a chemistry card.
@pytest.mark.parametrize(
    ("question", "subject"),
    [
        (
            "a 0.5 kg stone on a 1.2 m string is whirled in a horizontal circle at 3 "
            "revolutions per second. tension? just the answer",
            "physics",
        ),
        ("just the answer: how many molecules in 0.25 mol of glucose?", "chemistry"),
    ],
)
def test_just_the_answer_gets_no_worked_block(question: str, subject: str) -> None:
    layout = worked_layout(
        question,
        subject,
        battery_settings(),
        answered=False,
        lightweight=False,
        several_requests=False,
    )
    assert layout is None
    messages = with_layout_contract(
        [{"role": "user", "content": question}], None, question, subject
    )
    assert [message["content"] for message in messages[:-1]] == [ANSWER_ONLY_NOTE]
    asked = question.replace("just the answer", "").strip(" :?")
    contract = with_layout_contract(
        [{"role": "user", "content": asked}],
        worked_layout(
            asked,
            subject,
            battery_settings(),
            answered=False,
            lightweight=False,
            several_requests=False,
        ),
        asked,
        subject,
    )
    assert contract[0]["content"] == WORKED_BLOCK_CONTRACT


def test_a_chemistry_card_takes_the_precision_asked() -> None:
    """Chem #34: "to 3 s.f." of a checked 58.50% is 58.5%."""
    card = "```answer\nverified: true\nnotation: chemistry\nO in Ca(NO₃)₂ = 58.50%\n```"
    asked = asked_precision("percent by mass of oxygen in Ca(NO3)2? to 3 s.f.")
    assert _cards(card_numbers(card, asked)) == [
        "verified: true\nnotation: chemistry\nO in Ca(NO₃)₂ = 58.5%\n"
    ]
    # Nothing asked: the solver's own notation stands.
    assert card_numbers(card, Precision()) == card
    # Never a digit the card does not hold, and never a half rounded twice.
    assert card_numbers(card.replace("58.50", "58.5"), Precision(figures=4)).count("58.5%") == 1
    assert "58.45%" in card_numbers(card.replace("58.50", "58.45"), asked)


def test_a_gas_law_s_own_card_takes_the_data_s_figures() -> None:
    """Chem #3: no law was read, the model's combined gas law card of 1.67 L is 1.7 L."""
    question = "a gas occupies 2.5 L at 27 C and 1 atm. what volume at 127 C and 2 atm?"
    assert own_card_precision(question) == Precision(figures=2)
    assert own_card_precision("a car moves 2.5 m in 3 s. speed?") is None
    # A gas word and a pressure, but no gas law's unknown asked (review of #3116).
    chamber = "A 0.50 kg ball falls through 12.5 m of gas-filled chamber at 2.0 atm. speed?"
    assert own_card_precision(chamber) is None


# C9: a symbol's own "=", a rounded value's ellipsis, a product over a product.
def test_an_equals_inside_a_symbol_is_the_symbol_s() -> None:
    """Chem #22: the O=O bond's energy read as "E_{O} = 498"."""
    assert _fields("given", "E_{O=O} = 498 | kJ/mol | O=O bond") == {
        "symbol": "E_{O=O}",
        "value": "498",
        "unit": "kJ/mol",
        "meaning": "O=O bond",
    }


def test_a_rounded_value_keeps_no_ellipsis() -> None:
    """Maths #12: "75.3982..." rounded to the card is 75.4, never "75.4..."."""
    text = (
        "**Substitution**  \n$A = 75.3982...\\,\\mathrm{cm^2}$\n\n**Answer**\n\n"
        "```answer\nverified: false\nA = 75.4\\,\\mathrm{cm}^{2}\n```\n"
    )
    assert "$A = 75.3982...\\,\\mathrm{cm^2} \\approx 75.4\\,\\mathrm{cm^2}$" in rounded_ends(text)


@pytest.mark.parametrize(
    ("formula", "tex"),
    [
        ("m = MIt / nF", "m = M I t / (n F)"),  # chem #11, Faraday's law
        ("n = PV / RT", "n = P V / (R T)"),
        ("n = m / M", "n = m / M"),
        ("t₁/₂ = [A]₀ / (2k)", "t_{1/2} = [\\mathrm{A}]_{0} / (2k)"),
    ],
)
def test_a_product_over_a_product_is_bracketed(formula: str, tex: str) -> None:
    assert chemistry_tex(formula, law_symbols(formula)) == tex


# Review of #3116, round 1.
def _chemistry_cards(question: str, reply: str) -> list[str]:
    ctx = SimpleNamespace(
        user_message_content=question,
        verified_subject=None,
        photo_uncertain=None,
        live_read=_read_as("chemistry"),
    )
    return _cards(format_card_numbers(cast(Any, SimpleNamespace(text=reply, ctx=ctx))))


def test_a_concentration_is_no_typed_ph() -> None:
    """ "pH of 0.0025 M HCl": the concentration's two figures make two decimals, 2.60."""
    reply = "$pH = -\\log(0.0025)$  \n$pH = 2.60206$\n\n**Answer**\n\n```answer\nverified: false\n2.60\n```"
    assert _chemistry_cards("What is the pH of 0.0025 M HCl?", reply) == ["verified: false\n2.60\n"]


def test_a_concentration_card_over_a_ph_check_is_no_ph() -> None:
    """A closing check "pH = 2.77" under [H+] = 0.0016982 M: the card of 0.0017 is [H+]."""
    reply = (
        "$[H^+] = 10^{-2.77}$  \n$[H^+] = 0.0016982\\,\\mathrm{M}$\n\n"
        "Check: $pH = -\\log(0.0017) = 2.77$\n\n**Answer**\n\n```answer\nverified: false\n0.0017\n```"
    )
    question = "A solution has a pH of 2.77. What is the hydrogen ion concentration?"
    assert _chemistry_cards(question, reply) == ["verified: false\n0.0017\n"]


def test_a_tie_at_the_figures_step_is_left_as_written() -> None:
    """35.00% to one figure: 34.9987% rounded once is 30%, the card rounded again 40%."""
    card = "```answer\nverified: true\nnotation: chemistry\nN in NH₄NO₃ = 35.00%\n```"
    assert "35.00%" in card_numbers(card, Precision(figures=1))


def test_the_answer_s_own_word_heads_its_card() -> None:
    landed = land_answer_card("$2x = 6$\n\n**Respuesta:** $x = 3$\n", "verified: true\nx = 3")
    assert "**Respuesta**" in landed
    assert "**Answer**" not in landed


def test_several_requests_get_no_answer_only_note() -> None:
    question = "Find the tension in a 1.2 m string whirling a 0.5 kg stone. Just the answer"
    messages = [{"role": "user", "content": question}]
    shown = with_layout_contract(messages, None, question, "physics", several_requests=True)
    assert shown == messages
