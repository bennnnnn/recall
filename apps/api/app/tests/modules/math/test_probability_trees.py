"""Check the entire path from a student's request to the verified teaching fence."""

from fractions import Fraction

import pytest

from app.modules.math.request_consumption import request_consumption_complete
from app.modules.math.schemas.teaching import ProbabilityTreeSpec
from app.modules.math.tex_numbers import fraction_tex
from app.modules.math.tools.extract import extract_math_intent
from app.modules.math.tools.needs import needs_symbolic
from app.modules.math.tools.school.bag_draws import bag_draws_probability
from app.tests.modules.math.test_math_teaching import _block, _picture


@pytest.mark.parametrize(
    "ask",
    [
        "Show me a probability tree for two flips of a fair coin.",
        "Draw a tree diagram for two fair coin flips.",
        "Show a probability tree for two fair coins.",
        "A probability tree for tossing a fair coin twice.",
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
