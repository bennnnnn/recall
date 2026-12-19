"""An answer record's sentence is its note, never its value (``worked_fields.answer_fields``).

500-turn chat test (2026-12-03): "What if R3 was 5 Ω?" got a card reading "$R_3$ is the load"
with the right 2.40 Ω as a loose line above it (aisha#35), and a check of "sin x = 1/2"
a card reading "$\\frac{7\\pi}{6}$ is the one that slipped" under the right π/6 and 5π/6
(leo#41).
"""

from __future__ import annotations

import pytest

from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.chat.worked.worked_solution import Answer, read_record
from app.modules.chat.worked.worked_stream import ReplyFilter


@pytest.mark.parametrize(
    ("line", "value", "unit", "note"),
    [
        # The value in the symbol's place, a sentence in the value's (aisha#35).
        ("answer: 2.40\\,\\Omega | $R_3$ is the load", "2.40\\,\\Omega", "", "$R_3$ is the load"),
        # A sentence in the unit's place (leo#41).
        (
            "answer: x = \\frac{\\pi}{6}, \\frac{5\\pi}{6}\\,\\mathrm{rad} | $\\frac{7\\pi}{6}$ is "
            "the one that slipped",
            "\\frac{\\pi}{6}, \\frac{5\\pi}{6}\\,\\mathrm{rad}",
            "",
            "$\\frac{7\\pi}{6}$ is the one that slipped",
        ),
        ("answer: | 2.4 | \\Omega | $R_3$ is the load", "2.4", "\\Omega", "$R_3$ is the load"),
        # Units in words and a direction stay what they are.
        ("answer: v | 72 | km per hour", "72", "km per hour", ""),
        ("answer: A | 25 | square units", "25", "square units", ""),
        ("answer: d | 45.3 | m | north of east", "45.3", "m", "north of east"),
        ("answer: \\theta | 48.6 | ^\\circ", "48.6", "^\\circ", ""),
        # A unit with what it measures: the unit's own reading keeps the unit.
        ("answer: l | 10 | cm slant height", "10", "cm", ""),
        # A unit in words in another language stays the unit (review of #2747).
        ("answer: v | 20 | metros por segundo", "20", "metros por segundo", ""),
        (
            "answer: c | 4186 | joules per kilogram per kelvin",
            "4186",
            "joules per kilogram per kelvin",
            "",
        ),
        # A dollar sign that is the unit is no maths set in words (review of #2747).
        ("answer: w | 18.375 | $ per hour", "18.375", "$ per hour", ""),
        # A value alone in the symbol's place keeps its unit and note where they are.
        ("answer: 5 | | m | east", "5", "m", "east"),
    ],
)
def test_an_answer_reads_its_sentence_as_its_note(
    line: str, value: str, unit: str, note: str
) -> None:
    record = read_record(line)
    assert isinstance(record, Answer)
    assert (record.value, record.unit, record.note) == (value, unit, note)


def test_a_long_sentence_never_costs_the_answer_its_value() -> None:
    """Review of #2747: a note past the record's 160 characters failed the record whole."""
    line = (
        "answer: 2.40\\,\\Omega | $R_3$ is the load on the circuit and takes the largest share "
        "of the current | | it is the one wired straight across the source, so it gets the full "
        "voltage of the cell"
    )
    record = read_record(line)
    assert isinstance(record, Answer)
    assert record.value == "2.40\\,\\Omega" and len(record.note) <= 160


def test_the_load_answer_lays_out_its_value() -> None:
    """aisha#35's part (b) as the stream lays it out: the value answers, the words follow."""
    block = (
        "required: R_{Th} | Thevenin resistance\n"
        "formula: Parallel resistance formula | R_{Th} = \\frac{R_1 R_2}{R_1 + R_2}\n"
        "substitution: R_{Th} = \\frac{4 \\times 6}{4 + 6}\nsubstitution: R_{Th} = 2.4\\,\\Omega\n"
        "answer: 2.40\\,\\Omega | $R_3$ is the load"
    )
    reply = ReplyFilter(StreamAccum(), WorkedLayout(law_heading=True))
    text = reply.feed(f"```worked\n{block}\n```\n") + reply.flush()
    answer = text.split("**Answer**", 1)[1]
    assert answer.strip().startswith("$2.40\\,\\Omega$")
    assert "```answer\nverified: false\n$R_3$ is the load" not in text


