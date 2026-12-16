"""An equation's verified answer carries every requested result based on its roots."""

from dataclasses import replace

import pytest

from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case, saved_reply


@pytest.mark.parametrize(
    ("question", "contents"),
    [
        (
            "Solve x^2 = 16. Give both roots and their sum.",
            (r"x = \pm 4", r"\text{Sum of roots} = 0"),
        ),
        (
            "Solve x^2 - 5x + 6 = 0. Give both roots and their product and sum.",
            (
                r"x = 2 \text{ or } x = 3",
                r"\text{Product of roots} = 6",
                r"\text{Sum of roots} = 5",
            ),
        ),
        (
            "Solve x^3 - 6x^2 + 11x - 6 = 0 and give the sum of the roots.",
            (r"x &= 1", r"x &= 2", r"x &= 3", r"\text{Sum of roots} = 6"),
        ),
    ],
)
async def test_the_saved_answer_card_includes_roots_and_requested_aggregates(
    question: str, contents: tuple[str, ...]
) -> None:
    route = await route_case(Case("root-aggregate", "math", question, Expect(), ""))
    if not route.instant_text:
        route = replace(
            route,
            instant_text="Here are the roots.",
            context=replace(route.context, instant_reply=None),
        )
    text = await saved_reply(route)
    _, card = text.split("```answer\nverified: true\n", maxsplit=1)
    body = card.split("\n```", maxsplit=1)[0]
    assert r"\begin{gathered}" in body and r"\end{gathered}" in body
    assert all(content in body for content in contents)


@pytest.mark.parametrize(
    "question",
    [
        "Solve (x-3)^2 = 0. Give both roots and their sum.",
        "Solve x^3 - 6x^2 + 11x - 6 = 0. Give both roots and their sum.",
        "Solve x^2 - 5x + 6 = 0. Give both roots and their sum. Then graph it.",
    ],
)
async def test_ambiguous_multiplicity_or_extra_requests_do_not_get_a_partial_verified_answer(
    question: str,
) -> None:
    route = await route_case(Case("root-aggregate", "math", question, Expect(), ""))
    assert not route.verified_answer
