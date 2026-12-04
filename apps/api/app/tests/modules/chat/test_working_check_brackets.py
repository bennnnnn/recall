"""A relation inside a bracket names a quantity; the step check never splits a line there.

stem-math-b#90 (2026-12-03): the binomial working "P(X=3) = 56 * 0.027 * 0.16807" was split
at the "=" of X=3, "3)" was read as a side, and a correct product got "Check this step:
56 * 0.027 * 0.16807 = 0), not 3)". A side the check cannot read whole is never checked.
"""

from __future__ import annotations

import pytest

from app.modules.chat.worked.statement_sides import statement_parts
from app.modules.chat.worked.tex_arithmetic import plain_arithmetic
from app.modules.chat.worked.working_cards import card_slips, card_value
from app.modules.chat.worked.working_check import working_note

# The reply as the model wrote it (stem-math-b#90), without the server's note.
_BINOMIAL = (
    "**Given**  \n$n = 8$  \n$p = 0.3$  \n$k = 3$\n\n**Required**  \n$P$ (probability of exactly "
    "3 heads)\n\n**Solution**\n\n**Binomial probability formula**  \n"
    "$P(X=k) = \\binom{n}{k}p^{k}(1-p)^{n-k}$\n\n**Substitution**  \n"
    "$P(X=3) = \\binom{8}{3}(0.3)^{3}(0.7)^{5}$  \n"
    "$P(X=3) = 56 \\times 0.027 \\times 0.16807$  \n$P(X=3) = 0.254122$\n\n**Answer**\n\n"
    "```answer\nP = 0.25\n```\n"
)
_QUESTION = (
    "A biased coin lands heads with probability 0.3. It is flipped 8 times. Find the "
    "probability of exactly 3 heads."
)


def test_a_correct_binomial_working_gets_no_note() -> None:
    assert working_note(_BINOMIAL, _QUESTION) is None


def test_a_slip_after_a_bracketed_name_is_still_found() -> None:
    slipped = _BINOMIAL.replace("56 \\times 0.027", "56 \\times 0.27")
    note = working_note(slipped, _QUESTION)
    assert note is not None
    assert "0)" not in note and "3)" not in note
    assert "2.541218" in note


@pytest.mark.parametrize(
    ("line", "sides"),
    [
        ("P(X=3) = 0.25", ["P(X=3)", "0.25"]),
        ("f(x=2) = 7 = 7", ["f(x=2)", "7", "7"]),
        ("P[X \\le 2] = 0.5", ["P[X \\le 2]", "0.5"]),
        ("y = 3 = 3", ["y", "3", "3"]),
    ],
)
def test_a_statement_splits_only_at_its_own_relations(line: str, sides: list[str]) -> None:
    parts, _starts = statement_parts(line, 0)
    assert [part.strip() for part in parts] == sides


@pytest.mark.parametrize("side", ["3)", "(2 + 3", "2) + (3"])
def test_a_side_with_unclosed_brackets_is_not_read(side: str) -> None:
    assert plain_arithmetic(side) is None


def test_a_card_of_a_bracketed_name_is_read() -> None:
    assert card_value("P(X=3) = 0.25") == ("P(X=3)", "0.25", False)


def test_a_card_of_a_bracketed_name_is_held_to_its_working() -> None:
    """Review of #2790: the card check split at every "=" too, so a wrong card under a
    bracketed name was never held to the working's last expression."""
    reply = (
        "**Substitution**  \n$P(X=3) = 56 \\times 0.027 \\times 0.16807$\n\n"
        "**Answer**\n\n```answer\nP(X=3) = 0.35\n```\n"
    )
    slips = card_slips(reply)
    assert len(slips) == 1
    right = card_slips(reply.replace("0.35", "0.25"))
    assert right == []


def test_a_wrong_card_of_a_bracketed_name_is_set_to_its_working() -> None:
    """Review of #2790: with the working's last line a plain value, the card is held to the
    chain, which named no "P(X=3)" and so tied the card to nothing."""
    from app.modules.chat.worked.working_pass import checked_working

    wrong = _BINOMIAL.replace("P = 0.25", "P(X=3) = 0.35")
    out = checked_working(wrong, _QUESTION, school=True, laid_out=True, decimal_comma=False)
    assert "P(X=3) = 0.35" not in out
    assert "P(X=3) = 0.25" in out
    right = _BINOMIAL.replace("P = 0.25", "P(X=3) = 0.25")
    kept = checked_working(right, _QUESTION, school=True, laid_out=True, decimal_comma=False)
    assert "P(X=3) = 0.25" in kept and "Check" not in kept


def _checked(reply: str) -> str:
    from app.modules.chat.worked.working_pass import checked_working

    return checked_working(reply, "", school=True, laid_out=True, decimal_comma=False)


def test_a_number_in_brackets_is_a_product_not_a_name() -> None:
    """Review of #2790 (Claude): "m(9.8) = 49" is m times 9.8; the card m = 6 is set to 5,
    as before this change."""
    reply = "**Substitution**  \n$m(9.8) = 49$\n\n**Answer**\n\n```answer\nm = 6\n```\n"
    out = _checked(reply)
    assert "m = 6" not in out and "m = 5" in out


def test_a_relation_inside_a_box_is_still_checked() -> None:
    """Review of #2790 (Claude): a boxed statement's braces wrap it, they name nothing, so
    its slip is still found."""
    note = working_note("**Working**\n$\\boxed{d = 2.5 \\times 3.1 = 7.95}$\n", "")
    assert note is not None and "7.75" in note


@pytest.mark.parametrize("head", ["P(X=3)", "v(t)", "f(x=2)", "v_{y}"])
def test_a_name_with_a_letter_or_a_relation_in_brackets_names_a_value(head: str) -> None:
    from app.modules.chat.worked.statement_sides import names_a_value
    from app.modules.chat.worked.working_check import NAME

    assert names_a_value(head, NAME)


@pytest.mark.parametrize("head", ["m(9.8)", "T(4)", "2(3)"])
def test_a_number_in_brackets_names_no_value(head: str) -> None:
    from app.modules.chat.worked.statement_sides import names_a_value
    from app.modules.chat.worked.working_check import NAME

    assert not names_a_value(head, NAME)


@pytest.mark.parametrize("card", ["x = \\boxed{12}\\ \\text{m}", "x = \\mathbf{12}\\,\\text{m}"])
def test_a_wrapped_card_with_a_unit_is_never_spliced(card: str) -> None:
    """Review of #2790 (Claude, round 3): the card's value was read unwrapped, not found in
    the card, and the card was spliced into itself ("…13erified: false…")."""
    reply = f"**Working**\n$x = 5 + 8$\n\n**Answer**\n\n```answer\n{card}\n```\n"
    out = _checked(reply)
    assert out.count("erified") <= 1
    assert out.count("```answer") == 1


@pytest.mark.parametrize(
    "line",
    [
        "$\\boxed{a = 2 \\times 3 = 6, b = 2 \\times 6 = 13}$",
        "$(x = 2 \\times 3 = 7)$",
    ],
)
def test_a_box_of_statements_or_a_bracketed_statement_is_checked(line: str) -> None:
    assert working_note(f"**Working**\n{line}\n", "") is not None