_DEPRESSION = (
    "required: \\Delta T_f | freezing point depression\n"
    "formula: Freezing point depression | \\Delta T_f = K_f m\n"
    "substitution: \\Delta T_f = 1.86 \\times 0.50\nsubstitution: \\Delta T_f = 0.93\\,°C\n"
)
_REMARK = "Sugar is not an electrolyte, so its van 't Hoff factor is $i = 1$."


@pytest.mark.parametrize(
    "answers",
    [
        f"answer: \\Delta T_f | 0.93 | °C\nanswer: | {_REMARK} | |",
        f"answer: | {_REMARK} | |\nanswer: \\Delta T_f | 0.93 | °C",
    ],
)
def test_a_sentence_beside_a_value_is_its_remark(answers: str) -> None:
    """Chemistry round, 2026-12-18 (3 runs of 3): the remark took the card and 0.93 °C was a
    loose line. Beside a value, a sentence answer is the value's note, as on its own line."""
    reply = ReplyFilter(StreamAccum(), WorkedLayout(law_heading=True))
    text = reply.feed(f"```worked\n{_DEPRESSION}{answers}\n```\n") + reply.flush()
    answer = text.split("**Answer**", 1)[1].strip()
    assert answer.startswith("$0.93\\,^\\circ\\mathrm{C}$")
    assert "```answer" not in text
    # Its own line after the value: never glued into the value's note.
    assert answer.endswith(f"\n\n{_REMARK}")


def test_a_sentence_alone_is_still_the_card() -> None:
    """A part answered in words alone keeps its sentence card."""
    reply = ReplyFilter(StreamAccum(), WorkedLayout(law_heading=True))
    block = f"{_DEPRESSION}answer: | The freezing point falls by $0.93$ °C below zero | |"
    text = reply.feed(f"```worked\n{block}\n```\n") + reply.flush()
    assert "```answer\nverified: false\nThe freezing point falls by $0.93$" in text


def _landed(block: str) -> str:
    from app.services.stem.answer_fence import land_answer_card

    reply = ReplyFilter(StreamAccum(), WorkedLayout(law_heading=True))
    text = reply.feed(f"```worked\n{block}\n```\n") + reply.flush()
    return land_answer_card(text, None, school=True).split("**Answer**", 1)[1].strip()


def test_a_remark_follows_the_card_and_never_takes_a_value_s_note() -> None:
    """Review: "north" stays on the card, the remark is a line under it (not "North; …")."""
    answer = _landed(
        f"{_DEPRESSION}answer: \\Delta T_f | 0.93 | °C | north\nanswer: | {_REMARK} | |"
    )
    assert answer == (
        "```answer\nverified: false\n$0.93\\,^\\circ\\mathrm{C}$ (north)\n```\n\n" + _REMARK
    )


def test_a_remark_between_values_follows_all_of_them() -> None:
    """Review: n, a remark, then m. Both values share the card, the remark after it."""
    block = (
        "required: n | moles\nformula: Moles | n = m / M\nsubstitution: n = 4.0 / 16.0\n"
        f"answer: n | 0.25 | mol\nanswer: | {_REMARK} | |\nanswer: m | 14.6 | g"
    )
    answer = _landed(block)
    card, after = answer.split("```\n\n", 1)
    assert "0.25" in card and "14.60" in card and after == _REMARK


def test_a_sentence_with_its_own_quantity_keeps_its_card_after_the_value_s() -> None:
    """Review: "Total distance walked is 60 m" is a second answer: its own card, and the
    displacement before it is carded too, never a loose line."""
    block = (
        "required: d | displacement\nformula: Displacement | d = \\sqrt{x^2 + y^2}\n"
        "substitution: d = 45.3\\,\\mathrm{m}\n"
        "answer: d | 45.3 | m | north\nanswer: | Total distance walked is 60 m | |"
    )
    answer = _landed(block)
    assert answer.startswith("```answer\nverified: false\n$45.30\\,\\mathrm{m}$ (north)\n```")
    assert answer.endswith("```answer\nverified: false\nTotal distance walked is $60$ m\n```")


def test_a_value_line_with_its_own_card_is_carded_once() -> None:
    """A card that holds the value above it is that value's card: no second one."""
    from app.services.stem.answer_fence import land_answer_card

    text = "Work.\n\n**Answer**\n\n$v = 3.00$\n\n```answer\nverified: false\nv = 3\n```\n"
    assert land_answer_card(text, None, school=True).count("```answer") == 1
