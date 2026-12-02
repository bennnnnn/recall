"""A chemistry card that answers one part of a reply in parts lands under that part, and the
other parts get their own cards (feature walkthrough B4, 2026-12-02: the balanced equation sat
under part (b)'s heading and the grams part (b) asked had no card)."""

from __future__ import annotations

from app.modules.chemistry.block import build_verified_chemistry
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.fence import validate_chemistry_fences
from app.services.part.part_cards import land_section_cards

_QUESTION = "Balance Fe + O2 -> Fe2O3. Then how many grams of Fe2O3 form from 10.0 g of iron?"
# The model's reply as it came, set out by request, its last Answer left for the card.
_REPLY = (
    "**Solution**\n\n**(a) Balanced equation**\n\n"
    "Fe: left $4(1) = 4$; right $2(2) = 4$\n\nO: left $3(2) = 6$; right $2(3) = 6$\n\n"
    "**Answer**\n\n4 Fe + 3 O2 -> 2 Fe2O3\n\n**(b) Mass of Fe₂O₃**\n\n"
    "$M_{\\text{Fe}_2\\text{O}_3} = 159.70\\ \\text{g/mol}$\n\n"
    "$m_{\\text{Fe}_2\\text{O}_3} = 10.0 \\times \\frac{1}{55.85} \\times \\frac{2}{4} "
    "\\times 159.70$\n\n$m_{\\text{Fe}_2\\text{O}_3} = 14.3\\ \\text{g}$\n\n**Answer**\n\n"
)


def _verified() -> object:
    intent = extract_chemistry_intent(_QUESTION)
    assert intent is not None
    return build_verified_chemistry(intent)


def test_the_equation_card_lands_under_its_own_part_and_the_mass_gets_a_card() -> None:
    text = validate_chemistry_fences(_REPLY, _verified())
    part_a, _, part_b = text.partition("**(b) Mass of Fe₂O₃**")
    # Part (a): the server's card in place of the model's plain line, then its tally.
    assert "verified: true\nnotation: chemistry\n4 Fe + 3 O₂ → 2 Fe₂O₃" in part_a
    assert "4 Fe + 3 O2 -> 2 Fe2O3" not in part_a
    assert part_a.index("```answer") < part_a.index("```chem_scene")
    # Part (b): the mass it worked out, in its own card, without the check.
    assert "verified: false\nm_{\\text{Fe}_2\\text{O}_3} = 14.3\\ \\text{g}" in part_b
    assert "notation: chemistry" not in part_b


def test_a_reply_not_in_parts_keeps_one_card_under_its_answer() -> None:
    reply = "Fe: left 4, right 4. O: left 6, right 6.\n\n**Answer**\n\n"
    text = validate_chemistry_fences(reply, _verified())
    assert text.count("```answer") == 1
    assert "**Answer**\n\n```answer\nverified: true" in text


def test_sections_already_carded_gain_nothing() -> None:
    carded = (
        "$x = 2$\n\n**Answer**\n\n```answer\nverified: false\nx = 2\n```\n\n**(b)**\n\n"
        "$y = 3$\n\n**Answer**\n\n```answer\nverified: false\ny = 3\n```"
    )
    assert land_section_cards(carded) is None


def test_an_empty_section_answer_takes_the_value_its_working_ends_on() -> None:
    text = (
        "**(a)**\n\n$x = 2$\n\n**Answer**\n\n```answer\nverified: true\nx = 2\n```\n\n"
        "**(b)**\n\n$y = 3 + 4$\n\n$y = 7\\,\\mathrm{g}$\n\n**Answer**\n"
    )
    landed = land_section_cards(text)
    assert landed is not None
    assert landed.endswith("**Answer**\n\n```answer\nverified: false\ny = 7\\,\\mathrm{g}\n```")
