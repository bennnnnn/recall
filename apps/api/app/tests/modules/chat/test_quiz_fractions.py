"""A right practice card on fractions stands; a wrong one still goes (``quiz_hold``).

STEM round, 2026-12-06 (persona ravi): "teach me fractions" gave a lesson whose "Your turn" was
empty on everyday-chat (n77) and smart-chat (n103), and "ok give me one" (n78), "another one pls"
(n79) and "give me one" (n104) got only "I left out a practice question here because its
answer didn't check out." The card's working wrote its answer as a fraction ("so 3/8",
"$\\frac{4}{6}$"), read as the numbers 3 and 8, so no working reached the key and the card
went. A mixed number ("1 3/4") read as 13/4, so a card on 7/4 had no right option. Persona
lena's practice after a system with y = 7/2 (n6, n7) went the same way. The lesson cards the
same runs showed on other topics (``quiz_fixtures/lesson_cards.json``) stand as before.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.modules.chat.quiz_check import server_verdicts
from app.modules.chat.quiz_hold import LEFT_OUT, held_cards, judged
from app.modules.chat.quiz_values import Verdict, reached_option, read_value, verdict
from app.modules.chat.quiz_working import unlettered
from app.modules.chat.worked.tex_arithmetic import evaluate, improper, plain_arithmetic
from app.modules.chat.worked.working_check import wrong_steps

_LESSON_CARDS = json.loads(
    (Path(__file__).parent / "quiz_fixtures" / "lesson_cards.json").read_text(encoding="utf-8")
)


def _card(question: str, options: list[str], answer: int, explanation: str) -> dict[str, Any]:
    return {
        "label": "Exercise 1",
        "question": question,
        "options": options,
        "answer": answer,
        "explanation": explanation,
    }


# Lesson 1 of "teach me fractions" (ravi n77, n103) and its "give me one" cards, each right.
_RIGHT = [
    _card(
        "A chocolate bar has 10 equal pieces. You eat 4 of them. What fraction of the bar did "
        "you eat?",
        ["4/10", "6/10", "10/4", "4/6"],
        0,
        "The whole has 10 equal pieces, so the denominator is 10. You ate 4, so the numerator "
        "is 4. The fraction is 4/10.",
    ),
    _card(
        "A pizza is cut into 6 equal slices and you eat 2. What fraction is left?",
        ["$\\frac{4}{6}$", "$\\frac{2}{6}$", "$\\frac{6}{4}$", "$\\frac{2}{4}$"],
        0,
        "There are 6 equal slices. You ate 2, so $6 - 2 = 4$ are left. The fraction left is "
        "$\\frac{4}{6}$.",
    ),
    _card(
        "A pizza is cut into 8 equal slices and you eat 3. What fraction did you eat?",
        ["3/8", "5/8", "8/3", "3/5"],
        0,
        "8 equal slices, 3 eaten, so 3/8.",
    ),
    _card(
        "What is $\\frac{1}{4} + \\frac{2}{4}$?",
        ["$\\frac{3}{4}$", "$\\frac{3}{8}$", "$\\frac{2}{4}$", "$\\frac{1}{8}$"],
        0,
        "The denominators match, so add the numerators: $1 + 2 = 3$, giving $\\frac{3}{4}$.",
    ),
    _card(
        "Write 7/4 as a mixed number.",
        ["1 3/4", "1 1/4", "2 3/4", "3/4"],
        0,
        "4 goes into 7 once with 3 left over, so 7/4 = 1 3/4.",
    ),
    _card(
        "What is $\\frac{2}{3} + \\frac{3}{4}$? Write it as a mixed number.",
        ["$1\\frac{5}{12}$", "$1\\frac{1}{12}$", "$\\frac{5}{7}$", "$1\\frac{7}{12}$"],
        0,
        "$\\frac{2}{3} = \\frac{8}{12}$ and $\\frac{3}{4} = \\frac{9}{12}$, so the sum is "
        "$\\frac{17}{12} = 1\\frac{5}{12}$.",
    ),
    _card(
        "What is 3/4 as a percent?",
        ["75%", "34%", "43%", "80%"],
        0,
        "3/4 = 0.75, and 0.75 × 100 = 75%.",
    ),
    _card(
        "A class has 12 boys and 18 girls. What is the ratio of boys to girls in simplest form?",
        ["2:3", "3:2", "12:18", "1:2"],
        0,
        "Divide both by 6: 12:18 is 2:3.",
    ),
    _card(
        "A bag holds 3 red and 5 blue marbles. What is the probability of drawing a red one?",
        ["$\\frac{3}{8}$", "$\\frac{5}{8}$", "$\\frac{3}{5}$", "$\\frac{1}{3}$"],
        0,
        "There are $3 + 5 = 8$ marbles and 3 are red, so $P(\\text{red}) = \\frac{3}{8}$.",
    ),
    # lena n6, n7: the practice after "Solve the system: 3x + 2y = 16 and 5x - 4y = 1."
    _card(
        "Solve the system: 2x + 2y = 13 and x - 2y = 2.",
        [
            "$x = 5, y = \\frac{3}{2}$",
            "$x = 3, y = \\frac{7}{2}$",
            "$x = 5, y = \\frac{7}{2}$",
            "$x = 2, y = 5$",
        ],
        0,
        "Add the equations: $3x = 15$, so $x = 5$. Then $2y = 5 - 2 = 3$, so $y = \\frac{3}{2}$.",
    ),
]

# The same cards keyed wrong, or worked with a wrong step: each still goes.
_WRONG = [
    _card(
        "A pizza is cut into 8 equal slices and you eat 3. What fraction did you eat?",
        ["5/8", "3/8", "8/3", "3/5"],
        0,
        "8 equal slices, 3 eaten, so 3/8.",
    ),
    _card(
        "Write 19/12 as a mixed number.",
        ["1 5/12", "1 7/12", "2 5/12", "7/12"],
        0,
        "19/12 = 1 5/12.",
    ),
    _card(
        "Write 19/12 as a mixed number.",
        ["$1\\frac{5}{12}$", "$1\\frac{7}{12}$", "$2\\frac{5}{12}$", "$\\frac{7}{12}$"],
        0,
        "$\\frac{19}{12} = 1\\frac{5}{12}$",
    ),
    _card(
        "What is 1/4 + 2/4?",
        ["3/8", "3/4", "2/4", "1/2"],
        0,
        "Add tops and bottoms: 1/4 + 2/4 = 3/8.",
    ),
    _card(
        "What is 2/3 + 3/4? Write it as a mixed number.",
        ["1 5/12", "1 1/12", "5/7", "1 7/12"],
        3,
        "2/3 = 8/12 and 3/4 = 9/12, so 8/12 + 9/12 = 17/12 = 1 7/12.",
    ),
    _card(
        "Solve the system: 2x + 4y = 13 and 3x - 2y = 6.",
        [
            "$x = \\frac{25}{8}, y = \\frac{39}{16}$",
            "$x = 3, y = \\frac{7}{4}$",
            "$x = \\frac{25}{8}, y = \\frac{7}{4}$",
            "$x = 2, y = \\frac{9}{4}$",
        ],
        0,
        "Multiply the second equation by 2: $6x - 4y = 12$. Add: $8x = 25$, so "
        "$x = \\frac{25}{8}$. Then $4y = 13 - \\frac{25}{4} = \\frac{27}{4}$, so "
        "$y = \\frac{27}{16}$.",
    ),
]


@pytest.mark.parametrize("card", _RIGHT, ids=lambda card: str(card["question"])[:40])
def test_a_right_fraction_card_stands(card: dict[str, Any]) -> None:
    assert judged(card, None) == card


@pytest.mark.parametrize("card", _WRONG, ids=lambda card: str(card["question"])[:40])
def test_a_wrong_fraction_card_still_goes(card: dict[str, Any]) -> None:
    assert judged(card, None) is None


@pytest.mark.parametrize(
    "entry", _LESSON_CARDS, ids=lambda entry: f"{entry['turn']}-{entry['card']['question'][:24]}"
)
def test_the_lesson_cards_of_the_live_runs_stand(entry: dict[str, Any]) -> None:
    card = unlettered(entry["card"])
    assert judged(card, None) == card


def test_a_quadratic_card_with_a_negative_fraction_root_stands() -> None:
    # chat-r2 kebede#51: kept live only by the server's word; its own working reaches it.
    card = _card(
        "Solve the quadratic equation: $3x^2 - 4x - 4 = 0$ using the quadratic formula.",
        [
            "$x = 2 \\text{ or } x = \\frac{2}{3}$",
            "$x = -2 \\text{ or } x = \\frac{2}{3}$",
            "$x = -2 \\text{ or } x = -\\frac{2}{3}$",
            "$x = 2 \\text{ or } x = -\\frac{2}{3}$",
        ],
        3,
        "This simplifies to $x = \\frac{4 \\pm 8}{6}$. The two solutions are "
        "$x = \\frac{12}{6} = 2$ and $x = \\frac{-4}{6} = -\\frac{2}{3}$.",
    )
    assert judged(card, None) == card


_LESSON = """Fractions help you describe parts of a whole, like splitting a pizza.

