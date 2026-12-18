"""A question that writes its vectors as columns is answered in columns.

The owner's ball question (2026-11-25) gave its velocity as the column 5 over 2 and was
answered in î and ĵ. The turn reads the question's notation (``turn_reading.vector_notation``)
and tells the model to keep it (``WORKED_COLUMN_VECTORS_NOTE``); the layout writes a column's
unit beside it and rounds each entry by the card's rule.
"""

from __future__ import annotations

import time

import pytest

from app.core.config import Settings
from app.modules.chat.prompt_constants.worked import (
    WORKED_BLOCK_CONTRACT,
    WORKED_COLUMN_VECTORS_NOTE,
)
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.chat.worked.worked_stream import WorkedFilter
from app.modules.chat.worked.worked_turn import (
    with_worked_contract,
    without_worked_contract,
    worked_layout,
)
from app.modules.physics.reply_policy import PHYSICS_VECTORS, physics_prompt_hints
from app.modules.turn_reading.vector_notation import writes_column_vectors
from app.services.stem.column_vector import round_column
from app.services.stem.final_value import is_final_value
from app.tests.behavior.latex_check import latex_problems
from app.tests.modules.chat.test_verified_answer_card import _cards, _finalize

BALL = (
    "A ball of mass 500 g and velocity [ 5\n2] m/s bounces off a vertical wall. a) What is "
    "the impulse of the ball? b) The ball changes direction in 0.1 s. What is the force "
    "exerted by the wall on the ball?"
)

BALL_BLOCK = r"""```worked
language: en
given: m | 500 | g | mass of the ball | 0.5\,\mathrm{kg}
given: \vec{v}_i | \begin{pmatrix}5\\2\end{pmatrix} | m/s | velocity before the bounce
given: \vec{v}_f | \begin{pmatrix}-5\\2\end{pmatrix} | m/s | velocity after the bounce
given: \Delta t | 0.1 | s | time to change direction
required: \vec{I} | impulse of the ball
required: \vec{F} | force of the wall on the ball
part: a | Impulse of the ball
formula: Momentum | \vec{p} = m\vec{v}
substitution: \vec{p}_i = 0.5 \times \begin{pmatrix}5\\2\end{pmatrix} = \begin{pmatrix}2.5\\1\end{pmatrix}\,\mathrm{kg\,m/s}
substitution: \vec{p}_f = 0.5 \times \begin{pmatrix}-5\\2\end{pmatrix} = \begin{pmatrix}-2.5\\1\end{pmatrix}\,\mathrm{kg\,m/s}
formula: Impulse | \vec{I} = \vec{p}_f - \vec{p}_i
substitution: \vec{I} = \begin{pmatrix}-2.5\\1\end{pmatrix} - \begin{pmatrix}2.5\\1\end{pmatrix} = \begin{pmatrix}-5\\0\end{pmatrix}\,\mathrm{N\,s}
answer: \vec{I} | \begin{pmatrix}-5\\0\end{pmatrix} | N s
part: b | Force of the wall on the ball
formula: Average force | \vec{F} = \frac{\vec{I}}{\Delta t}
substitution: \vec{F} = \frac{1}{0.1}\begin{pmatrix}-5\\0\end{pmatrix} = \begin{pmatrix}-50.004\\12.3456\end{pmatrix}\,\mathrm{N}
answer: \vec{F} | \begin{pmatrix}-50.004\\12.3456\end{pmatrix} | N
```"""


@pytest.mark.parametrize(
    "message",
    [
        BALL,
        "A 2 kg cart moving with velocity [3; -1] m/s is struck.",
        "A force (4, -2)^T N acts for 3 s.",
        "A force [4, -2]ᵀ N acts for 3 s.",
        r"A velocity $\begin{pmatrix}5\\2\end{pmatrix}$ m/s.",
        r"A force $\begin{bmatrix} 4 \\ -2 \end{bmatrix}$ N acts for 3 s.",
        "Position ( 2\n -3 ) m at t = 0.",
        "a = ⎛ 3⎞\n⎝-1⎠",
        # A decimal comma, a bare decimal point and a fraction (review of #2594).
        "Uma bola tem velocidade [2,5; 3] m/s e bate numa parede.",
        "Une force [0,5; -2] N agit pendant 3 s.",
        "Скорость тела [ 2,5\n3] м/с.",
        "Topun hızı [2,5; -1] m/s.",
        "A velocity [.5; 2] m/s.",
        "A force [1/2; 3] N acts on the body.",
        "A puck moves with velocity [ 1/2\n-3] m/s.",
        # A vector's symbol makes the semicolon form a column without a unit.
        "Find |\\vec{a}| for \\vec{a} = [3; 4].",
        "momentum [2; 1] kg m/s",
        # Russian units, and SymPy's pretty print of a column (review round 2 of #2594).
        "Скорость тела [2; 3] м/с.",
        "⎡5⎤\n⎢ ⎥\n⎣2⎦",
    ],
)
def test_a_question_in_columns_is_read_as_columns(message: str) -> None:
    assert writes_column_vectors(message)


