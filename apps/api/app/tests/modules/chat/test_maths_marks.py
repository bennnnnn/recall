"""Marks the phone draws wrong, written as they read (``maths_marks``)."""

from __future__ import annotations

import pytest

from app.modules.chat.maths_marks import (
    dollar_closed_maths_fences,
    tidied_maths_marks,
    unglued_fence_closers,
)


@pytest.mark.parametrize(
    ("text", "tidy"),
    [
        # Maths w02 (2026-12-02): TeX read the rest of the line as a comment.
        ("$r = 6% p.a.$", "$r = 6\\%\\ \\text{p.a.}$"),
        ("$I = 5000 \\times 6% = 300$", "$I = 5000 \\times 6\\% = 300$"),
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


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2720: a subscript's word group, a function spelled out, subscripts.
        "$m_\\text{car} \\text{and} m_\\text{truck}$",
        "$sin x = 0.5$",
        "$x_1 and x_2 = 3$",
    ],
)
def test_maths_marks_leave_subscripts_and_maths_words(text: str) -> None:
    assert tidied_maths_marks(text) == text


def test_glued_closer_keeps_its_indent_and_takes_the_real_closer_after_it() -> None:
    listed = "1. Step one:\n   ```python\n   print(1)```\n2. Next step\n\nMore text."
    assert "   print(1)\n   ```\n2. Next step" in unglued_fence_closers(listed)
    doubled = '```json\n{"a":1}```\n```\nText after.'
    assert unglued_fence_closers(doubled) == '```json\n{"a":1}\n```\nText after.\n'
    inline = "```markdown\n# Title\nWrap code like ```this```\nmore lines\n```\nAfter."
    assert unglued_fence_closers(inline) == inline


def test_the_finalize_passes_use_the_marks() -> None:
    from types import SimpleNamespace
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.finalize.finalize_text import normalize_prose

    state = SimpleNamespace(text="So $r = 6% p.a.$ here.")
    assert "6\\%\\ \\text{p.a.}" in normalize_prose(cast(FinalizeState, state))


def test_a_span_the_phone_shows_as_prose_is_left_and_words_join_after_upright() -> None:
    from types import SimpleNamespace
    from typing import cast

    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.finalize.finalize_text import normalize_prose

    prose = "$Mass of N = 28 g and mass of O = 32 g$"
    assert tidied_maths_marks(prose) == prose
    state = SimpleNamespace(text="So $P(k+1) requires showing: 1$ here.")
    out = normalize_prose(cast(FinalizeState, state))
    assert "\\text{requires} \\text{showing}" not in out


# A lesson (2026-12-05): its equation opened as ```math and closed with $$, so the fence ran
# on to the practice card's opener, and the card showed as raw JSON.
@pytest.mark.parametrize("closer", ["$$", "\\]", "  $$  "])
def test_a_maths_fence_closed_by_dollars_closes_there(closer: str) -> None:
    text = f"The reaction:\n\n```math\n6CO_2 + 6H_2O \\rightarrow C_6H_{{12}}O_6\n{closer}\n\nIn words.\n\n```quiz\n{{}}\n```\n"
    fixed = dollar_closed_maths_fences(text)
    assert "\n```\n\nIn words.\n\n```quiz\n{}\n```\n" in fixed
    assert closer.strip() not in fixed.split("```math", 1)[1].split("```quiz")[0]


@pytest.mark.parametrize(
    "text",
    [
        "```math\nx^2\n```\n$$\ny\n$$\n",  # a closed fence, then a $$ block of its own
        "```python\nprint('$$')\n$$\n```\n",  # code keeps its dollars
        "$$\nx = 1\n$$\n",
        "```latex\n\\frac{a}{b}\n```\n",
        # A fence with its own closer keeps it (review of #2841): the phone unwraps the $$.
        "```math\n$$\nA = \\pi r^2\n$$\n```\n\nNow try one.\n\n```quiz\n{}\n```\n",
        "```math\nx\n\\]\n```\n",
        "```math\nx\n$$\n```\n",
    ],
)
def test_other_fences_and_dollar_blocks_stay(text: str) -> None:
    assert dollar_closed_maths_fences(text) == text


def test_a_display_block_inside_an_unclosed_fence_closes_it_after_its_own_closer() -> None:
    text = "```math\n$$\nx^2\n$$\n\n```quiz\n{}\n```\n"
    assert dollar_closed_maths_fences(text) == "```math\n$$\nx^2\n$$\n```\n\n```quiz\n{}\n```\n"


def test_a_fence_in_a_list_item_is_closed_at_its_own_indent() -> None:
    # Review of #2841: a closer at column 0 ends the item and opens a new fence.
    text = "1. Step\n   ```math\n   x^2\n   $$\n\n2. Next\n"
    assert dollar_closed_maths_fences(text) == "1. Step\n   ```math\n   x^2\n   ```\n\n2. Next\n"


@pytest.mark.parametrize(
    ("text", "fixed"),
    [
        # Review of #2841: a bare code block after the fence is no closer of the fence.
        (
            "```math\nx\n$$\n\nThen:\n\n```\ncode\n```\n",
            "```math\nx\n```\n\nThen:\n\n```\ncode\n```\n",
        ),
        # A label line, then a display block: its closing $$ is the block's, then the fence's.
        (
            "```math\n\\text{Photosynthesis:}\n$$\n6CO_2 \\rightarrow O_2\n$$\n\n```quiz\n{}\n```\n",
            "```math\n\\text{Photosynthesis:}\n$$\n6CO_2 \\rightarrow O_2\n$$\n```\n\n```quiz\n{}\n```\n",
        ),
    ],
)
def test_review_round_two_cases(text: str, fixed: str) -> None:
    assert dollar_closed_maths_fences(text) == fixed


def test_the_finalize_step_repairs_the_lesson_s_fence() -> None:
    """Review of #2841: the repair runs where the reply is prepared, and the card after the
    equation survives as its own fence."""
    from types import SimpleNamespace
    from typing import Any, cast

    from app.core.config import Settings
    from app.modules.chat.finalize.finalize_subjects import prepare_model_reply
    from app.services.text.md_fence_scan import iter_fences

    reply = (
        "The reaction:\n\n```math\n6CO_2 + 6H_2O \\rightarrow C_6H_{12}O_6 + 6O_2\n$$\n\n"
        'In words.\n\n```quiz\n{"question": "Q?"}\n```\n'
    )
    ctx = SimpleNamespace(
        verified_subject=None,
        solver_unverified=False,
        worked=None,
        money=None,
        user_message_content="teach me photosynthesis",
    )
    state = SimpleNamespace(
        server_text=False, text=reply, settings=Settings(), ctx=ctx, user_stopped=False
    )
    text = prepare_model_reply(cast(Any, state))
    assert [fence.lang for fence in iter_fences(text) if fence.closed] == ["math", "quiz"]