### Lesson 1: What a Fraction Means

### 1. The core idea

A fraction shows part of a whole: $\\frac{3}{4}$ means 4 equal parts, and you have 3.

### Your turn

```quiz
{card}
```

Once you get this, we'll move to equivalent fractions."""


@pytest.mark.parametrize("card", _RIGHT[:3], ids=["prose", "tex", "short"])
def test_the_fraction_lessons_your_turn_keeps_its_card(card: dict[str, Any]) -> None:
    # ravi n77 and n103, "teach me fractions": the card stood nowhere.
    held = held_cards(_LESSON.replace("{card}", json.dumps(card)), [None])
    assert "```quiz" in held
    assert LEFT_OUT["en"] not in held


def test_a_mixed_number_is_read_as_one_value() -> None:
    assert read_value("1 3/4").numbers == (1.75,)  # type: ignore[union-attr]
    assert read_value("$2\\frac{1}{2}$").numbers == (2.5,)  # type: ignore[union-attr]
    assert read_value("-1 1/2").numbers == (-1.5,)  # type: ignore[union-attr]
    assert verdict("7/4", ["1 3/4", "1 1/4", "2 3/4", "3/4"]) == Verdict(0)


def test_working_that_writes_a_fraction_reaches_its_option() -> None:
    options = ["3/8", "5/8", "8/3", "3/5"]
    assert reached_option("8 equal slices, 3 eaten, so 3/8.", options) == 0
    assert reached_option("so you ate $\\frac{5}{8}$ of it", options) == 1


