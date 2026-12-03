"""Word symbols and the unknown in a ```worked block, as the pre-launch test found them.

Free's shirt reply (qwen, 2026-12-01) wrote a step whose maths named its quantities in
words, its underscores escaped for text mode: the line was read as a sentence, its
underscore taken for emphasis, and "final\\price" reached the phone as an unknown command.
An age problem listed the unknown as "Given x = 0".
"""

from __future__ import annotations

import pytest

from app.modules.chat.maths_words import upright_words_in_reply
from app.modules.chat.worked.worked_prose import prose_maths
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.chat.worked.worked_stream import WorkedFilter
from app.tests.behavior.latex_check import latex_problems

SHIRT = r"""```worked
given: price | 40 | USD | original price
given: discount_{rate} | 25 | \% | discount percentage
given: tax_{rate} | 8 | \% | sales tax percentage
required: final_{price} | final price after discount and tax
formula: Discounted Price | discounted = price \times (1 - \frac{discount_{rate}}{100})
substitution: discounted = 40 \times 0.75
substitution: discounted = 30\,\mathrm{USD}
step: final\_price = discounted \times (1 + \frac{tax\_rate}{100}) | Final Price
substitution: final_{price} = 30 \times 1.08
answer: final_{price} | 32.40 | USD
```"""

AGE = r"""```worked
given: x | 0 | years | son's current age (years), the unknown
required: x | son's age now
step: 3x + 10 = 2(x + 10) | Age condition in 10 years
step: x = 10 | simplify
answer: x | 10 | years
```"""


def _laid_out(block: str) -> str:
    worked = WorkedFilter(WorkedLayout())
    worked.feed(block)
    worked.close()
    return worked.text


def test_a_step_naming_its_quantities_in_words_is_maths() -> None:
    laid = _laid_out(SHIRT)
    assert "\\price" not in laid
    assert r"$final_{price} = discounted \times (1 + \frac{tax_{rate}}{100})$" in laid
    assert latex_problems(laid) == []
    shown = upright_words_in_reply(laid)
    assert r"$\text{final}_{\text{price}} = \text{discounted} \times" in shown
    assert latex_problems(shown) == []


@pytest.mark.parametrize(
    ("words", "shown"),
    [
        (r"final\_price is the cost", "final price is the cost"),
        (r"cost\_per\_item, then $x$", "cost per item, then $x$"),
        (r"the 5\% tax", "the 5% tax"),
    ],
)
def test_an_escaped_underscore_in_words_joins_them(words: str, shown: str) -> None:
    assert prose_maths(words) == shown


def test_the_unknown_is_no_given() -> None:
    laid = _laid_out(AGE)
    given = laid.split("**Required**")[0]
    assert "x = 0" not in given
    assert "$x$ (son's age now)" in laid


def test_a_given_of_zero_that_is_not_asked_stays() -> None:
    block = AGE.replace(
        "given: x | 0 | years | son's current age (years), the unknown",
        "given: v_0 | 0 | m/s | starts from rest",
    )
    assert "$v_0 = 0" in _laid_out(block)
