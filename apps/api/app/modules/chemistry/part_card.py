"""A chemistry card that answers one part of a reply in parts, under that part's heading.

"Balance Fe + O2 -> Fe2O3. Then how many grams of Fe2O3 form from 10.0 g of iron?" was solved
for the balance alone, and its card, the equation, sat under part (b)'s **Answer**, where the
mass was asked; the mass had no card (feature walkthrough B4, 2026-12-02). The card goes
under the part that states it, as physics' does (``services.part.part_cards``), and the
other parts get their own cards, without the check. A part states an equation card when
one of its equations has the card's species with the card's coefficients, however it is
written ("4 Fe + 3 O2 -> 2 Fe2O3", "$4\\text{Fe} + 3\\text{O}_2 \\rightarrow …$"); a value
card is stated as every subject's is (``stated_verdict``).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from app.modules.chemistry.formula_patterns import EQUATION_RE
from app.modules.chemistry.input_text import read_chemistry_text
from app.modules.chemistry.species import parse_reaction
from app.services.part.answer_cards import land_part_answer_cards
from app.services.part.part_cards import (
    land_one_part_card,
    land_section_cards,
    one_part_index,
    place_in_section,
    restated_value,
    without_empty_closing_answer,
)
from app.services.part.place import place_after_part
from app.services.stem.answer_check import Verdict, stated_verdict
from app.services.stem.answer_fence import answer_header_and_value

_LETTERS = "abcdefgh"
Reaction = tuple[frozenset[tuple[str, int]], frozenset[tuple[str, int]]]


# A state written after a species: Fe(s), O2(g), NaCl(aq).
_STATE = re.compile(r"\((?:s|l|g|aq)\)$")


def _species(label: str) -> str:
    """A species as the equation names it, its state left out: Fe(s) is Fe."""
    return _STATE.sub("", label)


def _reactions(text: str) -> list[Reaction]:
    """Each equation ``text`` writes, as its sides' species and coefficients."""
    found: list[Reaction] = []
    for written in EQUATION_RE.findall(read_chemistry_text(text)):
        reaction = parse_reaction(written)
        if reaction is None:
            continue
        found.append(
            (
                frozenset((_species(t.species.label), t.coefficient) for t in reaction.reactants),
                frozenset((_species(t.species.label), t.coefficient) for t in reaction.products),
            )
        )
    return found


def _card_reaction(body: str) -> Reaction | None:
    """The one equation a card states, or None for a value card."""
    _headers, value = answer_header_and_value(body)
    reactions = _reactions(value)
    return reactions[0] if len(reactions) == 1 else None


def _states(lines: str, body: str) -> Verdict:
    """How a part's lines relate to the card: the same equation, or the same value."""
    reaction = _card_reaction(body)
    if reaction is None:
        return stated_verdict(lines, body)
    return "same" if reaction in _reactions(lines) else "absent"


def _restates(body: str) -> Callable[[str], bool]:
    """Whether a line under the heading only writes the card's equation again."""
    reaction = _card_reaction(body)
    if reaction is None:
        return restated_value  # a value card: a line that only says a value again goes

    def restated(line: str) -> bool:
        # Only a line that is the equation alone; a sentence around it stays (review #2709).
        rest = EQUATION_RE.sub("", read_chemistry_text(line))
        return _reactions(line) == [reaction] and not rest.strip(" *$.:`")

    return restated


def in_its_part(prose: str, body: str, pictures: Sequence[str]) -> str | None:
    """``prose`` with the card ``body`` under the one part that states it, the other parts
    carded too, and ``pictures`` after that part's own section; None when the reply is not
    in parts or no one part states the card."""
    landed = land_one_part_card(
        prose,
        body,
        states=_states,
        restates=_restates(body),
        through_answer=True,
        keep_sections=True,
    )
    if landed is None:
        return None
    landed = land_part_answer_cards(landed) or land_section_cards(landed) or landed
    index = one_part_index(prose, body, states=_states, through_answer=True)
    for picture in pictures:
        placed = None
        if index is not None:
            # After its own part: by its letter, or, set out by request, by its section.
            lettered = (
                place_after_part(landed, _LETTERS[index], picture)
                if index < len(_LETTERS)
                else None
            )
            placed = lettered or place_in_section(landed, index, picture)
        landed = placed or f"{landed.rstrip()}\n\n{picture}"
    # A closing Answer no part carded says nothing (review of #2709).
    return without_empty_closing_answer(landed)