@pytest.mark.parametrize(
    "message",
    [
        "A ball of mass 0.5 kg and velocity (5i + 2j) m/s bounces off a wall.",
        "A 2 kg object's velocity changes from 3î + 4ĵ m/s to −2î + 6ĵ m/s.",
        "A ball hits a wall at 10 m/s at 30° to the normal.",
        "Find f on the interval [0, 5].",
        "The line through (2, 3) and (4, -1).",
        r"Find the determinant of $\begin{pmatrix}1 & 2\\3 & 4\end{pmatrix}$.",
        r"$\begin{vmatrix}3\\4\end{vmatrix}$",
        "See part (a)\nand part (b).",
        "What is 5 + 2?",
        # A closed interval with a semicolon, as French, Russian and Portuguese write one, or
        # with a time or a length after it: no vector unit, no vector symbol (review of #2594).
        "Étudier f(x) = x² − 3x sur [0 ; 5].",
        "Найдите наибольшее значение функции на отрезке [−1; 1].",
        "Quelle distance parcourt le mobile sur l'intervalle de temps [0 ; 5] s ?",
        "Calcule a integral de f no intervalo [0; 2].",
        "Find the average velocity of x(t) = t^2 over [0; 5] s.",
        "The rod lies along [0; 2] m of the axis.",
        # Review round 2 of #2594: no free unit parsing ("c" is no speed of light, a power is
        # never evaluated), a unit vector or a vector elsewhere in the message names no
        # interval, and a 2 by 2 matrix in tall brackets is no column.
        "A 2 kg cart moves on [0; 5] 9^999999999 m. Find its momentum.",
        "The particle stays in [0; 1] c for a while.",
        r"$\vec{v} = 3\vec{i} + 2\vec{j}$ sur l'intervalle [0 ; 5] s",
        r"\vec{i} = [1; 0] is a unit vector.",
        "Find the determinant of\n⎡1  2⎤\n⎣3  4⎦",
    ],
)
def test_other_notation_is_not_read_as_columns(message: str) -> None:
    assert not writes_column_vectors(message)


def test_a_question_in_columns_gets_the_note_and_loses_it_with_the_contract() -> None:
    layout = worked_layout(
        BALL,
        "physics",
        Settings(),
        answered=False,
        lightweight=False,
        several_requests=False,
    )
    assert layout is not None and layout.column_vectors
    prompt = [{"role": "user", "content": BALL}]
    with_contract = with_worked_contract(prompt, layout)
    contents = [message["content"] for message in with_contract]
    assert WORKED_BLOCK_CONTRACT in contents and WORKED_COLUMN_VECTORS_NOTE in contents
    assert with_contract[-1]["role"] == "user"
    assert without_worked_contract(with_contract) == prompt


def test_a_question_in_unit_vectors_gets_no_column_note() -> None:
    question = (
        "A 2 kg object's velocity changes from 3i + 4j m/s to -2i + 6j m/s. Find the impulse."
    )
    layout = worked_layout(
        question,
        "physics",
        Settings(),
        answered=False,
        lightweight=False,
        several_requests=False,
    )
    assert layout is not None and not layout.column_vectors
    contents = [
        m["content"] for m in with_worked_contract([{"role": "user", "content": "x"}], layout)
    ]
    assert WORKED_COLUMN_VECTORS_NOTE not in contents


