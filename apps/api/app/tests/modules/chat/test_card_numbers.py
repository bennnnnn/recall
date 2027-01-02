# ruff: noqa: RUF003 -- questions write −.
"""Every card's number by the one rule, whoever wrote it, save a chemistry solver's checked card,
which keeps its data's figures (``chat.worked.card_numbers``)."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from app.modules.chat.worked.card_numbers import card_numbers
from app.modules.chemistry.block import VerifiedChemistry
from app.services.stem.rounding_rule import Precision


def _card(value: str, verified: str = "false") -> str:
    return f"```answer\nverified: {verified}\n{value}\n```"


def test_a_card_shows_the_working_s_value_rounded_once() -> None:
    """The owner's chat, 2026-11-18: the working reached 109324.04 Pa and the card said
    1.09 x 10^5, as the prompt's "3 significant figures" had the model write it."""
    reply = "$P = 820 \\times 133.322$\n$P = 109324.04\\,\\mathrm{Pa}$\n\n**Answer**\n\n" + _card(
        "1.09 \\times 10^{5}\\,\\mathrm{Pa}"
    )
    assert _card("109324.04\\,\\mathrm{Pa}") in card_numbers(reply, Precision())


def test_a_card_in_another_unit_than_its_working_keeps_its_own_value() -> None:
    reply = "$P = 109324.04\\,\\mathrm{Pa}$\n\n" + _card("1.0932404\\,\\mathrm{bar}")
    assert _card("1.09\\,\\mathrm{bar}") in card_numbers(reply, Precision())


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        # Nothing above works -3.5 out: its figures as written, never a padded zero.
        ("x = 2 \\text{ or } x = -3.5", "x = 2 \\text{ or } x = -3.5"),
        ("20\\,\\mathrm{m/s}", "20\\,\\mathrm{m/s}"),
        ("6.022 \\times 10^{23}", "6.02 \\times 10^{23}"),
        (
            "0.2727\\,\\mathrm{A}",
            "0.27\\,\\mathrm{A}",
        ),  # two places below 1 too (owner, 2026-11-25)
        ("K_{p} = 1.2 \\times 10^{-4}", "K_{p} = 1.2 \\times 10^{-4}"),  # no figure added
        ("2400\\,\\mathrm{m^{2}}", "2400\\,\\mathrm{m^{2}}"),  # a unit's power is no number
        # A negative power in a unit is no number either (review).
        ("a = 9.8123\\,\\mathrm{m\\,s^{-2}}", "a = 9.81\\,\\mathrm{m\\,s^{-2}}"),
        ("c = 0.12345\\,\\mathrm{mol\\,L^-1}", "c = 0.12\\,\\mathrm{mol\\,L^-1}"),
        # An exact whole number stays whole at any size (review): 2^40, 20!.
        ("x = 1099511627776", "x = 1099511627776"),
        ("2432902008176640000", "2432902008176640000"),
        ("E = 6000000000\\,\\mathrm{J}", "E = 6.00 \\times 10^{9}\\,\\mathrm{J}"),
    ],
)
def test_each_number_on_a_card_follows_the_rule(value: str, shown: str) -> None:
    assert card_numbers(_card(value, "true"), Precision()) == _card(shown, "true")


@pytest.mark.parametrize(
    "value",
    [
        "\\mathrm{pH} = 2.874",  # a pH's decimals are its concentration's figures
        "x = \\frac{1}{3}",  # exact
        "3/4",
        "x^2 + 2.5x",  # an expression
    ],
)
def test_what_is_no_plain_value_is_left_as_written(value: str) -> None:
    assert card_numbers(_card(value), Precision()) == _card(value)


def test_money_is_written_to_the_cent_with_its_thousands_grouped() -> None:
    """Money is no plain value: the money writer's rule, to the cent, ``{,}`` in TeX."""
    assert card_numbers(_card("\\$1,234.567"), Precision()) == _card("\\$1{,}234.57")


def test_the_precision_asked_is_the_card_s() -> None:
    assert card_numbers(_card("18.5185\\,\\mathrm{m/s}"), Precision(places=1)) == _card(
        "18.5\\,\\mathrm{m/s}"
    )


def test_a_whole_card_is_never_taken_back_to_its_working_s_decimals() -> None:
    """Review: 120 / 45 = 2.67 buses, carded 3, came back as 2.67."""
    reply = "$n = 120 \\div 45 = 2.67$, so round up.\n\n" + _card("n = 3")
    assert card_numbers(reply, Precision()) == reply


def test_a_whole_card_in_a_unit_of_measure_shows_its_working_s_value() -> None:
    """The owner's chat (2026-11-20): the tension at the bottom carded 104 N, three figures,
    beside the top's 45.57 N; its working reached 104.43 N."""
    reply = "$T = 104.43\\,\\mathrm{N}$\n\n" + _card("104\\,\\mathrm{N}")
    assert card_numbers(reply, Precision()).endswith(_card("104.43\\,\\mathrm{N}"))
    # A count stays the whole number the question needs.
    counted = "$n = 2.67$\n\n" + _card("n = 3 buses")
    assert card_numbers(counted, Precision()) == counted


def test_a_greek_name_is_read_and_its_number_follows_the_rule() -> None:
    assert card_numbers(
        _card("\\lambda = 5.876 \\times 10^{-7}\\,\\mathrm{m}"), Precision()
    ) == _card("\\lambda = 5.88 \\times 10^{-7}\\,\\mathrm{m}")


