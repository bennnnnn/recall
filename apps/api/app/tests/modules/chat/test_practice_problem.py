"""The problem a practice card is to be like, as the server names it (``practice_problem``)."""

from types import SimpleNamespace

import pytest

from app.modules.chat.practice_problem import practised_problem_note
from app.modules.chat.prompt_constants.conversation import (
    PRACTISED_CARD_NOTE,
    PRACTISED_PROBLEM_NOTE,
)

_OFFER = "Want to try a similar problem?"
_CARD = (
    '```quiz\n{"label": "Exercise 1", "question": "Convert 52 km to m.", "options": '
    '["52 m", "520 m", "5200 m", "52000 m"], "answer": 3, "explanation": "52 × 1000"}\n```\n'
)


def _rows(*pairs: tuple[str, str]) -> list[SimpleNamespace]:
    return [SimpleNamespace(role=role, content=content) for role, content in pairs]


@pytest.mark.parametrize(
    ("rows", "problem"),
    [
        # A worked answer that ended on the offer: the message it answered.
        (
            _rows(
                ("user", "convert 777777 m to cm"),
                ("assistant", f"```answer\n77777700 cm\n```\n\n{_OFFER}"),
            ),
            PRACTISED_PROBLEM_NOTE.format(problem="convert 777777 m to cm"),
        ),
        # A card the last reply set: "another one" is like the card, not the problem before it.
        (
            _rows(
                ("user", "convert 777777 m to cm"),
                ("assistant", f"```answer\n77777700 cm\n```\n\n{_OFFER}"),
                ("user", "yes"),
                ("assistant", f"Here's one to try.\n\n{_CARD}"),
            ),
            PRACTISED_CARD_NOTE.format(problem="Convert 52 km to m."),
        ),
        # The last reply worked no card (small talk, or an equation in plain steps after a
        # conversion's card): the server names nothing, never an older problem (review).
        (
            _rows(
                ("user", "solve 2x + 3 = 7"),
                ("assistant", "```worked\nx = 2\n```"),
                ("user", "cool"),
                ("assistant", "Glad it helped!"),
            ),
            None,
        ),
        (
            _rows(
                ("user", "convert 5 m to cm"),
                ("assistant", f"```answer\n500 cm\n```\n\n{_OFFER}"),
                ("user", "no thanks. solve 2x + 3 = 7"),
                ("assistant", "Take 3 from both sides: 2x = 4. Then **x = 2**."),
            ),
            None,
        ),
        # A follow-up's own words, read with what it continues (review of #2937).
        (
            _rows(
                ("user", "A ball is thrown up at 20 m/s. Find its max height."),
                ("assistant", f"```answer\nh = 20.4 m\n```\n\n{_OFFER}"),
                ("user", "what about 30 m/s?"),
                ("assistant", "```answer\nh = 45.9 m\n```"),
            ),
            PRACTISED_PROBLEM_NOTE.format(problem="what about 30 m/s?"),
        ),
        # No reply worked or set a problem: nothing to name.
        (_rows(("user", "hi"), ("assistant", "Hey! What's up?")), None),
        # A photo alone: the history shows the model what it held.
        (
            _rows(
                ("user", "[Image: /attachments/x/file]"),
                ("assistant", f"```answer\nx = 4\n```\n\n{_OFFER}"),
            ),
            None,
        ),
        # A captioned photo or a file: no path or page text in the note (review of #2937).
        (
            _rows(
                ("user", "solve this\n\n[Image: /attachments/x/file]"),
                ("assistant", f"```answer\nx = 4\n```\n\n{_OFFER}"),
            ),
            None,
        ),
        (
            _rows(
                ("user", "question 3 please\n[File: worksheet.pdf]\nQ3. 2x = 8"),
                ("assistant", f"```answer\nx = 4\n```\n\n{_OFFER}"),
            ),
            None,
        ),
    ],
    ids=[
        "offer",
        "card",
        "later chat",
        "plain steps after a card",
        "follow-up",
        "none",
        "photo",
        "captioned photo",
        "file",
    ],
)
def test_the_latest_problem_a_reply_worked_or_set(rows, problem):
    assert practised_problem_note(rows) == problem


def test_a_long_problem_is_cut_to_its_start():
    long = "A train " + "goes far " * 200
    rows = _rows(("user", long), ("assistant", f"```answer\n5 h\n```\n\n{_OFFER}"))
    named = practised_problem_note(rows)
    assert named == PRACTISED_PROBLEM_NOTE.format(problem=long[:600])
