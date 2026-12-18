"""The cards of the physics topic round of 2026-12-17, each from its real turn: a card shows
the working's value by the rounding rule and in the unit asked, and a checked turn's
answers in parts, labelled or noted, each get a card."""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.core.config import Settings
from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES
from app.modules.chat.finalize.finalize_subjects import card_left_answers
from app.modules.chat.worked.card_numbers import card_numbers, format_card_numbers
from app.modules.chat.worked.worked_render import WorkedLayout, render_worked
from app.modules.chat.worked.worked_solution import assemble, read_record
from app.modules.physics.ask import asked_unit
from app.services.stem.answer_fence import land_answer_card
from app.services.stem.rounding_rule import Precision
from app.tests.modules.physics.support import build_verified_physics_block, extract_physics_intent

pytestmark = pytest.mark.usefixtures("thread_sympy_executor")


def _cards(text: str) -> list[str]:
    return re.findall(r"```answer\n(.*?)```", text, re.DOTALL)


def _physics_cards(question: str, reply: str) -> list[str]:
    read: asyncio.Future[object] = asyncio.new_event_loop().create_future()
    read.set_result(SimpleNamespace(subject="physics", follow=None))
    ctx = SimpleNamespace(
        user_message_content=question, verified_subject=None, photo_uncertain=None, live_read=read
    )
    return _cards(format_card_numbers(cast(Any, SimpleNamespace(text=reply, ctx=ctx))))


def test_a_card_rounding_a_value_written_with_no_unit_shows_it_by_the_rule() -> None:
    """T4 #12: the working reached 1006.08 with no unit; its card of 1.01e3 g was shown
    1010 g, three figures, where the rule shows 1006.08 g."""
    reply = (
        "$a_c = 9869.6\\,\\mathrm{m/s^2}$  \n"
        "$\\frac{a_c}{g} = \\frac{9869.6}{9.81}$  \n$\\frac{a_c}{g} = 1006.08$\n\n**Answer**\n\n"
        "```answer\nverified: false\n1.01 \\times 10^{3}\\,\\mathrm{g}\n```"
    )
    question = "a centrifuge spins at 3000 rpm with radius 10 cm. centripetal acceleration in g's"
    assert _physics_cards(question, reply) == ["verified: false\n1006.08\\,\\mathrm{g}\n"]


def test_a_card_of_an_earlier_line_s_quantity_shows_that_line_s_value() -> None:
    """T4 #10: the card is the radius, worked to 4.22515e7 m above the height's line;
    shown 42300000 m, four figures lost to a rounding of a rounding."""
    reply = (
        "$r^{3} = 7.53007 \\times 10^{22}\\,\\mathrm{m^{3}}$  \n"
        "$r = 4.22515 \\times 10^{7}\\,\\mathrm{m}$\n\n**Height above the surface**  \n"
        "$h = r - R$  \n$h = 4.22515 \\times 10^{7} - 6.371 \\times 10^{6}$  \n"
        "$h = 3.58805 \\times 10^{7}\\,\\mathrm{m}$\n\n**Answer**\n\n"
        "```answer\nverified: false\n4.23 \\times 10^{7}\\,\\mathrm{m}\n```"
    )
    assert _physics_cards("radius of a geostationary orbit?", reply) == [
        "verified: false\n42251500\\,\\mathrm{m}\n"
    ]


def test_a_card_padded_past_its_working_shows_the_working_s_places() -> None:
    """T13 #3: "T_f = 27.77" rounded on its own row to 27.8 °C, and the card padded that to
    27.80 °C: two places the working knows as 27.77."""
    reply = (
        "$T_f = \\frac{128720}{4636}$  \n$T_f = 27.77$  \n$T_f \\approx 27.8\\,\\text{°C}$\n\n"
        "The aluminium gives up $450(100 - 27.77) = 32503\\,\\text{J}$.\n\n**Answer**\n\n"
        "```answer\nverified: false\n27.80\\,^\\circ\\mathrm{C}\n```"
    )
    question = "a 0.5 kg block of aluminium at 100 °C is dropped into 1 kg of water at 20 °C"
    assert _physics_cards(question, reply) == ["verified: false\n27.77\\,^\\circ\\mathrm{C}\n"]