def test_a_card_the_model_left_open_follows_the_rule_once_closed() -> None:
    """Review: an open card shipped "13.333333 m/s" where a closed one was 13.33. The pass
    runs after ``close_fences`` (the pass order test), so the closed card is the one read."""
    from app.services.text.md_fence_scan import close_unclosed_fences

    reply = "$v = 160 / 12$\n\n```answer\nv = 13.333333\\,\\mathrm{m/s}"
    shown = card_numbers(close_unclosed_fences(reply), Precision())
    assert "v = 13.33\\,\\mathrm{m/s}" in shown and "13.333333" not in shown


def _state(text: str, question: str, verified: object) -> object:
    from types import SimpleNamespace

    ctx = SimpleNamespace(
        user_message_content=question, verified_subject=verified, photo_uncertain=None
    )
    return SimpleNamespace(text=text, ctx=ctx)


def _chemistry(question: str) -> VerifiedChemistry:
    from app.modules.chemistry.block import build_verified_chemistry
    from app.modules.chemistry.extract import extract_chemistry_intent

    intent = extract_chemistry_intent(question)
    assert intent is not None
    verified = build_verified_chemistry(intent)
    assert verified is not None
    return verified


@pytest.mark.parametrize(
    ("tail", "shown"),
    [
        ("to 3 significant figures.", "36.0"),
        ("to the nearest gram.", "36"),
        ("(to 3 significant figures).", "36.0"),
        ("(rounded to 2 decimal places)", "36.03"),
        ("(in scientific notation).", r"3.60 \times 10^{1}"),
        ("(to 3 significant figures in scientific notation).", r"3.60 \times 10^{1}"),
        ("(to 3 significant figures) and show the steps.", "36.0"),
        ("in scientific notation.", r"3.60 \times 10^{1}"),
        ("to 3 significant figures in scientific notation.", r"3.60 \times 10^{1}"),
        ("in scientific notation to 3 significant figures.", r"3.60 \times 10^{1}"),
        ("and write the answer in standard index form.", r"3.60 \times 10^{1}"),
        (". Show the working. Give the answer in scientific notation.", r"3.60 \times 10^{1}"),
        ("in scientific notation. Show the steps.", r"3.60 \times 10^{1}"),
        ("to two decimal places.", "36.03"),
        (". Round your answer to 2 decimal places.", "36.03"),
        (", rounded to three significant figures.", "36.0"),
    ],
)
def test_conversion_precision_reaches_the_checked_card(tail: str, shown: str) -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.modules.chemistry.direct import maybe_direct_chemistry_reply
    from app.services.stem.answer_fence import mark_server_answer_fences

    question = f"Find the mass of 2.00 mol of H2O {tail}"
    verified = _chemistry(question)
    reply = maybe_direct_chemistry_reply(verified, has_image_attachment=False, user_text=question)
    assert reply
    state = _state(mark_server_answer_fences(reply), question, verified)
    rendered = format_card_numbers(state)  # type: ignore[arg-type]
    card = rendered.partition("```answer")[2]
    assert "verified: true" in card and rf"{shown}\,\mathrm{{g}}" in card


@pytest.mark.parametrize(
    ("question", "shown"),
    [
        ("Find the mass of 2.00 mol of H2O to 2 decimal places, just the answer.", "36.03"),
        ("Find the mass of 2.00 mol of H2O to 4 significant figures, just the answer.", "36.03"),
        ("Find the mass of 2.00 mol of H2O, just the answer.", "36.0"),
        ("Find the mass of 2.00 mol of H2O to 6 decimal places, just the answer.", "36.0"),
    ],
)
def test_answer_only_precision_uses_the_solvers_own_working(question: str, shown: str) -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.modules.chemistry.direct import maybe_direct_chemistry_reply
    from app.services.stem.answer_fence import mark_server_answer_fences

    verified = _chemistry(question)
    reply = maybe_direct_chemistry_reply(verified, has_image_attachment=False, user_text=question)
    assert reply and "**Given**" not in reply
    text = mark_server_answer_fences(reply)
    state = _state(text, question, verified)
    rendered = format_card_numbers(state)  # type: ignore[arg-type]
    assert "verified: true" in rendered and rf"{shown}\,\mathrm{{g}}" in rendered
    assert "**Substitution**" not in rendered
    # An unrelated card rounding to the same value cannot borrow this calculation.
    other = text.replace("H₂O", "CO₂")
    assert other != text
    assert format_card_numbers(_state(other, question, verified)) == other  # type: ignore[arg-type]


_TITRATION = (
    "25.00 mL of HCl is titrated with 0.1000 M NaOH and it takes 32.45 mL to reach the "
    "endpoint. What is the concentration of HCl?"
)


@pytest.mark.parametrize(
    ("question", "working", "card", "shown"),
    [
        # Four figures of data: the card keeps 0.1298, never the rule's 0.130.
        (
            _TITRATION,
            "$c = 0.12980\\,\\mathrm{mol/L}$",
            "c_{2} = 0.1298\\,\\mathrm{mol/L}",
            "c_{2} = 0.1298\\,\\mathrm{mol/L}",
        ),
        # Two figures of data (4 g, raised to the two-figure floor): 36 g over a working of
        # 35.74 g stays so, never the rule's 35.74.
        (
            "how much water do i get if i burn 4 g of hydrogen",
            "$m = 35.74\\,\\mathrm{g}$",
            "m = 36\\,\\mathrm{g}",
            "m = 36\\,\\mathrm{g}",
        ),
        # Three figures: a dilution to 0.0500 M keeps its zeros, never the rule's 0.05.
        (
            "25.0 mL of 0.200 M HCl is diluted to 100.0 mL. What is the new concentration?",
            "$c_{2} = 0.05\\,\\mathrm{mol/L}$",
            "c_{2} = 0.0500\\,\\mathrm{mol/L}",
            "c_{2} = 0.0500\\,\\mathrm{mol/L}",
        ),
        # A question that asks a precision still gets it, from the working's value.
        (
            "how much water do i get if i burn 4 g of hydrogen, to 2 decimal places",
            "$m = 35.74\\,\\mathrm{g}$",
            "m = 36\\,\\mathrm{g}",
            "m = 35.74\\,\\mathrm{g}",
        ),
    ],
)
def test_a_chemistry_card_keeps_its_data_s_figures(
    question: str, working: str, card: str, shown: str
) -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers

    verified = _chemistry(question.removesuffix(", to 2 decimal places"))
    reply = f"{working}\n\n**Answer**\n\n" + _card(card, "true")
    state = _state(reply, question, verified)
    assert format_card_numbers(state) == f"{working}\n\n**Answer**\n\n" + _card(shown, "true")  # type: ignore[arg-type]