def test_the_momentum_steps_are_said_only_where_nothing_checked_the_turn() -> None:
    """A verified impulse is copied as its solver wrote it: the hint to work it in steps sits
    beside the ```worked contract only (review round 2 of #2594)."""
    assert PHYSICS_VECTORS not in physics_prompt_hints(short=False)
    assert PHYSICS_VECTORS not in physics_prompt_hints(short=True)
    kwargs = {"lightweight": False, "several_requests": False}
    layout = worked_layout(BALL, "physics", Settings(), answered=False, **kwargs)
    assert layout is not None and PHYSICS_VECTORS in layout.subject_notes
    assert worked_layout(BALL, "physics", Settings(), answered=True, **kwargs) is None
    prompt = [{"role": "user", "content": BALL}]
    with_contract = with_worked_contract(prompt, layout)
    assert PHYSICS_VECTORS in [message["content"] for message in with_contract]
    assert without_worked_contract(with_contract) == prompt
    maths = worked_layout("Solve 2x + 5 = 17.", "math", Settings(), answered=False, **kwargs)
    assert maths is not None and maths.subject_notes == ()


@pytest.mark.wall_clock
def test_a_written_power_is_read_at_once() -> None:
    started = time.perf_counter()
    assert not writes_column_vectors("A cart moves on [0; 5] 9^999999999 m. Its momentum?")
    assert time.perf_counter() - started < 0.5


def _laid_out(block: str) -> str:
    worked = WorkedFilter(WorkedLayout(law_heading=True, column_vectors=True))
    worked.feed(block)
    worked.close()
    return worked.text


def test_a_column_keeps_its_unit_and_each_entry_is_rounded_on_its_card() -> None:
    text = _laid_out(BALL_BLOCK)
    # The given's unit is written after its column, never dropped as a value in symbols.
    assert r"$\vec{v}_i = \begin{pmatrix}5\\2\end{pmatrix}\,\mathrm{m/s}$" in text
    # Each part's card: the column with its unit, each entry by the card's rule.
    assert r"$\begin{pmatrix}-5\\0\end{pmatrix}\,\text{N s}$" in text
    assert r"$\begin{pmatrix}-50.00\\12.35\end{pmatrix}\,\mathrm{N}$" in text
    assert "\\hat{i}" not in text
    assert latex_problems(text) == []


@pytest.mark.asyncio
async def test_the_saved_reply_keeps_each_column_card(monkeypatch: pytest.MonkeyPatch) -> None:
    saved = await _finalize(monkeypatch, _laid_out(BALL_BLOCK), prompt=BALL)
    cards = _cards(saved)
    assert len(cards) == 2
    assert r"\begin{pmatrix}-5\\0\end{pmatrix}" in cards[0]
    assert r"\begin{pmatrix}-50.00\\12.35\end{pmatrix}" in cards[1]


# A part answering a column and a size, as the layout wrote it live (vector corpus, 2026-11-25).
MOMENTUM_LAID_OUT = (
    "**Given**  \n$m = 3\\,\\mathrm{kg}$  \n"
    "$\\vec{p} = \\begin{pmatrix}12\\\\-9\\end{pmatrix}\\,\\mathrm{kg\\,m/s}$\n\n"
    "**Required**  \n$\\vec{v}$ (velocity)  \n$v$ (speed)\n\n"
    "**Solution**\n\n**Momentum formula**  \n$\\vec{p} = m\\vec{v}$\n\n**Substitution**  \n"
    "$\\vec{v} = \\frac{1}{3}\\begin{pmatrix}12\\\\-9\\end{pmatrix}$  \n"
    "$\\vec{v} = \\begin{pmatrix}4\\\\-3\\end{pmatrix}\\ \\mathrm{m/s}$  \n"
    "$v = \\sqrt{4^2 + (-3)^2}$  \n$v = 5\\ \\mathrm{m/s}$\n\n**Answer**\n\n"
    "$\\begin{pmatrix}4\\\\-3\\end{pmatrix}\\,\\mathrm{m/s}$  \n$5\\,\\mathrm{m/s}$\n"
)


