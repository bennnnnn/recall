"""A server-written answer ends on its offer of a similar problem; a yes to it asks for one."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chat.practice_offer import (
    OFFERS,
    ends_on_practice_offer,
    offer_practice,
    practises,
    taken_offer,
    with_practice_offer,
)
from app.modules.chat.turn_decision import TurnDecision

_ANSWER = "**Answer**\n\n```answer\nverified: true\n24\\,\\mathrm{J}\n```"


def _read(follow: str, subject: str = "physics") -> TurnDecision:
    return TurnDecision(live=False, subject=subject, follow=follow)


def _row(role: str, content: str) -> Any:
    return SimpleNamespace(role=role, content=content)


def _state(text: str, *, instant: str | None, verified: object | None, line: str = "KE?") -> Any:
    ctx = SimpleNamespace(
        instant_reply=instant,
        verified_subject=verified,
        user=SimpleNamespace(locale="en"),
        user_message_content=line,
    )
    return SimpleNamespace(ctx=ctx, text=text, cut_off=False, user_stopped=False)


def test_offer_ends_a_server_answer_once() -> None:
    once = with_practice_offer(_ANSWER, "en")
    assert once.rstrip().endswith(OFFERS["en"])
    assert with_practice_offer(once, "en") == once


@pytest.mark.parametrize("language", sorted(OFFERS))
def test_offer_read_back_in_every_language(language: str) -> None:
    assert ends_on_practice_offer(with_practice_offer(_ANSWER, language))


def test_offer_pass_only_on_a_verified_server_reply() -> None:
    server = _state(_ANSWER, instant=_ANSWER, verified=object())
    assert offer_practice(server).rstrip().endswith(OFFERS["en"])
    modelled = _state(_ANSWER, instant=None, verified=object())
    assert offer_practice(modelled) == _ANSWER
    # The time in Tokyo, a settings line: an instant reply no solve wrote.
    other = _state("It is 9:00 in Tokyo.", instant="It is 9:00 in Tokyo.", verified=None)
    assert offer_practice(other) == "It is 9:00 in Tokyo."


def test_offer_pass_in_the_message_language() -> None:
    line = "¿Por qué la pelota que lanzamos ayer en el parque cayó tan rápido al suelo?"
    state = _state(_ANSWER, instant=_ANSWER, verified=object(), line=line)
    assert offer_practice(state).rstrip().endswith(OFFERS["es"])


def test_yes_to_the_offer_is_practice() -> None:
    recent = [_row("user", "KE?"), _row("assistant", with_practice_offer(_ANSWER, "en"))]
    taken = taken_offer(_read("accept"), recent)
    assert taken is not None and taken.follow == "practice"


def test_yes_to_another_offer_stays_accept() -> None:
    recent = [_row("assistant", f"{_ANSWER}\n\nWant me to draw the graph?")]
    taken = taken_offer(_read("accept"), recent)
    assert taken is not None and taken.follow == "accept"
    # Only the last reply's own last line: an offer further up was answered already.
    earlier = with_practice_offer(_ANSWER, "en")
    recent = [_row("assistant", earlier), _row("user", "no"), _row("assistant", "No worries.")]
    taken = taken_offer(_read("accept"), recent)
    assert taken is not None and taken.follow == "accept"


@pytest.mark.parametrize(
    ("follow", "subject", "expected"),
    [
        ("practice", "physics", True),
        ("practice", "maths", True),
        ("practice", "chemistry", True),
        ("practice", "everyday", False),
        ("change", "physics", False),
    ],
)
def test_practises_is_a_school_subject_s(follow: str, subject: str, expected: bool) -> None:
    assert practises(_read(follow, subject)) is expected
