"""Each answer is labelled once, whatever the model copied from its history."""

from __future__ import annotations

import pytest

from app.modules.chat.reply_labels import one_answer_label


def test_a_label_under_the_heading_becomes_its_value_in_maths() -> None:
    # A torque follow-up: heading, "Answer: <raw LaTeX>", and the card drew a third label.
    reply = (
        "**Substitution**  \n$\\tau = 70 \\cdot 0.4$\n\n"
        "**Answer**\n\nAnswer: 26.3\\,\\mathrm{N·m}\n\nSince torque is proportional to force."
    )
    assert one_answer_label(reply) == (
        "**Substitution**  \n$\\tau = 70 \\cdot 0.4$\n\n"
        "**Answer**\n\n$26.3\\,\\mathrm{N·m}$\n\nSince torque is proportional to force."
    )


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        # Two headings: the earlier one goes, its value stays as working.
        (
            "**Find**\n$a$\n\n**Answer**\n$a = 3.47$\n\n**Answer**\n\n```answer\n3.47\n```",
            "**Find**\n$a$\n\n$a = 3.47$\n\n**Answer**\n\n```answer\n3.47\n```",
        ),
        # With no card, what is asked makes the reply worked, under either name (Find is
        # an older reply's Required).
        (
            "**Required**\n$a$\n\nAnswer: 3.47\n\n**Answer**\n$a = 3.47$",
            "**Required**\n$a$\n\n3.47\n\n**Answer**\n$a = 3.47$",
        ),
        (
            "**Find**\n$a$\n\nAnswer: 3.47\n\n**Answer**\n$a = 3.47$",
            "**Find**\n$a$\n\n3.47\n\n**Answer**\n$a = 3.47$",
        ),
        # An earlier "Answer: 5 m" keeps its value; the last label stays.
        (
            "**Substitution**\n$x$\n\nAnswer: 5 m\n\n**Answer**\n\n```answer\n5\n```",
            "**Substitution**\n$x$\n\n5 m\n\n**Answer**\n\n```answer\n5\n```",
        ),
    ],
)
def test_a_worked_reply_keeps_only_its_last_label(reply: str, kept: str) -> None:
    assert one_answer_label(reply) == kept


@pytest.mark.parametrize(
    "reply",
    [
        # A quiz labels each question's answer.
        "**Q1.** 2+2?\n**Answer:** 4\n\n**Q2.** 3+3?\n**Answer:** 6",
        # A question in parts keeps one label per part.
        "**Find**\n$t$, $R$\n\n**(a) Time**\n$t = 2$\n\n**Answer (a)**\n\n$t = 2$\n\n"
        "**(b) Range**\n$R = 35$\n\n**Answer (b)**\n\n$R = 35$",
        # Inside a fence nothing is a label.
        "```text\nAnswer: x\nAnswer: y\n```\n\n**Find**\n$x$\n\n**Answer**\n\n$1$",
        # One label already.
        "**Find**\n$a$\n\n**Answer**\n\n```answer\nverified: true\n3.47\n```",
    ],
)
def test_left_as_written(reply: str) -> None:
    assert one_answer_label(reply) == reply


def test_a_law_heading_after_given_reads_as_formula_for_a_checker() -> None:
    from app.services.stem.workout import as_formula_heading

    # A follow-up that changes one given skips Find; its law still heads inputs.
    reply = (
        "**Given**  \n$F = 70$\n\n**Torque**  \n$\\tau = Fd\\sin(\\theta)$\n\n**Answer**\n\n$26.3$"
    )
    assert "**Formula**  \n$\\tau" in as_formula_heading(reply)
    # Prose with no Given or Find keeps its bold lines.
    assert as_formula_heading("**Torque**\n$x$") == "**Torque**\n$x$"


def test_a_label_with_new_working_after_it_answers_its_own_problem() -> None:
    # A photo of problems 4 and 5 (2026-12-09): 4 worked under its Given, then 5 in numbered
    # steps with its own card. 4's Answer heading went and left its value bare.
    reply = (
        "**Given**\n$v_i = 18$\n\n**Substitution**\n$h = 16.5$\n\n**Answer**\n\n"
        "$16.51\\,\\mathrm{m}$\n\nYour 33 m is about double this.\n\n"
        "For **5**, the equation is $3(x - 4) = 2x + 7$.\n\n"
        "**1. Expand the left side** — Distributive property\n$3x - 12 = 2x + 7$\n\n"
        "**Answer**\n\n```answer\nverified: true\nx = 19\n```"
    )
    assert one_answer_label(reply) == reply


@pytest.mark.parametrize(
    "between",
    [
        # A value set in bold is the answer again, not working.
        "**x = 4**",
        "**16.5 m**",
        "**16.5 metres**",
        "**12 apples**",
        "**h ≈ 16.5 m**",
        "**Height: 16.5 m**",
        "**about 16.5 m**",
        "$x = 4$\n\n**Quick check**\n$2(4) + 5 = 13$",
        "$x = 4$\n\n**Checks**\n$2(4) + 5 = 13$",
        "**Final answer:** x = 4",
        "$x = 4$\n\nSo the answer is 4.",
        # A check of the answer follows it (``SELF_CHECK_PROMPT_RULE``): no new working.
        "$x = 4$\n\n**Check**\n$2(4) + 5 = 13$",
        "$x = 4$\n\n### Verification\n$2(4) + 5 = 13$",
    ],
)
def test_an_answer_said_again_is_no_new_working(between: str) -> None:
    reply = f"**Find**\n$x$\n\n**Answer**\n\n{between}\n\n**Answer**\n\n```answer\n4\n```"
    kept = f"**Find**\n$x$\n\n{between}\n\n**Answer**\n\n```answer\n4\n```"
    assert one_answer_label(reply) == kept


@pytest.mark.wall_clock
def test_many_labels_are_read_in_linear_time() -> None:
    # One working step between each label: every later label was scanned for each one
    # (review of #2974: 2,500 labels took 1.9 s on the event loop).
    import time

    reply = "**Given**\n" + "Answer: 1\n## x\n" * 2500 + "**Answer**\n\n```answer\n1\n```"
    started = time.perf_counter()
    one_answer_label(reply)
    assert time.perf_counter() - started < 0.5


@pytest.mark.parametrize(
    "step",
    ["**1. Expand the left side** — Distributive property", "**Step 2: Expand**", "**Problem 5**"],
)
def test_a_step_or_a_problem_label_is_new_working(step: str) -> None:
    reply = f"**Given**\n$x$\n\n**Answer**\n\n$4$\n\n{step}\n$3x = 6$\n\n**Answer**\n\n$2$"
    assert one_answer_label(reply) == reply
