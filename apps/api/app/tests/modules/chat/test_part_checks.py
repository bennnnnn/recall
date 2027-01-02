"""A requested check stays below the card it belongs to, before the next part."""

import pytest

from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.chat.worked.worked_stream import WorkedFilter
from app.services.text.md_fence_scan import iter_closed_fences
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case, saved_reply
from app.tests.modules.chat.test_worked_asks import _saved
from app.tests.modules.chat.test_worked_block import OTHER, _stream


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Solve 2x=6, then check it. What is 3+5?", [("x = 3", "6 = 6"), ("8", "")]),
        ("What is 3+5? Solve 2x=6 and check it.", [("8", ""), ("x = 3", "6 = 6")]),
        ("(a) Solve 2x=6 and check it. (b) What is 3+5?", [("x = 3", "6 = 6"), ("8", "")]),
        (
            "Solve 2x=6 and check x. Solve 5y-1=9 and check y.",
            [("x = 3", "6 = 6"), ("y = 2", "9 = 9")],
        ),
        (
            "What is 3+5? Solve 5x+3=28 and check x. What is 8*9?",
            [("8", ""), ("x = 5", "28 = 28"), ("72", "")],
        ),
        ("Solve 2x=6 and 3y=12. Check both answers.", [("x = 3", "6 = 6"), ("y = 4", "12 = 12")]),
        (
            "Solve and check: (a) 3x = 15 (b) 4y + 1 = 13 (c) 2t - 7 = 9",
            [("x = 5", "15 = 15"), ("y = 3", "13 = 13"), ("t = 8", "9 = 9")],
        ),
        ("Solve (a) 2x=6 and (b) 3x=12. Verify both.", [("x = 3", "6 = 6"), ("x = 4", "12 = 12")]),
        ("1.5x=6 and 2.5y=10. Check both answers.", [("x = 4", "6.0 = 6"), ("y = 4", "10.0 = 10")]),
        (
            "Solve (1)x+3=9 and (2)y+1=13. Check both answers.",
            [("x = 6", "9 = 9"), ("y = 6", "13 = 13")],
        ),
        (
            "Solve 2x=6. Solve 3x=12. Check both answers.",
            [("x = 3", "6 = 6"), ("x = 4", "12 = 12")],
        ),
        ("What is 4+5? What is 4*5?", [("9", ""), ("20", "")]),
    ],
)
async def test_independent_calculations_keep_each_verified_answer_and_check(
    message: str,
    expected: list[tuple[str, str]],
) -> None:
    await _assert_cards(message, expected)


async def _assert_cards(
    message: str, expected: list[tuple[str, str]], labels: tuple[str, ...] = ()
) -> None:
    route = await route_case(Case("part-checks", "math", message, Expect(), ""))
    assert route.instant_text
    saved = await saved_reply(route)
    for reply in (route.instant_text, saved):
        sections = reply.split("\n---\n")
        assert len(sections) == len(expected)
        if labels:
            for section, label in zip(sections, labels, strict=True):
                assert section.lstrip().startswith(f"### {label} ")
        for section, (value, check) in zip(sections, expected, strict=True):
            [(_, end, body)] = iter_closed_fences(section, "answer")
            assert body.strip().splitlines()[-1] == value
            if reply == saved:
                assert "verified: true" in body
            assert section.count("**Check**") == int(bool(check))
            if check:
                assert section[end:].lstrip().startswith("**Check**")
                assert check in section[end:]