def test_a_physics_card_still_follows_the_rule() -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    reply = "$P = 109324.04\\,\\mathrm{Pa}$\n\n" + _card(
        "1.09 \\times 10^{5}\\,\\mathrm{Pa}", "true"
    )
    state = _state(reply, "find P", VerifiedPhysicsBlock(text=""))
    assert _card("109324.04\\,\\mathrm{Pa}", "true") in format_card_numbers(state)  # type: ignore[arg-type]
    # A chemistry turn with a physics part: every card follows the rule (review).
    mixed = replace(_chemistry(_TITRATION), question_parts=(VerifiedPhysicsBlock(text=""),))
    state = _state(reply, "find P", mixed)
    assert _card("109324.04\\,\\mathrm{Pa}", "true") in format_card_numbers(state)  # type: ignore[arg-type]


def test_the_model_s_unchecked_card_on_a_chemistry_turn_keeps_the_data_s_figures() -> None:
    """A card the model wrote, left unchecked because the reply contradicted the solve, is
    shown by chemistry's rule too: the titration's four figures (chemistry round,
    2026-12-02; it followed the two-places rule until then)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    verified = _chemistry(_TITRATION)
    reply = "$m = 345.1234\\,\\mathrm{g}$\n\n" + _card("m = 345.1234\\,\\mathrm{g}")
    state = _state(reply, _TITRATION, verified)
    assert _card("m = 345.1\\,\\mathrm{g}") in format_card_numbers(state)  # type: ignore[arg-type]


def _read_as(subject: str) -> asyncio.Future[object]:
    from types import SimpleNamespace

    read: asyncio.Future[object] = asyncio.new_event_loop().create_future()
    read.set_result(SimpleNamespace(subject=subject))
    return read


@pytest.mark.parametrize(
    ("question", "working", "card", "shown"),
    [
        # A different molar mass in the explanation gives 1.92, also rounding to 2.
        (
            "How many moles in 48 g of Mg? M = 24 g/mol. M = 25 g/mol.",
            "$n = 2\\,\\mathrm{mol}$\nUsing the other value gives $48 \\div 25 = 1.92$ mol.",
            r"n = 2\,\mathrm{mol}",
            r"n = 2\,\mathrm{mol}",
        ),
        # 10.0 g of iron: three figures, never the rule's 14.30 (feature walkthrough B4).
        (
            "Balance Fe + O2 -> Fe2O3. Then how many grams of Fe2O3 form from 10.0 g of iron?",
            "$m = 14.297\\,\\mathrm{g}$",
            "m = 14.30\\,\\mathrm{g}",
            "m = 14.3\\,\\mathrm{g}",
        ),
        # A zero the working knows is kept: 3.00 M from 500. mL and 1.50 mol.
        (
            "if I dissolve 1.50 mol in enough water to make 500. mL, what's the molarity?",
            "$c = 3.000\\,\\mathrm{M}$",
            "c = 3\\,\\mathrm{M}",
            "c = 3.00\\,\\mathrm{M}",
        ),
        # A sum of the givens keeps their decimal places: 0.80 V and −2.37 V make 3.17 V.
        (
            "E°(Mg2+/Mg) = −2.37 V and E°(Ag+/Ag) = +0.80 V. Find E°cell.",
            "$E = 3.17\\,\\mathrm{V}$",
            "E = 3.17\\,\\mathrm{V}",
            "E = 3.17\\,\\mathrm{V}",
        ),
    ],
)
def test_a_model_card_on_a_chemistry_turn_the_server_did_not_solve_keeps_the_data_s_figures(
    question: str, working: str, card: str, shown: str
) -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = f"{working}\n\n**Answer**\n\n" + _card(card)
    state = _state(reply, question, None)
    state.ctx.live_read = _read_as("chemistry")  # type: ignore[attr-defined]
    assert format_card_numbers(state).endswith(_card(shown))  # type: ignore[arg-type]


def test_asking_for_the_data_s_figures_gives_them() -> None:
    """ "To the correct number of significant figures" shows what not asking does (review)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    question = (
        "How many grams of Fe2O3 form from 10.0 g of iron? Give the answer to the correct "
        "number of significant figures."
    )
    reply = "$m = 14.297\\,\\mathrm{g}$\n\n**Answer**\n\n" + _card("m = 14.30\\,\\mathrm{g}")
    state = _state(reply, question, None)
    state.ctx.live_read = _read_as("chemistry")  # type: ignore[attr-defined]
    assert format_card_numbers(state).endswith(_card("m = 14.3\\,\\mathrm{g}"))  # type: ignore[arg-type]


