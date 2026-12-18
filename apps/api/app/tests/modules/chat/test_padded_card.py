"""A card that pads its working's rounding with zeros takes the server's digits at its places,
unchecked (``worked/padded_card.py``): a kicked ball's angle worked to "alpha = 14.9°" was carded
14.90° on Free and Pro alike, for the true 14.93° (live, 2026-12-18)."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.formal_cards import held_to_server
from app.modules.chat.worked.padded_card import padded_digits
from app.services.formal.answer import FormalValue
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER
from app.services.stem.rounding_rule import Precision

_ANGLE = 14.931417178137552
_USES = (25.0, 36.0, 0.8, 0.6)


@pytest.mark.parametrize(
    ("written", "server", "signed", "digits"),
    [
        ("14.90", [_ANGLE], False, "14.93"),
        ("14.90", [-_ANGLE], False, "14.93"),  # an angle below the horizontal, signed
        ("15.00", [15.2], False, "15.20"),
        ("2.40", [2.4], False, None),  # the zero is the server's too
        ("19.20", [19.2, 19.26], False, None),  # a constant's range spans two digits
        ("14.90", [14.96], False, None),  # 15.0, not the card's 14.9: a slip, not a pad
        ("-3.10", [3.14], True, None),  # a maths card's sign is its own
        ("14.9", [_ANGLE], False, None),  # no zero added
        ("15", [15.2], False, None),
    ],
)
def test_padded_digits(written: str, server: list[float], signed: bool, digits: str | None) -> None:
    assert padded_digits(written, server, signed=signed) == digits


def _angle(low: float = _ANGLE, high: float = _ANGLE) -> FormalValue:
    return FormalValue(
        part="f", symbol="phi", value=_ANGLE, unit="degree", low=low, high=high, uses=_USES
    )


def _reply(working: str, card: str) -> str:
    return (
        "**Given**\n$v_0 = 25\\,\\mathrm{m/s}$, $d = 36\\,\\mathrm{m}$, "
        "$\\sin 53° = 0.8$, $\\cos 53° = 0.6$\n\n"
        "**(f) Angle of velocity with the horizontal at impact**\n\n"
        f"$\\alpha = \\arctan(4/15)$\n{working}\n\n**Answer (f)**\n```answer\n{card}\n```\n"
    )


@pytest.mark.parametrize(
    "card",
    ["14.90^\\circ", "$14.90^\\circ$ (below the horizontal)"],
)
def test_a_padded_card_takes_the_server_s_digits_unchecked(card: str) -> None:
    text = held_to_server(_reply("$\\alpha = 14.9°$", card), [], "LINE", solved=[_angle()])
    assert f"```answer\n{UNCHECKED_ANSWER_MARKER}\n{card.replace('14.90', '14.93')}\n```" in text
    assert "LINE" not in text  # its working is not contradicted: no note above it


def test_a_padded_card_is_corrected_by_an_agreeing_reading_too() -> None:
    text = held_to_server(_reply("$\\alpha = 14.9°$", "14.90^\\circ"), [_angle()], "LINE")
    assert "14.93^\\circ" in text


def test_a_zero_the_working_wrote_is_kept() -> None:
    reply = _reply("$\\alpha = 14.90°$", "14.90^\\circ")
    assert "14.90^\\circ\n```" in held_to_server(reply, [], "LINE", solved=[_angle()])


def test_a_constant_range_that_spans_two_digits_changes_nothing() -> None:
    reply = _reply("$\\alpha = 14.9°$", "14.90^\\circ")
    held = held_to_server(reply, [], "LINE", solved=[_angle(low=14.91, high=14.95)])
    assert "14.90^\\circ\n```" in held


def test_a_precision_the_question_asked_is_kept() -> None:
    reply = _reply("$\\alpha = 14.9°$", "14.90^\\circ")
    held = held_to_server(reply, [], "LINE", Precision(places=2), solved=[_angle()])
    assert "14.90^\\circ\n```" in held


def test_a_reading_that_left_a_number_out_corrects_nothing() -> None:
    reply = _reply("$\\alpha = 14.9°$", "14.90^\\circ").replace("$d = 36\\,\\mathrm{m}$, ", "")
    assert "14.90^\\circ\n```" in held_to_server(reply, [], "LINE", solved=[_angle()])


@pytest.mark.parametrize(
    "card",
    [
        "14.90\\,\\text{deg below the horizontal}",  # Free's card (live, 2026-12-18)
        "14.90^\\circ \\text{ below the horizontal}",
    ],
)
def test_an_angle_s_direction_in_words_is_read_off_its_card(card: str) -> None:
    text = held_to_server(_reply("$\\alpha = 14.9°$", card), [], "LINE", solved=[_angle()])
    assert card.replace("14.90", "14.93") in text
