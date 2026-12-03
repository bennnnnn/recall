"""Marks the phone draws wrong, written as they read (``maths_marks``)."""

from __future__ import annotations

import pytest

from app.modules.chat.maths_marks import tidied_maths_marks, unglued_fence_closers


@pytest.mark.parametrize(
    ("text", "tidy"),
    [
        # Maths w02 (2026-12-02): TeX read the rest of the line as a comment.
        ("$r = 6% per year$", "$r = 6\\%\\ \\text{per year}$"),
        ("$p = 15%$", "$p = 15\\%$"),
        # Maths s05: "requiresshowing".
        ("$P(k+1) \\text{requires} \\text{showing}: 1$", "$P(k+1) \\text{requires showing}: 1$"),
        # Chemistry m03: "MassofN", and "% N" read as a comment.
        ("$Mass of N = 28.02\\,\\mathrm{g}$", "$\\text{Mass of N} = 28.02\\,\\mathrm{g}$"),
        ("$% N = 21.20\\%$", "$\\% N = 21.20\\%$"),
    ],
)
def test_maths_marks_are_drawn_as_written(text: str, tidy: str) -> None:
    assert tidied_maths_marks(text) == tidy


@pytest.mark.parametrize(
    "text",
    [
        "$34\\% + 47.5\\% = 81.5\\%$",
        "50% off and $x = 2$",
        # A price's dollars are no maths (sweep mo-079).
        "On $60,000 a 6% raise is $3,600 a year more.",
        "A $400,000 mortgage at 6% over 30 years is about $2,398.20 a month.",
        "`$a%b$`",
        "```latex\n$r = 6% per year$\n```",
        "$\\text{price} \\times 2$",
        "$x = 2$",
        "$m v = p$",
    ],
)
def test_maths_marks_leave_marks_drawn_right(text: str) -> None:
    assert tidied_maths_marks(text) == text


def test_glued_fence_closer_closes_its_fence() -> None:
    # Maths m07: the quiz's closer on its last line, and a stray ``` ending the reply.
    text = '### Your turn\n\n```quiz\n{"a": 1}```\n\nOnce you get this, we move on.\n```'
    assert unglued_fence_closers(text) == (
        '### Your turn\n\n```quiz\n{"a": 1}\n```\n\nOnce you get this, we move on.\n'
    )


@pytest.mark.parametrize(
    "text",
    [
        '```python\nprint("```")\n```\n',
        "```quiz\n{}\n```\n",
        "Inline ```code``` stays.",
        "````md\n```\ninner\n```\n````\n",
    ],
)
def test_fences_closed_on_their_own_line_stay(text: str) -> None:
    assert unglued_fence_closers(text) == text
