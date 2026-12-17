"""STEM audit questions at the production turn boundary."""

import re
from dataclasses import replace

import pytest

from app.modules.chat.turn_prep.clauses import request_clauses
from app.modules.chat.turn_prep.intents import plan_turn
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case, saved_reply

_ALGEBRA = "Solve 2x + 3 = 11."
_SPEED = "A car travels 100 m in 5 s. Find its speed."
_CHEMISTRY = "Balance Fe + O2 -> Fe2O3."


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (f"{_ALGEBRA} {_CHEMISTRY}", (r"x\s*=\s*4", r"Fe")),
        ("Solve 2x+3=11. Then balance H2 + O2 -> H2O.", (r"x\s*=\s*4", r"2 H₂.*2 H₂O")),
        (f"{_ALGEBRA} {_SPEED}", (r"x\s*=\s*4", r"20\s*\\,")),
        (f"{_SPEED} {_ALGEBRA}", (r"20\s*\\,", r"x\s*=\s*4")),
        ("Solve (a) 2x + 3 = 11 and (b) 3y − 5 = 10.", (r"x\s*=\s*4", r"y\s*=\s*5")),
        ("Solve (a) .5x = 1 and (b) .2y = 1.", (r"x\s*=\s*2", r"y\s*=\s*5")),
    ],
)
async def test_verified_replies_cover_each_task_in_order(
    question: str, expected: tuple[str, str]
) -> None:
    route = await route_case(Case("audit-parts", "multi-intent", question, Expect(), "Both parts."))
    cards = re.findall(r"```answer[^\n]*\n(.*?)```", route.instant_text, re.S)
    assert len(cards) == 2, (
        f"{request_clauses(question)!r}\n{plan_turn(question)!r}\n{route.summary()}"
    )
    assert all(re.search(pattern, card) for pattern, card in zip(expected, cards, strict=True)), (
        cards
    )


@pytest.mark.parametrize("perimeter_first", [True, False])
async def test_rectangle_measures_follow_the_part_order(perimeter_first: bool) -> None:
    measures = ("perimeter", "area") if perimeter_first else ("area", "perimeter")
    question = (
        f"A rectangle is 8 cm long and 3 cm wide. Find (a) {measures[0]} and (b) {measures[1]}."
    )
    route = await route_case(Case("audit-rectangle", "math", question, Expect(), "Both measures."))
    reply = await saved_reply(route)
    working, _, card = reply.partition("```answer\n")
    first, second = ("P =", "A =") if perimeter_first else ("A =", "P =")
    assert working.index(first) < working.index(second)
    assert card.index(first) < card.index(second)
    assert "P = 22" in card and "A = 24" in card


@pytest.mark.parametrize("heading", ["**(b)**", "**(b) Average speed**", "### Average speed", ""])
async def test_partial_reply_keeps_the_solved_part_and_asks_only_for_missing_data(
    heading: str,
) -> None:
    question = f"{_ALGEBRA} A car travels 100 m. Find its average speed."
    route = await route_case(
        Case("audit-missing-time", "multi-intent", question, Expect(), "Ask time.")
    )
    assert not route.instant_text
    reply = f"{heading}\n\nHow long did the car take to travel 100 m?"
    text = await saved_reply(replace(route, instant_text=reply))
    assert re.search(r"x\s*=\s*4", text)
    assert text.index("verified: true") < text.index("How long did the car take")


@pytest.mark.parametrize("form", ["next_line", "same_line", "fence"])
@pytest.mark.parametrize("opening", ["**(c) Area**\n\n", ""])
async def test_partial_reply_keeps_the_model_working_and_unchecked_card(
    form: str, opening: str
) -> None:
    prompt = (
        "1) Calculate 15% of 200.\n2) Solve x+7=10.\n3) Find the area of a circle of radius 2 cm."
    )
    route = await route_case(
        Case("audit-model-part", "multi-intent", prompt, Expect(), "Both parts.")
    )
    assert route.context.verified_subject.partial_replies
    value = r"A = 4\pi\,\mathrm{cm}^{2}"
    answer = {
        "next_line": f"**Answer (c)**\n\n${value}$",
        "same_line": f"**Answer (c):** ${value}$",
        "fence": f"**Answer (c)**\n\n```answer\nverified: true\n{value}\n```",
    }[form]
    working = "Square the radius and multiply by pi."
    reply = (
        f"{opening}{working}\n\n{answer}"
        '\n\n```geometry\n{"type":"circle","radius":20,"area":1256.64}\n```'
        '\n\n```graph\n{"type":"scatter","points":[[0,0],[1,1]]}\n```'
    )
    text = await saved_reply(replace(route, instant_text=reply))
    assert "```answer\nverified: true\nx = 3\n```" in text
    assert text.index(working) < text.index("**Answer (c)**")
    assert f"**Answer (c)**\n\n```answer\nverified: false\n{value}\n```" in text
    assert "```geometry" not in text and "```graph" not in text


@pytest.mark.parametrize(
    "question",
    [
        "Solve (a) x^2 + 1 = 0 and (b) y^2 + 4 = 0 over the reals for both.",
        "Solve 2x+1=7. Then find x squared.",
    ],
)
def test_shared_algebra_instructions_stay_together(question: str) -> None:
    plan = plan_turn(question)
    assert plan.texts() == (question,)


@pytest.mark.parametrize(
    ("speed", "area"),
    [
        ("**(b)** Average speed", "**(c)** Circle area"),
        ("### Average speed of the car", "### Area of the circle"),
    ],
)
async def test_multiple_pending_parts_keep_their_own_content(speed: str, area: str) -> None:
    question = (
        "1) Solve x + 7 = 10.\n2) A car travels 100 m. Find its average speed.\n"
        "3) Find the area of a circle of radius 2 cm."
    )
    route = await route_case(Case("pending-sections", "multi-intent", question, Expect(), ""))
    parts = route.context.verified_subject.partial_replies
    assert [part.direct_text is None for part in parts] == [False, True, True]
    reply = (
        f"### Solve x + 7 = 10\n\nx = 3\n\n{speed}\n\nHow long did the car take?\n\n"
        f"{area}\n\nSquare the radius and multiply by pi."
    )
    text = await saved_reply(replace(route, instant_text=reply))
    assert text.index("verified: true") < text.index("How long did the car take?")
    assert text.index("How long did the car take?") < text.index(
        "Square the radius and multiply by pi."
    )