def test_a_plain_mixed_number_is_no_run_together_number() -> None:
    # "19/12 = 1 7/12" was a wrong step: 1 7/12 read as 17/12.
    assert plain_arithmetic("1 7/12") is None
    assert wrong_steps("So $19/12 = 1 7/12$ and that is the answer.", "") == []
    # A thousands group before a division is still one number: 12 500/25 is 500.
    plain = plain_arithmetic("12 500/25")
    assert plain is not None and evaluate(plain) == 500


async def test_the_server_confirms_a_fraction_card() -> None:
    from app.core.config import get_settings

    settings = get_settings().model_copy(update={"quiz_check_wait_seconds": 30.0})
    right = _card("What is 1/4 + 2/4?", ["3/4", "3/8", "2/4", "1/8"], 0, "1 + 2 = 3, so 3/4.")
    wrong = {**right, "answer": 1}
    [confirmed, refused] = await server_verdicts([right, wrong], settings, confirm_keys=True)
    assert confirmed == Verdict(0) and judged(right, confirmed) == right
    assert refused == Verdict(0) and judged(wrong, refused) is not None
    assert judged(wrong, refused)["answer"] == 0  # type: ignore[index]


# Review of #2895: a fraction the working only adds is no answer it reaches; a mixed number
# ending a sentence is one value; a line ending in a number and the next starting with a
# fraction stay two lines; a power's digit before a fraction is no mixed number.
_SUM = _card(
    "What is 1/2 + 1/4?",
    ["1/2", "3/4", "1/4", "2/6"],
    1,
    "1/2 + 1/4 = 2/4 + 1/4 = 3/4",
)
_WHOLE_AND = _card(
    "What is 1 + 3/4?",
    ["3/4", "1 3/4", "1 1/4", "3/7"],
    1,
    "Write the whole beside the fraction: 1 + 3/4 = 1 3/4.",
)