def test_a_model_card_is_never_padded_past_its_working() -> None:
    """A working of 3.0 g is no 3.000 g, whatever the data's four figures (review)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = "$m = 3.0\\,\\mathrm{g}$\n\n**Answer**\n\n" + _card("m = 3\\,\\mathrm{g}")
    state = _state(reply, "What is the mass of 1.000 mol of X?", None)
    state.ctx.live_read = _read_as("chemistry")  # type: ignore[attr-defined]
    assert "3.000" not in format_card_numbers(state)  # type: ignore[arg-type]


def test_a_question_with_a_decimal_comma_keeps_the_rule() -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = "$m = 14.297\\,\\mathrm{g}$\n\n**Answer**\n\n" + _card("m = 14.30\\,\\mathrm{g}")
    state = _state(reply, "Quelle masse de Fe2O3 se forme à partir de 10,0 g de fer ?", None)
    state.ctx.live_read = _read_as("chemistry")  # type: ignore[attr-defined]
    assert format_card_numbers(state).endswith(_card("m = 14.30\\,\\mathrm{g}"))  # type: ignore[arg-type]


def test_a_model_card_with_no_working_is_never_padded() -> None:
    """58.4 g of 1.000 mol NaCl is no 58.40 g: the true 58.44 says otherwise (review)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = "**Answer**\n\n" + _card("m = 58.4\\,\\mathrm{g}")
    state = _state(reply, "What is the mass of 1.000 mol NaCl?", None)
    state.ctx.live_read = _read_as("chemistry")  # type: ignore[attr-defined]
    assert format_card_numbers(state) == reply  # type: ignore[arg-type]


def test_a_model_card_on_a_maths_turn_still_follows_the_rule() -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = "$m = 14.297$\n\n**Answer**\n\n" + _card("m = 14.297")
    state = _state(reply, "A rope is 10.0 m long. Find m.", None)
    state.ctx.live_read = _read_as("maths")  # type: ignore[attr-defined]
    assert format_card_numbers(state).endswith(_card("m = 14.30"))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("question", "working", "card", "shown"),
    [
        # The working knows 2.361 to three places: the asked precision takes it.
        (
            "Clausius-Clapeyron: P1=1.0, T1=300, T2=350, dH=15000. Find P2.",
            "$P_{2} = 1.0 \\times \\exp [-(15000) / (8.3145) \\times (1/350 - 1/300)] = 2.361$",
            "P_{2} = 2.4",
            "P_{2} = 2.361",
        ),
        # A working that stops on the rounded value knows no more: the card stays (review).
        (
            "Clausius-Clapeyron: P1=1.0, T1=300, T2=350, dH=15000. Find P2.",
            "$P_{2} = 2.4$",
            "P_{2} = 2.4",
            "P_{2} = 2.4",
        ),
    ],
)
def test_an_asked_precision_takes_a_chemistry_card_only_as_far_as_the_working_knows(
    question: str, working: str, card: str, shown: str
) -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = f"{working}\n\n**Answer**\n\n" + _card(card, "true")
    state = _state(reply, question + " to 3 decimal places", _chemistry(question))
    assert format_card_numbers(state).endswith(_card(shown, "true"))  # type: ignore[arg-type]


def test_a_power_of_ten_card_knows_only_its_mantissa_s_figures() -> None:
    """3.4 x 10^2 g knows two figures: "to 3 significant figures" with no working that reached
    the value leaves the card as written, never 340 g (review)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    question = "What is the mass of 3.5 mol of H2SO4 in grams"
    reply = "$m \\approx 340\\,\\mathrm{g}$\n\n**Answer**\n\n" + _card(
        "m = 3.4 \\times 10^{2}\\,\\mathrm{g}", "true"
    )
    state = _state(reply, question + ", to 3 significant figures", _chemistry(question))
    assert format_card_numbers(state) == reply  # type: ignore[arg-type]


def test_an_uncertain_photo_s_unchecked_solver_card_keeps_its_figures() -> None:
    """A photo read uncertainly unchecks the solver's card; it keeps 0.1298, never the rule's
    0.130 (review)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = "$c = 0.12980\\,\\mathrm{mol/L}$\n\n**Answer**\n\n" + _card(
        "c_{2} = 0.1298\\,\\mathrm{mol/L}"
    )
    state = _state(reply, _TITRATION, _chemistry(_TITRATION))
    state.ctx.photo_uncertain = True  # type: ignore[attr-defined]
    assert format_card_numbers(state) == reply  # type: ignore[arg-type]


