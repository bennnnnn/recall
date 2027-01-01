"""A comparison and a fraction of a fraction use the same whole on the phone."""

import pytest

from app.modules.math.solve.teaching_elementary import fraction_bar_spec
from app.modules.math.tools.fraction_picture import fraction_pair


@pytest.mark.parametrize(
    "line",
    [
        "1/3",
        "1/3 or 1/4 or 1/5",
        "2 1/3 of 3/4",
        "See 12/25 and 1/1",
        "1/3 + 1/4",
        "1/3 ÷ 1/4",
        "1/3 of -1/4",
        "1/3 of 1/0",
        "1/3 of 4/3",
        "1/13 of 2/3",
        "1/3 of 1/4.5",
        "Just a hint for 1/3 of 1/4",
        "Answer only. 1/3 of 1/4",
    ],
)
def test_no_picture_for_ambiguous_or_unsupported_work(line: str) -> None:
    assert fraction_pair(line) is None


def test_product_of_two_proper_fractions_can_use_all_the_cells() -> None:
    pair = fraction_pair("Illustrate 11/12 of 7/12")
    assert pair
    lesson = pair.lesson("multiply")
    assert lesson
    block, reply = lesson
    assert block.canonical_answer == r"\frac{77}{144}"
    assert '"filled":84,"slots":144' in reply
    assert '"filled":77,"slots":144' in reply


def test_no_single_bar_for_a_difference_with_an_improper_operand() -> None:
    assert fraction_bar_spec("subtract", ["5/4", "1/2"], "3/4") is None
