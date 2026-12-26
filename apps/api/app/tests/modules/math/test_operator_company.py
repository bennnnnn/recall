"""Maths with something beside its integral, sum, limit or derivative: the chat verifies the
whole of it or nothing, never the operator alone."""

import pytest

from app.core.config import get_settings
from app.modules.math.schemas import is_declined
from app.modules.math.tools.block import verified_block
from app.modules.math.tools.extract import extract_math_intent
from app.modules.math.tools.prompt import build_math_augmentation, read_math_request


def _verified(text: str) -> str | None:
    request = read_math_request(
        text,
        has_image_attachment=False,
        image_math_extract=None,
        needs_math=None,
        prior_user_messages=None,
    )
    assert request.intent is not None, "no model is asked to read the operator alone"
    block = verified_block(request.intent, get_settings())
    return block.canonical_answer if block is not None else None


@pytest.mark.parametrize(
    "text, whole",
    [
        (r"$3+\int_{0}^{1}x\,dx$", r"= \frac{7}{2} = 3.5"),
        (r"Work out $2\sum_{n=1}^{5}n$", "= 30"),
        (r"$2\lim_{x\to 0}\frac{\sin(x)}{x}$", "= 2"),
        (r"$\frac{d}{dx}(x^{2})+3$", "= 2 x + 3"),
    ],
)
def test_the_operator_alone_is_not_the_answer(text: str, whole: str) -> None:
    assert _verified(text) is None
    # The one reader every route to an answer asks, the tool's and a follow-up's included.
    reading = extract_math_intent(text)
    assert reading is not None and is_declined(reading)
    assert reading._whole_value.endswith(whole)


@pytest.mark.parametrize(
    "text, answer",
    [
        (r"$\int_{0}^{1}x\,dx$", r"\frac{1}{2}"),
        (r"$\sum_{n=1}^{5}n$", "15"),
        (r"$\lim_{x\to 0}\frac{\sin(x)}{x}$", "1"),
        (r"$\frac{d}{dx}(x^{2}+3)$", "2 x"),
        (r"$\frac{d}{dx}x^{2}$", "2 x"),
        (r"$\int x^{2}\,dx$", r"\frac{x^{3}}{3} + C"),
        (r"Differentiate $x^2$", "2 x"),
        (r"$2\times 7\frac{1}{3}$", r"\frac{44}{3}"),
        (r"$1\frac{1}{2}\times 2\frac{1}{3}$", r"\frac{7}{2}"),
        (r"$44\frac{2}{2}4$", "176"),
    ],
)
def test_what_stands_alone_is_still_answered(text: str, answer: str) -> None:
    assert _verified(text) == answer


async def test_the_model_is_given_the_whole_value() -> None:
    note, block = await build_math_augmentation(r"$\frac{d}{dx}(x^{2})+3$", get_settings())
    assert block is None and note is not None
    assert r"$\frac{d}{dx}(x^{2})+3 = 2 x + 3$" in note