def test_an_uncertain_photo_s_model_card_still_rounds() -> None:
    """On that photo the model's own card, a value the solver did not reach, is rounded, to
    the data's four figures on a chemistry turn (review; chemistry round, 2026-12-02)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    reply = "$c = 0.12980\\,\\mathrm{mol/L}$\n\n**Answer**\n\n" + _card(
        "c_{2} = 0.131234\\,\\mathrm{mol/L}"
    )
    state = _state(reply, _TITRATION, _chemistry(_TITRATION))
    state.ctx.photo_uncertain = True  # type: ignore[attr-defined]
    assert _card("c_{2} = 0.1312\\,\\mathrm{mol/L}") in format_card_numbers(state)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "written",
    [
        r"3.2\times10^{-19}",
        r"3.2 \times 10^{-19}",
        # TeX's spacing around the times sign is the number's (review of #2592): the card
        # read one number and rewrote only "3.2", leaving its power, so it showed 10^-38.
        r"3.2\,\times\,10^{-19}",
        r"3.2\;\cdot\;10^{-19}",
        # Prose spellings: every one is one number, written once by the rule.
        "3.2 × 10^-19",
        "3.2 x 10^-19",
        "3.2*10^-19",
        "3.2 · 10^-19",
        "3.2 × 10⁻¹⁹",
        "3.2 × 10^−19",
        "3.2e-19",
    ],
)
def test_a_card_in_powers_of_ten_is_written_once_whatever_its_spelling(written: str) -> None:
    reply = _card(f"E = {written}\\,\\mathrm{{J}}")
    assert card_numbers(reply, Precision()) == _card("E = 3.2 \\times 10^{-19}\\,\\mathrm{J}")


def test_a_card_of_a_multi_digit_power_keeps_it_whole() -> None:
    """10^23 is ten to the 23rd: read as 10^2 and a 3, the card was two numbers."""
    reply = _card("N = 6.02 × 10^23")
    assert card_numbers(reply, Precision()) == _card("N = 6.02 \\times 10^{23}")


@pytest.mark.parametrize(
    ("working", "card", "shown"),
    [
        # A model's zero past its last figure is no figure: 20.1 under "v = 20.1 m/s".
        ("$v = 20.1\\,\\mathrm{m/s}$", "20.10\\,\\mathrm{m/s}", "20.1\\,\\mathrm{m/s}"),
        # Worked out again where the working can: I = 5/2 is 2.50 A, known to its zeros.
        ("$I = \\frac{5}{2}$", "2.50\\,\\mathrm{A}", "2.50\\,\\mathrm{A}"),
        # The working wrote it to more places: 8.6957 is 8.70, its zero known.
        (
            "$\\vec{v} = 8.6957\\hat{j}$",
            "8.70\\hat{j}\\,\\mathrm{m/s}",
            "8.70\\hat{j}\\,\\mathrm{m/s}",
        ),
    ],
    ids=["padded", "known-zeros", "worked-places"],
)
def test_a_model_s_padded_zero_is_no_figure_it_knows(working: str, card: str, shown: str) -> None:
    """Textbook round, 2026-11-26: 21.65 m/s carded 21.70, 20.106 m/s carded 20.10."""
    reply = f"{working}\n\n**Answer**\n\n{_card(card)}"
    assert card_numbers(reply, Precision()).endswith(_card(shown))


def test_a_server_card_keeps_its_zeros() -> None:
    assert card_numbers(_card("2.50\\,\\mathrm{A}", "true"), Precision()) == _card(
        "2.50\\,\\mathrm{A}", "true"
    )


@pytest.mark.parametrize(
    ("card", "shown"),
    [
        (
            "\\begin{pmatrix}7/9\\\\-23/9\\end{pmatrix}\\,\\mathrm{m/s}",
            "\\begin{pmatrix}0.78\\\\-2.56\\end{pmatrix}\\,\\mathrm{m/s}",
        ),
        ("v = \\frac{30}{7}\\,\\mathrm{m/s}", "v = 4.29\\,\\mathrm{m/s}"),
        ("x = 1/3", "x = 1/3"),  # a pure number keeps maths' exact fraction
    ],
)
def test_a_measured_card_s_fractions_are_decimals(card: str, shown: str) -> None:
    """A velocity of (7/9, -23/9) m/s is read to two places, never in ninths."""
    assert card_numbers(_card(card), Precision()) == _card(shown)


def test_a_named_vector_card_follows_the_rule() -> None:
    reply = _card("\\vec{a} = 0.298\\hat{i}\\ \\text{m/s}^2")
    assert card_numbers(reply, Precision()) == _card("\\vec{a} = 0.30\\hat{i}\\ \\text{m/s}^2")


_DATA_ASKED = (
    "1. A trolley travels 4.345 m in 1.2 s. What is its average speed? Give the answer to the "
    "correct number of significant figures."
)


@pytest.mark.parametrize(("figures", "shown"), [(2, "3.6"), (3, "3.62"), (0, "3.62")])
def test_the_data_s_figures_are_the_solver_s(figures: int, shown: str) -> None:
    """The solver's bound values say the figures; none read leaves the rule (review of
    #2604: a list's "1." showed a checked 3.62 m/s as "4 m/s")."""
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    block = VerifiedPhysicsBlock(text="", subject="physics", data_figures=figures)
    card = _card("3.620833\\,\\mathrm{m/s}", "true")
    state = _state(card, _DATA_ASKED, block if figures else None)
    assert format_card_numbers(cast(FinalizeState, state)) == _card(
        f"{shown}\\,\\mathrm{{m/s}}", "true"
    )


def test_a_chemistry_card_keeps_its_own_data_figures() -> None:
    """Chemistry's solver already writes the data's figures (``chemistry.sig_figs``): one rule
    of the data's figures, never a second count of the question's numbers (review of #2604)."""
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers

    question = "What is the mass of 2.00 mol of NaCl?"
    verified = _chemistry(question)
    card = _card(verified.canonical_answer or "", "true")
    line = f"{question} Give it to the correct number of significant figures."
    state = _state(card, line, verified)
    assert format_card_numbers(cast(FinalizeState, state)) == card


def test_an_exact_value_asked_keeps_the_fraction() -> None:
    card = _card("v = \\frac{7}{9}\\,\\mathrm{m/s}")
    assert card_numbers(card, Precision(unrounded=True)) == card


def test_the_server_s_own_unchecked_card_keeps_its_zeros() -> None:
    """The formal reader's 2.50 A is the server's value, known to its zeros (review of #2604)."""
    reply = "Worked out again from the values in the question:\n\n" + _card("2.50\\ \\mathrm{A}")
    assert card_numbers(reply, Precision()) == reply
    laid_out = "$I = 2.5$\n\n" + _card("2.50\\,\\mathrm{A}")
    assert card_numbers(laid_out, Precision(), model_cards=False) == laid_out