def test_a_physics_ratio_carded_in_units_has_no_unit() -> None:
    """T15 #3: the fraction submerged, 0.6, was carded "0.60 units"."""
    block = [
        "given: \\rho_w | 600 | kg/m^3 | density of wood",
        "given: \\rho | 1000 | kg/m^3 | density of water",
        "required: f | fraction submerged",
        "formula: Floating body | f = \\frac{\\rho_w}{\\rho}",
        "substitution: f = \\frac{600}{1000}",
        "substitution: f = 0.6",
        "answer: f | 0.6 | units",
    ]
    records = [record for line in block if (record := read_record(line)) is not None]
    text = render_worked(assemble(records), WorkedLayout(law_heading=True))
    assert "units" not in text.split("**Answer**")[1]
    # Maths keeps a length in units where the question gives none.
    assert "units" in render_worked(assemble(records), WorkedLayout()).split("**Answer**")[1]


@pytest.mark.parametrize(
    ("unit", "card"), [("cm/s^2", "15\\,\\mathrm{cm/s²}"), ("km/h²", "1944\\,\\mathrm{km/h²}")]
)
def test_a_unit_the_table_lists_only_in_parts_is_the_unit_asked(unit: str, card: str) -> None:
    """T1 #13: an acceleration asked in cm/s², a unit the table lists only as cm/s and m/s²,
    was carded 0.15 m/s²."""
    question = f"the velocity of a cyclist goes from 18 km/h to 36 km/h over 250 m. acceleration in {unit}?"
    intent = extract_physics_intent(question)
    assert intent is not None
    settings = Settings(math_tools_enabled=True, mcp_tool_loop_enabled=True)
    verified = build_verified_physics_block(intent, settings)
    assert verified is not None
    assert verified.display_answer == card


def _left(text: str, checked: str = "") -> list[str]:
    verified = SimpleNamespace(display_answer=checked, question_parts=())
    state = SimpleNamespace(
        text=text,
        server_text=False,
        was_cancelled=False,
        ctx=SimpleNamespace(verified_subject=verified),
    )
    return _cards(card_left_answers(cast(Any, state)))


@pytest.mark.parametrize(
    ("answer", "card"),
    [
        # T2 #5: each value under its label.
        (
            "Time in the air: $5.08\\,\\mathrm{s}$  \nHorizontal distance: $207.22\\,\\mathrm{m}$",
            "Time in the air: $5.08\\,\\mathrm{s}$, Horizontal distance: $207.22\\,\\mathrm{m}$",
        ),
        # T6 #1: a direction after the value.
        (
            "$F = 540\\,\\mathrm{N}$ away from the wall",
            "$F = 540\\,\\mathrm{N}$ away from the wall",
        ),
        # T3 #10: a value named in upright words is a value, not working above the card.
        (
            "$N = 468.60\\,\\mathrm{N}$  \n$\\text{kg reading} \\approx 47.77\\,\\mathrm{kg}$",
            "N = 468.60\\,\\mathrm{N},\\quad \\text{kg reading} \\approx 47.77\\,\\mathrm{kg}",
        ),
    ],
)
def test_a_checked_turn_s_answers_in_parts_each_get_the_card(answer: str, card: str) -> None:
    """The server checked one of a question's two asks and placed no card; the reply's own
    Answer, labelled, noted or named in words, was left with none (physics round, class I)."""
    assert _left(f"$x = 1$\n\n**Answer**\n\n{answer}\n") == [f"verified: false\n{card}\n"]


