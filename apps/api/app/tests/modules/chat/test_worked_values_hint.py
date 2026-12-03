"""A message about the problem the last reply worked is told its values (``worked_values``)."""

from __future__ import annotations

import pytest

from app.modules.chat.prompt_constants.worked_values import worked_values_hint

_REPLY = (
    "**Given**  \n"
    "$m = 10\\,\\mathrm{kg}$  \n"
    "$\\theta = 30^\\circ$  \n"
    "$d = 5\\,\\mathrm{m}$  \n"
    "where $m$ = mass of the block, $\\theta$ = slope angle, $d$ = distance along the slope\n\n"
    "**Required**  \n$v$ (speed at the bottom)\n\n"
    "**Solution**\n\n**Substitution**  \n$v = \\sqrt{32.0}$\n\n"
    "**Answer**\n\n```answer\nverified: false\n5.66\\,\\mathrm{m/s}\n```\n"
)
_PRIOR = (("user", "A 10 kg block slides 5 m down a 30° slope ..."), ("assistant", _REPLY))


@pytest.mark.parametrize(
    "query",
    [
        "explain that",
        "I don't get why it works",
        "can you explain step 2 again?",
        "I'm in grade 9",
        "I'm in 9th grade",
        "explain the 2nd step",
    ],
)
def test_worked_values_hint_gives_the_replys_values_with_their_meanings(query: str) -> None:
    hint = worked_values_hint(query, _PRIOR)
    assert hint is not None
    assert "m = 10 kg (mass of the block)" in hint
    assert "d = 5 m (distance along the slope)" in hint
    assert "Its answers: 5.66 m/s." in hint


@pytest.mark.parametrize("query", ["what if the mass is 5 kg?", "and where g = 1.62?"])
def test_worked_values_hint_stays_out_of_a_message_with_a_value_of_its_own(query: str) -> None:
    assert worked_values_hint(query, _PRIOR) is None


def test_worked_values_hint_needs_a_worked_reply_last() -> None:
    assert worked_values_hint("explain that", (("assistant", "Hello! How can I help?"),)) is None
    assert worked_values_hint("explain that", (("assistant", _REPLY), ("user", "hi"))) is None
    no_given = _REPLY.split("**Required**")[1]
    assert worked_values_hint("explain that", (("assistant", no_given),)) is None


def test_worked_values_hint_keeps_a_converted_given_and_every_meaning_of_a_group() -> None:
    reply = (
        "**Given**  \n"
        "$v = 72\\,\\mathrm{km/h} = 72 \\times 1000/3600\\,\\mathrm{m/s} = 20\\,\\mathrm{m/s}$  \n"
        "$m_1 = 2\\,\\mathrm{kg}$  \n$m_2 = 3\\,\\mathrm{kg}$  \n$d = 5\\,\\mathrm{m}$  \n"
        "where $v$ = speed; $m_1$, $m_2$ = masses; $d$ = distance along the slope\n\n"
        "**Answer**\n\n```answer\nverified: false\n4\\,\\mathrm{s}\n```\n"
    )
    hint = worked_values_hint("explain that", (("assistant", reply),))
    assert hint is not None
    assert "v = 72 km/h = 20 m/s (speed)" in hint
    assert "m_1 = 2 kg (masses); m_2 = 3 kg (masses)" in hint
    assert "d = 5 m (distance along the slope)" in hint


def test_message_notes_put_the_values_before_the_say_it_again_note() -> None:
    from types import SimpleNamespace

    from app.modules.chat.message_notes import message_notes
    from app.modules.chat.prompt_constants.reply_missed import REPLY_MISSED_HINT

    user = SimpleNamespace(locale="en", custom_instructions=None, emoji_use="some")
    exchange = [SimpleNamespace(role=role, content=text) for role, text in _PRIOR]
    notes = message_notes("I don't get it", exchange, user)
    values = next(at for at, note in enumerate(notes) if note.startswith("Your last reply worked"))
    missed = next(at for at, note in enumerate(notes) if note.startswith(REPLY_MISSED_HINT))
    assert values < missed
    assert not any(
        n.startswith("Your last reply worked")
        for n in message_notes("what if it is 5 kg?", exchange, user)
    )


def test_worked_values_hint_keeps_a_fractions_braces() -> None:
    reply = _REPLY.replace("5.66\\,\\mathrm{m/s}", "x = \\frac{-3 \\pm \\sqrt{17}}{4}")
    hint = worked_values_hint("explain that", (("assistant", reply),))
    assert hint is not None and "x = \\frac{-3 \\pm \\sqrt{17}}{4}" in hint