@pytest.mark.parametrize(
    "card",
    [
        # A mixed number is left as written: its fraction alone read 30.75 m (round 2, #2604).
        "L = 3\\frac{3}{4}\\,\\mathrm{m}",
        "L = 3 3/4\\,\\mathrm{m}",
        "L = 3\\tfrac{3}{4}\\,\\mathrm{m}",
        "3 \\frac{1}{2}\\,\\mathrm{s}",
    ],
)
def test_a_mixed_number_is_left_as_written(card: str) -> None:
    assert card_numbers(_card(card), Precision()) == _card(card)


def test_each_value_of_a_model_card_of_several_takes_its_own_figures() -> None:
    """10.0 g of Mg and of Al: 0.411 mol and 0.371 mol, each to the data's three figures,
    never the rule's two places for both (chemistry round 2, m09)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    question = "Which contains more atoms, 10.0 g of Mg or 10.0 g of Al?"
    reply = (
        "$n_{Mg} = 10.0 / 24.305 = 0.41144\\,\\mathrm{mol}$\n"
        "$n_{Al} = 10.0 / 26.982 = 0.37062\\,\\mathrm{mol}$\n\n**Answer**\n\n"
        + _card("n_{Mg} = 0.41\\,\\mathrm{mol},\\ n_{Al} = 0.37\\,\\mathrm{mol}")
    )
    state = _state(reply, question, None)
    state.ctx.live_read = _read_as("chemistry")  # type: ignore[attr-defined]
    assert format_card_numbers(state).endswith(  # type: ignore[arg-type]
        _card("n_{Mg} = 0.411\\,\\mathrm{mol},\\ n_{Al} = 0.371\\,\\mathrm{mol}")
    )


@pytest.mark.parametrize(
    ("figures", "shown"),
    [(3, "48.9"), (2, "49"), (0, "48.94")],
)
def test_a_gas_law_s_checked_card_keeps_its_data_s_figures_unasked(
    figures: int, shown: str
) -> None:
    """A gas law is graded by its data's figures, whichever subject reads it (owner,
    2026-12-03): 48.9 g/mol from 3-figure data, never the rule's 48.94; no figures read
    leaves the rule."""
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    block = VerifiedPhysicsBlock(
        text="", subject="physics", data_figures=figures, figures_graded=True
    )
    card = _card("48.9361\\,\\mathrm{g/mol}", "true")
    state = _state(card, "A 0.500 g gas sample ... What is its molar mass?", block)
    assert format_card_numbers(cast(FinalizeState, state)) == _card(
        f"{shown}\\,\\mathrm{{g/mol}}", "true"
    )


def test_another_physics_law_s_card_keeps_the_rule_unasked() -> None:
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    block = VerifiedPhysicsBlock(text="", subject="physics", data_figures=2)
    card = _card("3.620833\\,\\mathrm{m/s}", "true")
    state = _state(card, "A trolley travels 4.345 m in 1.2 s. Its speed?", block)
    assert format_card_numbers(cast(FinalizeState, state)) == _card("3.62\\,\\mathrm{m/s}", "true")


def test_a_question_in_parts_is_graded_only_when_every_part_is_a_gas_law() -> None:
    """A gas part beside a trolley part: the trolley's checked card keeps the rule, whichever
    part comes first (review of #2743)."""
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    gas = VerifiedPhysicsBlock(text="", subject="physics", data_figures=2, figures_graded=True)
    trolley = VerifiedPhysicsBlock(text="", subject="physics", data_figures=2)
    card = _card("3.620833\\,\\mathrm{m/s}", "true")
    for first in (gas, trolley):
        block = replace(first, question_parts=(gas, trolley))
        state = _state(card, "A gas ... A trolley ...", block)
        assert format_card_numbers(cast(FinalizeState, state)) == _card(
            "3.62\\,\\mathrm{m/s}", "true"
        )


def test_a_gas_law_turn_never_pads_the_model_s_own_card() -> None:
    """The data's figures are the checked card's: the model's unchecked 0.02 mol stays 0.02,
    never 0.020 (review of #2743)."""
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    block = VerifiedPhysicsBlock(text="", subject="physics", data_figures=3, figures_graded=True)
    reply = _card("48.9361\\,\\mathrm{g/mol}", "true") + "\n\n" + _card("n = 0.02\\,\\mathrm{mol}")
    shown = format_card_numbers(cast(FinalizeState, _state(reply, "A gas ...", block)))
    assert shown == _card("48.9\\,\\mathrm{g/mol}", "true") + "\n\n" + _card(
        "n = 0.02\\,\\mathrm{mol}"
    )


def test_a_card_of_several_values_sharing_one_unit_is_shown_at_one_precision() -> None:
    """ "0.41, 0.37 mol" writes the unit once: each value takes it, and its own figures, never
    a neighbour at the rule's places (review of #2743)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    question = "Which contains more atoms, 10.0 g of Mg or 10.0 g of Al?"
    reply = (
        "$n_{Mg} = 10.0 / 24.305 = 0.41144\\,\\mathrm{mol}$\n"
        "$n_{Al} = 10.0 / 26.982 = 0.37062\\,\\mathrm{mol}$\n\n**Answer**\n\n"
        + _card("n_{Mg} = 0.41,\\ n_{Al} = 0.37\\,\\mathrm{mol}")
    )
    state = _state(reply, question, None)
    state.ctx.live_read = _read_as("chemistry")  # type: ignore[attr-defined]
    shown = format_card_numbers(state)  # type: ignore[arg-type]
    assert shown.endswith(_card("n_{Mg} = 0.411,\\ n_{Al} = 0.371\\,\\mathrm{mol}"))


def test_a_real_gas_law_solve_shows_its_data_s_figures() -> None:
    """The wiring end to end: physics' solve marks the gas law graded, and the card pass
    shows 0.812 mol from 10.0 L, 2.00 atm and 300 K (review of #2743)."""
    from typing import cast

    from app.core.config import get_settings
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.modules.physics.prompt import solve_physics_request

    question = "how many moles of gas are in a 10.0 L tank at 2.00 atm and 300 K?"
    outcome, block = solve_physics_request(question, get_settings(), True)
    assert outcome == "verified" and block is not None and block.graded_figures == 3
    reply = "$n = 0.81244\\,\\mathrm{mol}$\n\n**Answer**\n\n" + _card(
        "0.81\\,\\mathrm{mol}", "true"
    )
    shown = format_card_numbers(cast(FinalizeState, _state(reply, question, block)))
    assert shown.endswith(_card("0.812\\,\\mathrm{mol}", "true"))


@pytest.mark.parametrize(
    ("above", "card", "shown"),
    [
        # No unrounded working above: the checked card is never padded (0.81 is no 0.810).
        ("Rounded: $n = 0.81$ mol\n\n", "0.81\\,\\mathrm{mol}", "0.81\\,\\mathrm{mol}"),
        # A temperature in Celsius keeps the rule, as chemistry's card does.
        ("$T = 174.0833\\,°\\mathrm{C}$\n\n", "174.08\\,°\\mathrm{C}", "174.08\\,°\\mathrm{C}"),
    ],
)
def test_a_gas_law_s_checked_card_is_never_padded_nor_a_celsius_reading_rounded(
    above: str, card: str, shown: str
) -> None:
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    block = VerifiedPhysicsBlock(text="", subject="physics", data_figures=3, figures_graded=True)
    reply = above + _card(card, "true")
    assert format_card_numbers(cast(FinalizeState, _state(reply, "A gas ...", block))).endswith(
        _card(shown, "true")
    )


@pytest.mark.parametrize(
    ("card", "figures", "shown"),
    [
        # The rule writes only an exact value bare: 2.0 L at 300 K to 450 K is 3.0 L.
        ("3\\,\\mathrm{L}", 2, "3.0\\,\\mathrm{L}"),
        ("12\\,\\mathrm{L}", 3, "12.0\\,\\mathrm{L}"),
        # Already as many figures as the data: as written.
        ("300\\,\\mathrm{K}", 2, "300\\,\\mathrm{K}"),
    ],
)
def test_a_gas_law_s_exact_whole_card_shows_the_data_s_figures(
    card: str, figures: int, shown: str
) -> None:
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.services.solving import VerifiedPhysicsBlock

    block = VerifiedPhysicsBlock(
        text="", subject="physics", data_figures=figures, figures_graded=True
    )
    reply = "$V_2 = 3\\,\\mathrm{L}$\n\n**Answer**\n\n" + _card(card, "true")
    assert format_card_numbers(cast(FinalizeState, _state(reply, "A gas ...", block))).endswith(
        _card(shown, "true")
    )


def test_a_real_charles_law_solve_shows_3_0_litres() -> None:
    """Live QA, 2026-12-05: "2.0 L at 300 K ... at 450 K" showed 3 L, the data's ".0" lost."""
    from typing import cast

    from app.core.config import get_settings
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.worked.card_numbers import format_card_numbers
    from app.modules.physics.prompt import solve_physics_request

    question = (
        "A gas occupies 2.0 L at 300 K. What volume does it occupy at 450 K at constant pressure?"
    )
    outcome, block = solve_physics_request(question, get_settings(), True)
    assert outcome == "verified" and block is not None and block.graded_figures == 2
    reply = "$V_2 = 0.003\\,\\mathrm{m^3} = 3\\,\\mathrm{L}$\n\n**Answer**\n\n" + _card(
        block.display_answer or "", "true"
    )
    shown = format_card_numbers(cast(FinalizeState, _state(reply, question, block)))
    assert shown.endswith(_card("3.0\\,\\mathrm{L}", "true"))


# sofia#17 (chat round 2, 2026-12-06): the working reached "M ≈ 0,154 mol/L" and the card,
# its "0,154" read as thousands, said 154 mol/L.
_SOFIA_17 = (
    "hola! necesito ayuda con molaridad, cuántos gramos de NaCl necesito para preparar 250 mL "
    "de una disolución 0,9%? y cuál sería su molaridad"
)


@pytest.mark.parametrize(
    ("question", "value"),
    [
        (_SOFIA_17, "M = 0,154\\,\\mathrm{mol/L}"),
        (_SOFIA_17, "m = 2,25\\,\\mathrm{g}"),
        # Three places after the comma in a decimal-comma reply: a decimal, never thousands.
        (_SOFIA_17, "m = 2,250\\,\\mathrm{g}"),
        ("Quelle est la masse de 0,25 mol de NaCl ?", "m = 14,61\\,\\mathrm{g}"),
        # A leading zero is never a thousands group, whatever the language.
        ("what is the molarity?", "M = 0,154\\,\\mathrm{mol/L}"),
        # The working's own decimal commas say the reply writes them ("0,9 %", "58,44").
        ("what mass?", "m = 2,250\\,\\mathrm{g}"),
        # A decimal-comma language's thousands dot: its last separator is the comma.
        (_SOFIA_17, "E = 1.234,5678\\,\\mathrm{J}"),
    ],
)
def test_a_card_written_with_a_decimal_comma_keeps_it(question: str, value: str) -> None:
    from app.modules.chat.worked.card_numbers import format_card_numbers

    working = "$MM = 58,44\\,\\mathrm{g/mol}$\n$M \\approx 0,154\\,\\mathrm{mol/L}$"
    reply = f"{working}\n\n**Respuesta**\n\n" + _card(value)
    state = _state(reply, question, None)
    assert format_card_numbers(state) == reply  # type: ignore[arg-type]


def test_an_english_card_with_thousands_commas_still_follows_the_rule() -> None:
    """A comma between digits in an English reply groups thousands, as before: an index, a
    point or a name's locants in its working ("x_{1,2}", "(2,3)", "2,4-dinitrophenol") are
    no decimal commas (review of #2872)."""
    from app.modules.chat.worked.card_numbers import format_card_numbers

    working = (
        "$x_{1,2} = 3$ at the point $(2,3)$, as in 2,4-dinitrophenol, each bit $b_i \\in \\{0,1\\}$"
    )
    reply = f"{working}\n\n**Answer**\n\n" + _card("A = 12,345\\,\\mathrm{m^2}")
    question = "Find the area to 2 significant figures."
    laid = format_card_numbers(_state(reply, question, None))  # type: ignore[arg-type]
    assert "12,345" not in laid
    assert _card("A = 12000\\,\\mathrm{m^2}") in laid


def test_every_pass_reads_the_working_s_decimal_commas() -> None:
    """One reading for the card, the working check and the lead (review of #2872)."""
    from types import SimpleNamespace

    from app.modules.chat.finalize.finalize_subjects import reply_writes_decimal_comma

    ctx = SimpleNamespace(user=None, user_message_content=_SOFIA_17.replace("hola! ", ""))
    assert reply_writes_decimal_comma(ctx, "$c = 0,9\\,\\%$")
    assert not reply_writes_decimal_comma(ctx, "$x_{1,2} = 3$")


@pytest.mark.parametrize(
    ("working", "comma"),
    [
        # sofia's working in TeX: numbers inside \frac's braces stand alone (review of #2872).
        ("$V = \\frac{0,5}{0,4} = 1,250\\,\\mathrm{L}$", True),
        ("$n = \\frac{2,25}{58,44} = 0,0385$", True),
        ("$c = 0{,}9$", True),
        # An interval, a uniform's range, a vector, an absolute value: no decimal comma.
        ("$t \\in [0,5]$ and $X \\sim U[0,1]$", False),
        ("$\\langle 3,4 \\rangle$ and $|0,5|$ and $x^{1,2}$", False),
        # A set (review of #2872).
        ("each bit $b_i \\in \\{0,1\\}$ and the set $\\{-1,2\\}$", False),
        # Decimals of three places or more, after a leading zero (review of #2872).
        ("$V = 0,250\\,\\mathrm{L}$, $n = 0,250 \\cdot 0,154 = 0,0385\\,\\mathrm{mol}$", True),
    ],
)
def test_the_working_s_decimal_commas_are_read_in_tex_too(working: str, comma: bool) -> None:
    from types import SimpleNamespace

    from app.modules.chat.finalize.finalize_subjects import reply_writes_decimal_comma

    ctx = SimpleNamespace(user=None, user_message_content="what volume?")
    assert reply_writes_decimal_comma(ctx, working) is comma


def test_the_lead_pass_is_handed_the_working_s_decimal_commas() -> None:
    """The worked_lead pass reads the reply's text, not the question alone (review of #2872)."""
    from types import SimpleNamespace
    from unittest.mock import patch

    from app.modules.chat.finalize import finalize_passes, finalize_subjects

    lead = next(p for p in finalize_passes.FINALIZE_PASSES if p.name == "worked_lead")
    ctx = SimpleNamespace(user=None, user_message_content="what mass?", worked=None)
    state = SimpleNamespace(text="$c = 0,9\\,\\%$\n\n" + _card("m = 2,25\\,\\mathrm{g}"), ctx=ctx)
    with (
        patch.object(finalize_subjects, "drop_guessed_lead", return_value="x") as drop,
        patch.object(finalize_subjects, "sent_a_picture", return_value=False),
    ):
        lead.run(state)  # type: ignore[arg-type]
    assert drop.call_args.kwargs["decimal_comma"] is True


@pytest.mark.parametrize(
    ("working", "answer", "expected"),
    [
        # A later comparison in prose can round to the card without being its source.
        (
            r"$F = 6\,\mathrm{N}$" "\n" r"At another angle, $2 \times 2.88 = 5.76$ N.",
            "F = 6",
            "F = 6",
        ),
        (r"$F = 6.12\,\mathrm{N}$" "\n" r"Compare $G = 5.81\,\mathrm{N}$.", "F = 6", "F = 6.12"),
        (r"$F = 6\,\mathrm{N}$" "\n" r"Compare $3 \times 1.98 = 5.94$ N.", "6", "6"),
        (
            r"$F = 6\,\mathrm{N}$" "\n" r"With $m = 3$ instead, $3 \times 1.98 = 5.94$ N.",
            "F = 6",
            "F = 6",
        ),
        # A result in prose is still usable when it is the only one or names the target.
        (r"That gives $3 \times 1.98 = 5.94$ N.", "F = 6", "F = 5.94"),
        (r"$F = 6\,\mathrm{N}$" "\n" r"More precisely $F = 5.94$ N.", "F = 6", "F = 5.94"),
        (r"$G = 6\,\mathrm{N}$" "\n" r"That gives $3 \times 1.98 = 5.94$ N.", "F = 6", "F = 5.94"),
        (r"$F = 6\,\mathrm{kN}$" "\n" r"That gives $3 \times 1.98 = 5.94$ N.", "F = 6", "F = 5.94"),
    ],
)
def test_a_comparison_cannot_supply_digits_for_a_different_result(
    working: str, answer: str, expected: str
) -> None:
    unit = r"\,\mathrm{N}"
    reply = working + "\n\n**Answer**\n\n" + _card(answer + unit)
    assert card_numbers(reply, Precision()).endswith(_card(expected + unit))
