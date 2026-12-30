"""The chemistry card is marked as the server's, and wrong prose beside it is flagged."""

from __future__ import annotations

import pytest

from app.modules.chemistry.block import VerifiedChemistry, build_verified_chemistry
from app.modules.chemistry.direct import format_direct_chemistry_reply, maybe_direct_chemistry_reply
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.fence import (
    replace_unclosed_chemistry_fences_safe,
    validate_chemistry_fences,
)
from app.services.stem.answer_fence import (
    UNCHECKED_ANSWER_MARKER,
    VERIFIED_ANSWER_MARKER,
    mark_server_answer_fences,
)


def _verified(question: str) -> VerifiedChemistry:
    intent = extract_chemistry_intent(question)
    assert intent is not None
    verified = build_verified_chemistry(intent)
    assert verified is not None
    return verified


_HCL = "Find pH when [H+] = 0.01"


def test_direct_chemistry_answer_only_keeps_the_checked_value() -> None:
    question = f"{_HCL}, just the answer."
    verified = _verified(question)
    reply = maybe_direct_chemistry_reply(verified, has_image_attachment=False, user_text=question)
    assert reply == "```answer\n\\mathrm{pH} = 2.00\n```\n"


def test_the_solver_card_carries_the_marker_before_its_value() -> None:
    """One quantity is maths, as every subject's card is; an equation keeps the chemistry
    notation line under the marker."""
    out = validate_chemistry_fences("Strong acid.", verified=_verified(_HCL))
    assert f"```answer\n{VERIFIED_ANSWER_MARKER}\n\\mathrm{{pH}} = 2.00\n```" in out
    balanced = validate_chemistry_fences("Balanced.", verified=_verified("Balance H2 + O2 -> H2O"))
    assert (
        f"```answer\n{VERIFIED_ANSWER_MARKER}\nnotation: chemistry\n2 H₂ + O₂ → 2 H₂O" in balanced
    )


def test_wrong_prose_beside_the_card_gets_one_correction_line() -> None:
    prose = "HCl fully dissociates, so [H⁺] = 0.1 M, which gives pH = 1.00 because −log(0.1) = 1."
    out = validate_chemistry_fences(prose, verified=_verified(_HCL))
    assert "pH = 1.00" in out
    correction = "The correct answer is $\\mathrm{pH} = 2.00$."
    assert out.count(correction) == 1
    assert out.index(correction) < out.index("```answer")


def test_steps_under_the_answer_heading_move_above_the_card() -> None:
    """The card used to follow the model's Answer lines, so its box held the working."""
    prose = (
        "**Formula**  \npH = −log[H⁺]\n\n**Answer**  \npH = −log(0.01)  \n"
        "pH = −(−2)  \npH = 2.00\n\nA strong acid gives a low pH."
    )
    out = validate_chemistry_fences(prose, verified=_verified(_HCL))
    heading = out.index(f"**Answer**\n\n```answer\n{VERIFIED_ANSWER_MARKER}\n\\mathrm{{pH}}")
    assert out.index("pH = −log(0.01)") < heading
    assert out.index("pH = −(−2)") < heading
    assert "pH = 2.00\n\nA strong" not in out
    assert out.count("**Answer**") == 1
    assert out.index("A strong acid gives a low pH.") > heading


def test_matching_prose_is_not_corrected() -> None:
    prose = "HCl is a strong acid, so [H⁺] = 0.01 M and pH = 2.00."
    out = validate_chemistry_fences(prose, verified=_verified(_HCL))
    assert "The correct answer is" not in out


@pytest.mark.parametrize(
    ("question", "prose", "checked"),
    [
        # Third review (2026-11-13): each element's mass beside the compound's, and a second
        # case beside the asked one, are no contradiction of the card.
        ("What is the molar mass of CO2?",
         "**Answer**\n$M_{\\text{C}} = 12.01$, $M_{\\text{O}} = 16.00$, so $M_{\\text{CO}_2} = 44.01$ g/mol.\n",
         True),
        ("What mass of NaCl is in 0.5 mol?",
         "**Answer**\nFor 1 mol, $m = 58.44$ g; for 0.5 mol, $m = 29.22$ g.\n", True),
        # One other value for the card's own symbol is.
        ("What mass of NaCl is in 0.5 mol?", "**Answer**\n$m = 58.44$ g\n", False),
    ],
)  # fmt: skip
def test_only_one_other_value_for_the_card_symbol_unchecks_it(
    question: str, prose: str, checked: bool
) -> None:
    out = validate_chemistry_fences(prose, verified=_verified(question))
    assert (VERIFIED_ANSWER_MARKER in out) is checked
    assert (UNCHECKED_ANSWER_MARKER in out) is not checked