@pytest.mark.parametrize("card", [_SUM, _WHOLE_AND], ids=["sum", "whole-and"])
def test_only_the_value_the_working_comes_to_is_its_answer(card: dict[str, Any]) -> None:
    assert judged(card, None) == card
    for key in range(len(card["options"])):
        if key != card["answer"]:
            assert judged({**card, "answer": key}, None) is None


def test_a_line_of_working_ending_on_a_number_stays_its_own() -> None:
    card = _card(
        "A triangle has base 4 cm and height 1 cm. What is its area in cm²?",
        ["2", "4", "8", "1"],
        0,
        "Area = 2 + 2 = 4\n1/2 × 4 = 2",
    )
    assert judged(card, None) == card


def test_only_a_mixed_number_is_read_as_one() -> None:
    assert improper("x^2\\frac{1}{2}") == "x^2\\frac{1}{2}"
    assert improper("2\\frac{5}{4}") == "2\\frac{5}{4}"
    assert improper("so it makes 1 3/4.") == "so it makes \\frac{7}{4}."
    assert improper("4\n1/2") == "4\n1/2"


def test_a_system_substituted_back_keeps_its_card() -> None:
    # Review of #2895: "x - y = 3" gives y no value; "so y = 2" does.
    card = _card(
        "Solve the system: x + y = 7 and x - y = 3.",
        ["x = 5, y = 2", "x = 6, y = 1", "x = 9, y = 3", "x = 8, y = -1"],
        0,
        "Subtracting gives 2y = 4, so y = 2. Substituting into x - y = 3 gives x = 5. "
        "Check: x + y = 7.",
    )
    assert judged(card, None) == card
    assert judged({**card, "answer": 2}, None) is None


# Review of #2895, round 3: a step's value is no answer, and a name is given the value right
# after it.
_STEP = _card(
    "Solve x/2 + 1 = 7/4.",
    ["3/2", "3/4", "7/2", "1/2"],
    0,
    "Subtract 1: x/2 = 3/4, so x = 3/2.",
)
_CHAIN = _card(
    "What is 1/2 × 3/4 + 1/8?",
    ["1/2", "3/8", "1/8", "5/8"],
    0,
    "1/2 × 3/4 = 3/8, then 3/8 + 1/8 = 1/2",
)
_SUBSTITUTED = _card(
    "Solve the system: x + y = 7 and x - y = 3.",
    ["x = 5, y = 2", "x = 6, y = 1", "x = 4, y = 3", "x = 7, y = 2"],
    0,
    "Adding gives 2x = 10, so x = 5. Substitute x = 5 into the first equation: 5 + y = 7, "
    "so y = 2.",
)


@pytest.mark.parametrize("card", [_STEP, _CHAIN, _SUBSTITUTED], ids=["step", "chain", "subst"])
def test_the_value_the_working_ends_on_is_its_answer(card: dict[str, Any]) -> None:
    assert judged(card, None) == card
    for key in range(1, len(card["options"])):
        assert judged({**card, "answer": key}, None) is None
