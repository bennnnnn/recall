"""Sums a reply writes in its sentences are held to their values (``prose_arithmetic``)."""

from __future__ import annotations

import pytest

from app.modules.chat.prose_arithmetic import prose_statement_spans
from app.modules.chat.worked.working_fix import put_right
from app.modules.chat.worked.working_pass import checked_sums


@pytest.mark.parametrize(
    ("reply", "fixed"),
    [
        # Walkthrough W3 (2026-12-02): the sentence's division put right.
        (
            "The net force is 24.5 − 8.5 = 16.0 N, so a = 16.0 ÷ 5 = 3.21 m/s².",
            "The net force is 24.5 − 8.5 = 16.0 N, so a = 16.0 ÷ 5 = 3.20 m/s².",
        ),
        (
            "So ½ × 10 × 5.66² = 405.5 J of kinetic energy.",
            "So ½ × 10 × 5.66² = 160.2 J of kinetic energy.",
        ),
        ("The mass is 5 x 3 = 16 kg.", "The mass is 5 x 3 = 15 kg."),
        (
            "Twenty times fewer (1000 ÷ 20 = 60) turns.",
            "Twenty times fewer (1000 ÷ 20 = 50) turns.",
        ),
        ("roughly 27 / 58.44 = 0.47 M.", "roughly 27 / 58.44 = 0.46 M."),
    ],
)
def test_prose_arithmetic_slip_is_put_right(reply: str, fixed: str) -> None:
    assert put_right(reply, "")[0] == fixed


@pytest.mark.parametrize(
    "reply",
    [
        "Since 12 is one-twentieth of 240, the secondary needs 1000 ÷ 20 = 50 turns.",
        # A price's "$" before the maths leaves "1{,}700 + 340 = 2{,}040" in the sentence:
        # "700 + 340 = 2" was put right to 1040, over a right total (2026-12-28).
        r"That's 17 boxes at $120 each: $17 \times 100 = 1{,}700$ and $17 \times 20 = 340$, "
        r"giving $1{,}700 + 340 = 2{,}040$.",
        "A 3-4-5 triangle is right-angled: 3² + 4² = 5².",
        "Total: 210 + 280 + 350 = 840.",
        "It moves at √98 = 9.9 m/s.",
        "On 2026-11-30 = today, nothing.",
        "The year 1,500 − 20 = 1480 is wrong but has a thousands comma.",
        "$$f(2) = -8 + 16 + 1 = 9$$",
        "Then −8 + 16 + 1 = 9.",
    ],
)
def test_prose_arithmetic_right_or_unread_sums_stay(reply: str) -> None:
    assert put_right(reply, "") == (reply, None)


def test_prose_statement_spans_place_the_number_where_the_reply_writes_it() -> None:
    reply = "So 16.0 ÷ 5 = 3.21 m/s²."
    [(statement, follows, start)] = prose_statement_spans(reply)
    assert not follows
    assert statement.endswith("= 3.21")
    assert reply[start + len(statement) - 4 : start + len(statement)] == "3.21"


def test_checked_sums_names_a_slip_it_cannot_carry() -> None:
    # "46" has two figures: carried only to its restatements, so the step is named.
    out = checked_sums("Then 12 × 4 = 46 and 46 + 3 = 49 in all.", "")
    assert out.startswith("Then 12 × 4 = 46")
    assert out.rstrip().endswith("The lines after it depend on it.")
    assert "49" in out


def test_checked_sums_lands_no_card() -> None:
    reply = "The voltage falls by 240 ÷ 12 = 20, so the turns fall by 20 too."
    assert checked_sums(reply, "") == reply


def test_check_working_holds_a_school_explanations_sums(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    from types import SimpleNamespace
    from typing import cast

    from app.core import sympy_executor
    from app.modules.chat.finalize import finalize_subjects
    from app.modules.chat.finalize.finalize_passes import FinalizeState

    reply = "Each turn gets the same share, so 1000 ÷ 20 = 60 turns are left on the secondary."

    def state(school: bool) -> FinalizeState:
        monkeypatch.setattr(finalize_subjects, "school_question", lambda _ctx: school)
        ctx = SimpleNamespace(
            verified_subject=None, solver_unverified=None, user_message_content="", worked=None
        )
        return cast(
            FinalizeState,
            SimpleNamespace(
                text=reply,
                server_text=False,
                was_cancelled=False,
                settings=SimpleNamespace(stem_solve_timeout_seconds=10.0),
                ctx=ctx,
            ),
        )

    executor = SimpleNamespace(can_start_now=lambda lane="solve": False)
    monkeypatch.setattr(sympy_executor, "get_sympy_executor", lambda: executor)
    assert "1000 ÷ 20 = 50 turns" in asyncio.run(finalize_subjects.check_working(state(True)))
    assert asyncio.run(finalize_subjects.check_working(state(False))) == reply


@pytest.mark.parametrize(
    ("reply", "fixed"),
    [
        # Review of #2717: the slip carried into the next sum in a sentence.
        (
            "The net force is 24.5 − 8.5 = 16.5 N, so a = 16.5 ÷ 5 = 3.30 m/s².",
            "The net force is 24.5 − 8.5 = 16.0 N, so a = 16.0 ÷ 5 = 3.20 m/s².",
        ),
    ],
)
def test_prose_slip_is_carried_into_the_sums_after_it(reply: str, fixed: str) -> None:
    assert put_right(reply, "")[0] == fixed


@pytest.mark.parametrize("reply", ["So 2³² − 1 = 4294967295.", "Au total 800 + 700 = 1 500 €."])
def test_prose_powers_and_spaced_thousands_are_read_whole(reply: str) -> None:
    assert put_right(reply, "") == (reply, None)


@pytest.mark.parametrize(
    "reply",
    [
        # Review 2 of #2717: none of these is a slip to put right.
        "You need 130 ÷ 40 = 4 buses.",
        "47 ÷ 6 = 7 boxes, with 5 left over.",
        "19 ÷ 5 = 3 remainder 4",
        "Insgesamt 1.500 + 500 = 2.000 Euro.",
        "So sin 30 × 2 = 1.",
        "Read pages 10-20 = 11 pages.",
        "3 + 3 + 3 + 3 = 4 x 3.",
        "True or false: 7 × 8 = 54?",
    ],
)
def test_prose_counts_functions_ranges_questions_and_dot_thousands_stay(reply: str) -> None:
    assert put_right(reply, "") == (reply, None)


def test_a_prose_slip_said_again_after_it_is_named() -> None:
    text, note = put_right("The net force is 24.5 − 8.5 = 16.5 N, so **16.5 N** is the answer.", "")
    assert text.startswith("The net force is 24.5 − 8.5 = 16.0 N")
    assert note is not None and note.startswith("Check this step")


def test_a_wrong_sum_quoted_beside_its_right_value_stands() -> None:
    reply = "Many students compute 3 + 4 × 2 = 14, but the correct answer is 11."
    assert checked_sums(reply, "") == reply


@pytest.mark.wall_clock
def test_a_long_run_of_operators_is_read_quickly() -> None:
    import time

    started = time.monotonic()
    checked_sums("1 + " * 4000, "")
    assert time.monotonic() - started < 1.0