def test_a_direct_reply_finalizes_to_its_marked_self_and_stays_there() -> None:
    verified = _verified(_HCL)
    reply = format_direct_chemistry_reply(verified)
    once = validate_chemistry_fences(reply, verified=verified)
    assert once == mark_server_answer_fences(reply)
    assert validate_chemistry_fences(once, verified=verified) == once


def test_the_failure_fallback_card_is_marked_too() -> None:
    out = replace_unclosed_chemistry_fences_safe("pH is 2.", _verified(_HCL))
    assert VERIFIED_ANSWER_MARKER in out


@pytest.mark.parametrize(
    "frame",
    [
        "{problem}, just the answer.",
        "Answer only: {problem}.",
        "{problem}? Please give me only the final answer with units.",
        "{problem}; no steps.",
        "{problem}\nNo working.",
    ],
)
@pytest.mark.parametrize(
    ("problem", "value"),
    [
        ("Find the mass of 2 mol of H2O", r"36\,\mathrm{g}"),
        ("Convert 48.0 g Mg to moles. M = 24.0 g/mol", r"2.00\,\mathrm{mol}"),
    ],
)
def test_conversion_answer_only_keeps_the_result(frame: str, problem: str, value: str) -> None:
    question = frame.format(problem=problem)
    reply = maybe_direct_chemistry_reply(
        _verified(question), has_image_attachment=False, user_text=question
    )
    assert reply is not None
    assert reply.startswith("```answer\n") and reply.endswith("\n```\n")
    assert value in reply and "**Solution**" not in reply


@pytest.mark.parametrize(
    "prompt",
    [
        "Find the mass of 2 mol of H2O, just the answer and explain polarity.",
        "Just the answer: how many moles in 36 g of water? (water contains salt.)",
        "How many moles in 36 g of water and ethanol? No steps.",
    ],
)
def test_presentation_does_not_remove_sample_context(prompt: str) -> None:
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize("ending", [".", "?", "!", ",", ";", " and", " and then", ", then"])
@pytest.mark.parametrize("instruction", ["Show the steps.", "Explain it.", "Give me the working."])
def test_conversion_working_instruction(ending: str, instruction: str) -> None:
    question = f"Find the mass of 2 mol of H2O{ending} {instruction}"
    verified = _verified(question)
    reply = maybe_direct_chemistry_reply(verified, has_image_attachment=False, user_text=question)
    assert reply and "**Solution**" in reply and r"36\,\mathrm{g}" in reply


@pytest.mark.parametrize("predicate", ["would be", "will be", "should be", "could be"])
@pytest.mark.parametrize("ask", ["mass of 2 mol of H2O", "amount in moles of 36 g of water"])
def test_conversion_modal_predicates(predicate: str, ask: str) -> None:
    verified = _verified(f"What {predicate} the {ask}?")
    assert verified.result.answer_value == ("36 g" if ask.startswith("mass") else "2.0 mol")


@pytest.mark.parametrize(
    "tail",
    [
        "to 3 significant figures using a sample with dissolved salt.",
        "(to 3 significant figures with dissolved salt).",
        "(the sample contains ethanol, to 3 significant figures).",
        "and show the steps for a different compound.",
        "and show the steps and calculate its volume.",
        "in scientific notation using a sample with dissolved salt.",
        "in scientific notation and find its volume.",
        "and explain polarity in scientific notation.",
        "in scientific notation. Show the steps for the volume instead.",
        "to 2 decimal places and report the density.",
        ". Show the steps for the volume instead.",
        ". Show the working. The sample contains salt.",
    ],
)
def test_format_instruction_preserves_context(tail: str) -> None:
    assert extract_chemistry_intent(f"Find the mass of 2 mol of H2O {tail}") is None
