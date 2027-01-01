"""Parts in a worked answer need not have one requirement apiece."""

import pytest

from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.chat.worked.worked_stream import ReplyFilter


def _reply(block: str, width: int) -> str:
    accum = StreamAccum()
    reply = ReplyFilter(accum, WorkedLayout(law_heading=True))
    text = "\x60\x60\x60worked\n" + block + "\n\x60\x60\x60"
    for start in range(0, len(text), width):
        if sent := reply.feed(text[start : start + width]):
            accum.shown.append(sent)
    if tail := reply.flush():
        accum.shown.append(tail)
    return "".join(accum.shown)


@pytest.mark.parametrize("width", [1, 19, 4096])
@pytest.mark.parametrize("labels", ["abc", "123"])
def test_a_pair_of_results_followed_by_an_explanation_and_a_number(labels: str, width: int) -> None:
    a, b, c = tuple(labels)
    block = (
        "required: x | first coordinate\nrequired: y | second coordinate\n"
        "required: | curve type\nrequired: A | enclosed area\n"
        f"part: {a} | coordinates\nanswer: x | 4\nanswer: y | 3\n"
        f"part: {b} | curve type\nsay: The equation describes a circle.\n"
        "answer: | A circle\n"
        f"part: {c} | area\nformula: Area | A = \\pi r^2\nanswer: A | 25\\pi"
    )
    text = _reply(block, width)
    opening, _, body = text.partition("**Solution**")
    assert "(b) curve type" in opening
    first, second, third = body.split("\n\n---\n\n")
    assert "Coordinates" in first and "4" in first and "3" in first
    assert "Curve type" in second and "circle" in second and "25" not in second
    assert "Area" in third and "**Answer (c)**" in third and "25" in third


def test_duplicate_letter_with_two_distinct_requests_still_opens_a_part() -> None:
    block = (
        "required: v | speed\nrequired: t | duration\n"
        "part: a | speed\nanswer: v | 3 | m/s\n"
        "part: a | duration\nanswer: t | 9 | s"
    )
    text = _reply(block, 5)
    assert "**(a) Speed**" in text and "**(b) Duration**" in text