@pytest.mark.parametrize(
    ("message", "labels"),
    [
        ("(1)Solve 2x=6. (2) Solve 3y=12. Check both answers.", ("1.", "2.")),
        ("1. Solve 2x = 6. 2. Solve 3y = 12. Check both answers.", ("1.", "2.")),
        ("1) Solve 2x=6\n2) Solve 3y=12\nCheck both answers.", ("1.", "2.")),
        ("(i) Solve 2x=6. (ii) Solve 3y=12. Check both answers.", ("(i)", "(ii)")),
        ("Solve and check: (I) 2x=6 (II) 3y=12", ("(i)", "(ii)")),
        ("(a)Solve 2x=6. (b)Solve 3y=12. Check both answers.", ("(a)", "(b)")),
        ("Solve 2x=6. Solve 3y=12. Check both answers.", ()),
        ("2x=6. 3y=12. Check both answers.", ()),
        ("2x=6 and 3y=12. Verify both.", ()),
        ("2x=6\n3y=12\nCheck both answers.", ()),
    ],
)
async def test_shared_check_follows_each_box_with_or_without_labels(
    message: str,
    labels: tuple[str, ...],
) -> None:
    await _assert_cards(message, [("x = 3", "6 = 6"), ("y = 4", "12 = 12")], labels)


@pytest.mark.parametrize(
    "message",
    [
        "Solve 2x=6, then check it. What is x+5?",
        "Solve 2x+y=10 and x-y=2.",
        "Solve and check x+y=10 and x-y=2.",
        "Solve 2x=6 and y=x+4. Check both equations.",
        "x=3. y=4. Check both answers.",
        "(1) x+y=10. (2) x-y=2. Check both answers.",
        "(i) Solve 2x=6. (ii) Solve y=x+1. Check both answers.",
        "Solve 2x=6, then check it.",
        "Solve x^2=4. Give only the negative root.",
        "What is 5+4 and why does it work?",
    ],
)
def test_related_calculations_are_not_split(message: str) -> None:
    assert not plan_turn(message).multi


_MODEL = """```worked
required: x | positive
required: y | negative
part: a | positive
step: x = 2
answer: x | 2
check: 2^2 = 4
part: b | negative
step: y = -5
answer: y | -5
check: (-5)^2 = 25
```"""


@pytest.mark.parametrize("size", [1, 7, 10000])
def test_model_checks_stream_with_their_own_answers(size: int) -> None:
    text, frames, _ = _stream(_MODEL, size, OTHER)
    assert text.count("**Check**") == 2
    assert text.index("**Answer (a)**") < text.index("$2^2 = 4$") < text.index("**(b)")
    assert text.index("**Answer (b)**") < text.index("$(-5)^2 = 25$")
    assert all("check:" not in frame for frame in frames)


def test_saved_model_checks_stay_out_of_the_cards() -> None:
    saved = _saved(
        "(a) Find positive x if x^2=4. (b) Find negative y if y^2=25. Check both answers.", _MODEL
    )
    first, second = saved.split("\n---\n")
    for section, value, equality in [
        (first, "x = 2", "2^2 = 4"),
        (second, "y = -5", "(-5)^2 = 25"),
    ]:
        [(_, end, body)] = iter_closed_fences(section, "answer")
        assert body.strip() == f"verified: false\n{value}"
        assert section[end:].strip() == f"**Check**  \n${equality}$"


def test_a_check_cannot_cross_parts_or_repeat() -> None:
    block = (
        _MODEL.replace("check: 2^2 = 4", "check: not an equation")
        .replace("part: b | negative", "part: b | negative\ncheck: 1 = 1")
        .replace("check: (-5)^2 = 25", "check: (-5)^2 = 25\ncheck: (-5)^2 = 25")
    )
    first, second = _stream(block, 3, OTHER)[0].split("\n---\n")
    assert "**Check**" not in first and "1 = 1" not in second
    assert second.count("(-5)^2 = 25") == 1


def test_a_complete_check_streams_before_the_next_record_or_closing_fence() -> None:
    stream = WorkedFilter(OTHER)
    stream.feed("```worked\nstep: x = 2\nanswer: x | 2\n")
    before = stream.text
    assert "**Answer**" in before and "**Check**" not in before
    stream.feed("check: 2^2 =")
    assert stream.text == before
    stream.feed(" 4\n")
    assert stream.text.startswith(before)
    assert "**Check**" in stream.text and "$2^2 = 4$" in stream.text
    stream.feed("answer: y |\ncheck: 4^2 = 16\n```\n")
    assert "4^2 = 16" not in stream.text
