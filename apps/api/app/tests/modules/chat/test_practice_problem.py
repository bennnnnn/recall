"""The problem a practice card is to be like, as the server names it (``practice_problem``)."""

from types import SimpleNamespace

import pytest

from app.modules.chat.practice_problem import practised_problem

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
            "convert 777777 m to cm",
        ),
        # A card the last reply set: "another one" is like the card, not the problem before it.
        (
            _rows(
                ("user", "convert 777777 m to cm"),
                ("assistant", f"```answer\n77777700 cm\n```\n\n{_OFFER}"),
                ("user", "yes"),
                ("assistant", f"Here's one to try.\n\n{_CARD}"),
            ),
            "Convert 52 km to m.",
        ),
        # Small talk after the problem: still the latest problem a reply worked.
        (
            _rows(
                ("user", "solve 2x + 3 = 7"),
                ("assistant", "```worked\nx = 2\n```"),
                ("user", "cool"),
                ("assistant", "Glad it helped!"),
            ),
            "solve 2x + 3 = 7",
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
    ],
    ids=["offer", "card", "later chat", "none", "photo"],
)
def test_the_latest_problem_a_reply_worked_or_set(rows, problem):
    assert practised_problem(rows) == problem


def test_a_long_problem_is_cut_to_its_start():
    long = "A train " + "goes far " * 200
    rows = _rows(("user", long), ("assistant", f"```answer\n5 h\n```\n\n{_OFFER}"))
    named = practised_problem(rows)
    assert named is not None
    assert long.startswith(named)
    assert len(named) == 600
