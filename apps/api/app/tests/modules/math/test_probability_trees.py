"""Check the entire path from a student's request to the verified teaching fence."""

from fractions import Fraction

import pytest

from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.math.request_consumption import request_consumption_complete
from app.modules.math.response_intent import classify_math_response_intent
from app.modules.math.schemas.teaching import ProbabilityTreeSpec
from app.modules.math.subject import one_teaching_request
from app.modules.math.tex_numbers import fraction_tex
from app.modules.math.tools.direct import maybe_direct_math_reply
from app.modules.math.tools.extract import extract_math_intent
from app.modules.math.tools.needs import needs_symbolic
from app.modules.math.tools.prompt import _withhold_hint_answer
from app.modules.math.tools.school.bag_draws import bag_draws_probability
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case
from app.tests.modules.math.test_math_teaching import _block, _picture


@pytest.mark.parametrize(
    "ask",
    [
        "Show me a probability tree for two flips of a fair coin.",
        "Draw a tree diagram for two fair coin flips.",
        "Show a probability tree for two fair coins.",
        "A probability tree for tossing a fair coin twice.",
        "Can you show me a probability tree for two fair coin flips?",
        "Could you please draw a tree diagram for two fair coin flips?",
    ],
)
def test_coin_path_probabilities(ask: str) -> None:
    assert needs_symbolic(ask)
    _, block = _block(ask)
    tree = ProbabilityTreeSpec.model_validate(_picture(block))
    assert tree.type == "probability_tree"
    assert len(tree.branches) == 2
    for node in tree.branches:
        assert len(node.children) == 2
        for child in node.children:
            assert child.conditional == fraction_tex(Fraction(1, 2))
            assert child.probability == fraction_tex(Fraction(1, 4))


@pytest.mark.parametrize(
    "ask",
    [
        "Draw a probability tree for a fair die.",
        "Draw a tree diagram for two fair coin flips.",
        "A bag has 3 red and 2 green balls. Draw twice with replacement. Draw a tree diagram.",
    ],
)
def test_a_tree_with_no_event_asked_has_no_answer_card(ask: str) -> None:
    _, block = _block(ask)
    assert block.canonical_answer is None
    reply = maybe_direct_math_reply(block, ask)
    assert reply and reply.startswith("```arithmetic\n")
    assert "```answer" not in reply
    assert ProbabilityTreeSpec.model_validate(_picture(block)).speech


@pytest.mark.parametrize("replaced", [False, True])
@pytest.mark.parametrize("red,green", [(3, 2), (1, 4), (7, 11)])
def test_bag_probabilities_match_verified_draws(red: int, green: int, replaced: bool) -> None:
    rule = "with" if replaced else "without"
    q = f"A bag has {red} red and {green} green balls. Draw twice {rule} replacement. Show a probability tree and compute P(two red)."
    assert needs_symbolic(q)
    intent, block = _block(q)
    assert not request_consumption_complete(q + " Then compute 3+4.", intent)
    picture = ProbabilityTreeSpec.model_validate(_picture(block))
    total = red + green
    expected = fraction_tex(bag_draws_probability(red, total, 2, replaced=replaced))
    assert picture.answer == expected
    branches = picture.branches
    assert branches[0].children[0].selected
    assert branches[0].children[0].probability == expected
    counts = [red, green]
    for i, branch in enumerate(branches):
        for j, child in enumerate(branch.children):
            remaining = counts[j] - int(not replaced and i == j)
            conditional = Fraction(remaining, total - int(not replaced))
            assert child.conditional == fraction_tex(conditional)
            assert child.probability == fraction_tex(conditional * Fraction(counts[i], total))


@pytest.mark.parametrize(
    "question",
    [
        "A bag has 3 red and 2 green balls. Draw twice. Show a probability tree.",
        "A bag has 3 red and 2 green balls. Draw twice with replacement. Draw a probability tree and find the probability of at least one red.",
        "Show a probability tree for two flips of a biased coin.",
        "Draw a probability tree for three flips of a fair coin.",
    ],
)
def test_no_invented_experiment(question: str) -> None:
    intent = extract_math_intent(question)
    assert intent is None or intent.teaching_op != "probability_tree"


@pytest.mark.parametrize(
    "question",
    [
        "A bag has 3 red and 2 green balls. Draw twice without replacement. Show a probability tree and compute P(two red).",
        "A bag has 3 red and 2 green balls. Draw twice without replacement. Show a probability tree. What is the probability of two red?",
        "A bag contains 3 red and 2 green marbles. Draw two marbles without replacement. Draw a tree diagram and find the probability that both are red.",
    ],
)
async def test_a_tree_and_its_event_are_one_request(question: str) -> None:
    """Cut at its sentences, "Draw twice" was a picture to paint and the tree a photo."""
    assert plan_turn(question).texts() == (question,)
    route = await route_case(Case("tree", "math", question, Expect(), ""))
    assert route.instant_text
    assert route.instant_text.count("```arithmetic") == 1
    assert route.instant_text.startswith("```answer\n\\frac{3}{10}\n```")


@pytest.mark.parametrize(
    "question",
    [
        "A bag has 3 red and 2 green balls. Draw twice. Show a probability tree.",
        "Show a probability tree and compute P(two red). A bag has 3 red and 2 green balls. Draw twice without replacement.",
        "A bag has 3 red and 2 green balls. Draw twice without replacement. Show a probability tree. Also, who wrote Hamlet?",
    ],
)
def test_no_part_of_a_tree_question_is_a_picture_to_paint_or_look_up(question: str) -> None:
    assert not {part.kind for part in plan_turn(question).parts} & {"image", "photo"}


@pytest.mark.parametrize("other", ["Also, who wrote Hamlet?", "Also solve 2x + 3 = 7."])
def test_a_second_request_beside_a_tree_still_stands(other: str) -> None:
    tree = "A bag has 3 red and 2 green balls. Draw twice without replacement. Show a probability tree."
    assert len(plan_turn(f"{tree} {other}").parts) > 1


@pytest.mark.parametrize("picture", ["scatter plot", "dot plot"])
def test_a_question_after_another_picture_is_not_swallowed(picture: str) -> None:
    assert not one_teaching_request(f"Show {picture} of (1, 2), (3, 4). Also, who wrote Hamlet?")


def test_a_hint_for_a_tree_does_not_show_the_finished_tree() -> None:
    question = "Draw a probability tree for a fair coin. Show me a hint."
    intent = extract_math_intent(question)
    assert intent is not None and intent.teaching_op == "probability_tree"
    hint = classify_math_response_intent(question)
    assert not hint.reveal_answer
    _, block = _block(question)
    held = _withhold_hint_answer(block, hint)
    assert not held.canonical_fences and "arithmetic" not in (held.direct_reply or "")
    assert (held.direct_reply or "").startswith("**Hint:** Draw a branch")
