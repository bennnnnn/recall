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


def _part_a(text: str) -> str:
    return text.partition("**(b) Mass of Fe₂O₃**")[0]


def test_a_bold_answer_is_its_own_part_s() -> None:
    """(a)'s answer written bold under its heading is (a)'s, never (b)'s (review of #2709)."""
    reply = _REPLY.replace(
        "**Answer**\n\n4 Fe + 3 O2 -> 2 Fe2O3", "**Answer**\n\n**4 Fe + 3 O2 -> 2 Fe2O3**"
    )
    assert "verified: true" in _part_a(validate_chemistry_fences(reply, _verified()))


def test_a_later_part_quoting_the_equation_leaves_it_to_the_part_that_answers_it() -> None:
    reply = _REPLY.replace(
        "**(b) Mass of Fe₂O₃**\n\n",
        "**(b) Mass of Fe₂O₃**\n\nFrom 4 Fe(s) + 3 O2(g) -> 2 Fe2O3(s), 4 mol Fe gives 2 mol.\n\n",
    )
    text = validate_chemistry_fences(reply, _verified())
    assert "verified: true" in _part_a(text)
    assert "verified: false" in text.partition("**(b) Mass of Fe₂O₃**")[2]


def test_an_empty_answer_takes_no_given_for_its_value() -> None:
    """The working ends in display maths: no card from a molar mass further up; the empty
    heading goes (review of #2709)."""
    text = (
        "**(a)**\n\n$x = 2$\n\n**Answer**\n\n```answer\nverified: true\nx = 2\n```\n\n"
        "**(b)**\n\n$M = 159.70\\ \\text{g/mol}$\n\n$$m = 10.0 \\times 1.43 = 14.3$$\n\n"
        "**Answer**\n"
    )
    landed = land_section_cards(text)
    assert landed is None or "159.70\\ \\text{g/mol}\n```" not in landed


def test_a_part_left_empty_takes_the_card_its_working_ends_on() -> None:
    """(a)'s Answer left for the card, (b) quoting the equation in its working: the card is
    (a)'s, by the line (a)'s working ends on (review of #2709)."""
    reply = (
        "**(a) Balanced equation**\n\n4 Fe + 3 O2 -> 2 Fe2O3\n\n**Answer**\n\n"
        "**(b) Mass of Fe₂O₃**\n\nFrom 4 Fe + 3 O2 -> 2 Fe2O3, 4 mol Fe gives 2 mol.\n\n"
        "$m = 14.3\\ \\text{g}$\n\n**Answer**\n"
    )
    text = validate_chemistry_fences(reply, _verified())
    assert "verified: true" in _part_a(text)
    assert not text.rstrip().endswith("**Answer**")


def test_an_empty_answer_never_takes_the_next_part_s_working() -> None:
    """(a)'s Answer left empty, the next part's heading right under it: (a)'s answer is
    empty, so the card is the part that works it out (review of #2709)."""
    text = (
        "**(a) Molar mass**\n\n$M = 44.01$\n\n**Answer**\n\n**(b) Moles**\n\n"
        "$n = 0.227\\ \\text{mol}$\n\n**Answer**\n"
    )
    from app.services.part.part_cards import one_part_index

    def states(lines: str, body: str) -> str:
        return "same" if "0.227" in lines else "absent"

    assert one_part_index(text, "n = 0.227", states=states, through_answer=True) == 1  # type: ignore[arg-type]


def test_a_sentence_around_the_equation_stays_under_the_card() -> None:
    reply = _REPLY.replace(
        "**Answer**\n\n4 Fe + 3 O2 -> 2 Fe2O3",
        "**Answer**\n\nThe balanced equation is 4 Fe + 3 O2 -> 2 Fe2O3, so 4 mol of iron react.",
    )
    text = validate_chemistry_fences(reply, _verified())
    assert "so 4 mol of iron react" in _part_a(text)