@pytest.mark.asyncio
async def test_a_column_beside_another_answer_is_on_the_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A column with a minus in it is one value, not working: it went above the card, which
    held the speed alone (vector corpus, 2026-11-25)."""
    asked = "A 3 kg body has momentum [ 12\n-9] kg m/s. Find its velocity and its speed."
    saved = await _finalize(monkeypatch, MOMENTUM_LAID_OUT, prompt=asked)
    cards = _cards(saved)
    assert len(cards) == 1
    assert r"\begin{pmatrix}4\\-3\end{pmatrix}" in cards[0]
    assert r"5\,\mathrm{m/s}" in cards[0]


# A product of a number and a column above the answer it reached (review of #2594).
PRODUCT_ABOVE = (
    "**Given**  \n$m = 0.5\\,\\mathrm{kg}$\n\n**Required**  \n$\\vec{p}_f$ (momentum after)\n\n"
    "**Solution**\n\n**Momentum formula**  \n$\\vec{p} = m\\vec{v}$\n\n**Answer**\n\n"
    "$0.5\\begin{pmatrix}-5\\\\2\\end{pmatrix}$  \n"
    "$\\begin{pmatrix}-2.5\\\\1\\end{pmatrix}\\,\\mathrm{kg\\,m/s}$\n"
)


@pytest.mark.parametrize(
    "line",
    [
        r"0.5\begin{pmatrix}-5\\2\end{pmatrix}",
        r"\frac{1}{3}\begin{pmatrix}12\\-9\end{pmatrix}",
        r"(0.5)\begin{pmatrix}5\\2\end{pmatrix}",
        r"0.5 \, \begin{pmatrix}5\\2\end{pmatrix}",
        r"0.5\left(\begin{matrix}-5\\2\end{matrix}\right)",
        r"0.5(\begin{pmatrix}-5\\2\end{pmatrix})",
    ],
)
def test_a_number_times_a_column_is_working(line: str) -> None:
    assert not is_final_value(line)
    assert is_final_value(r"\begin{pmatrix}-2.5\\1\end{pmatrix}\,\mathrm{kg\,m/s}")


@pytest.mark.asyncio
async def test_the_card_never_takes_the_product_above_it(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = "A 500 g ball bounces back with velocity [ -5\n2] m/s. Find its momentum."
    cards = _cards(await _finalize(monkeypatch, PRODUCT_ABOVE, prompt=asked))
    assert len(cards) == 1
    assert r"\begin{pmatrix}-2.5\\1\end{pmatrix}" in cards[0]
    assert "0.5" not in cards[0]


@pytest.mark.parametrize(
    ("tex", "shown"),
    [
        (r"\begin{pmatrix}2.456\\-1\end{pmatrix}", r"\begin{pmatrix}2.46\\-1\end{pmatrix}"),
        (
            r"\begin{bmatrix} -50.0 \\ 12.3 \\ \end{bmatrix}",
            r"\begin{bmatrix}-50\\12.30\end{bmatrix}",
        ),
        (r"\begin{pmatrix}a\\2\end{pmatrix}", None),
        (r"\begin{pmatrix}1 & 2\\3 & 4\end{pmatrix}", None),
        (r"\begin{pmatrix}5\end{pmatrix}", None),
        ("2.5", None),
    ],
)
def test_round_column(tex: str, shown: str | None) -> None:
    from app.services.stem.rounding_rule import number_latex

    assert round_column(tex, number_latex) == shown


@pytest.mark.parametrize(
    ("text", "states"),
    [
        # A unit ending on "°" or "%" is a quantity too (physics round, 2026-12-18: a ray "at
        # 30° to the normal" stated nothing, and its refraction got no working).
        ("A ray hits the water surface at 30° to the normal. Angle in the air?", True),
        ("meets at 30°.", True),
        ("Тело массой 5 кг движется со скоростью 3 м/с.", True),
        ("የነዋሪዎች ብዛት ከ80 ወደ 100 ጨመረ።", True),
        ("5 किलो का पिंड 3 मी/से से चलता है।", True),
        ("20°C", True),
        # A bare percent is an answer, not a problem: "100%" as a yes to a practice offer.
        ("yes 100%", False),
        ("50%off", False),
        ("How fast is sound at 20°c?", True),
        ("Сколько атомов в молекуле Н2О?", False),
        ("I got 85% on the quiz", False),
        ("36 cm", True),
        ("at 10am", False),
        ("CH3CH2OH", False),
        ("grade 11", False),
    ],
)
def test_states_a_quantity(text: str, states: bool) -> None:
    from app.modules.chat.worked.worked_turn import states_a_quantity

    assert states_a_quantity(text) is states