# Review of #3116, round 1.
@pytest.mark.parametrize(
    ("working", "card", "asked", "shown"),
    [
        # Asked to 4 places: the working's 2.9997, never the card's 3.00 padded to 3.0000.
        ("$x = 2.9997$", "x = 3.00", Precision(places=4), "x = 2.9997"),
        # Unasked, a unitless card under a finer working takes the rule's two places.
        ("$t = 2.96$", "t = 3.0", Precision(), "t = 2.96"),
    ],
)
def test_a_card_as_written_and_unpadded_both_round_the_working(
    working: str, card: str, asked: Precision, shown: str
) -> None:
    reply = f"{working}\n\n**Answer**\n\n```answer\nverified: false\n{card}\n```"
    assert _cards(card_numbers(reply, asked)) == [f"verified: false\n{shown}\n"]


def test_a_checked_card_keeps_another_quantity_s_labelled_line() -> None:
    """The kinetic energy is checked; the momentum line under it is the reply's, kept."""
    text = "$x = 1$\n\n**Answer**\n\nKinetic energy: $300000\\,\\mathrm{J}$  \nMomentum: $30000\\,\\mathrm{kg\\,m/s}$\n"
    landed = land_answer_card(text, "verified: true\n300000\\,\\mathrm{J}")
    assert "Momentum: $30000" in landed


def test_a_left_answer_beside_a_checked_card_gets_no_second_card() -> None:
    text = (
        "**Answer**\n\n```answer\nverified: true\nx = 3\n```\n\nSo, to recap:\n\n"
        "**Answer:** $x = 3$\n"
    )
    assert _left(text, "x = 3") == ["verified: true\nx = 3\n"]


def test_a_left_answer_the_checked_value_contradicts_gets_no_card() -> None:
    """35 m/s beside a checked 350 m/s: the reply keeps its line, no card claims either."""
    text = "$v = 250 \\times 0.14$\n\n**Answer**\n\n$v = 35\\,\\mathrm{m/s}$\n"
    assert _left(text, "350\\,\\mathrm{m/s}") == []


# Review of #3116, round 2.
@pytest.mark.parametrize(
    ("answer", "card"),
    [
        (
            "Speed: $5\\,\\mathrm{m/s}$  \nCheck: $5 \\times 2 = 10$",
            "Speed: $5\\,\\mathrm{m/s}$",
        ),
        (
            "Area: $12\\,\\mathrm{cm^2}$  \nPerimeter: $2(3+4) = 14\\,\\mathrm{cm}$",
            "Area: $12\\,\\mathrm{cm}^{2}$",
        ),
    ],
)
def test_a_labelled_check_or_sum_is_no_value_of_the_card(answer: str, card: str) -> None:
    text = f"$x = 1$\n\n**Answer**\n\n{answer}\n"
    assert _cards(land_answer_card(text, None)) == [f"verified: false\n{card}\n"]


def test_a_unitless_value_a_check_contradicts_gets_no_card() -> None:
    """Part (b)'s "T = 0.005" beside the checked period 0.004 s."""
    text = "$T = 1/250$\n\n**Answer**\n\n$T = 0.005$\n"
    verified = SimpleNamespace(
        display_answer="350\\,\\mathrm{m/s}",
        question_parts=(SimpleNamespace(display_answer="0.004\\,\\mathrm{s}"),),
    )
    state = SimpleNamespace(
        text=text,
        server_text=False,
        was_cancelled=False,
        ctx=SimpleNamespace(verified_subject=verified),
    )
    assert _cards(card_left_answers(cast(Any, state))) == []


def test_left_answers_reads_the_check_before_an_uncertain_photo_unchecks_it() -> None:
    names = [finalize_pass.name for finalize_pass in FINALIZE_PASSES]
    assert names.index("left_answers") < names.index("server_answer_cards")


@pytest.mark.parametrize("question", ["What is the bond energy in H2?", "and in N2O?"])
def test_a_formula_is_no_unit_asked(question: str) -> None:
    assert asked_unit(question) is None
