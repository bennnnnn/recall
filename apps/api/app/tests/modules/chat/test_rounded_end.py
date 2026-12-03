"""The working's last line ends on the card's rounding: ``t = 4.82488 s ≈ 4.82 s``."""

from __future__ import annotations

import pytest

from app.modules.chat.rounded_end import rounded_ends
from app.modules.chat.worked.card_numbers import card_numbers, cards_again
from app.modules.chat.worked.card_working import line_value
from app.services.stem.rounding_rule import RULE, Precision


def _card(value: str, verified: str = "true") -> str:
    return f"```answer\nverified: {verified}\n{value}\n```"


@pytest.mark.parametrize(
    ("line", "card", "ended"),
    [
        # The owner's phone, 2026-11-23: the working's 4.82488 s beside a card of 4.82 s.
        (
            r"$t = \frac{20}{4.145} = 4.82488\ \text{s}$",
            r"t = 4.82\ \text{s}",
            r"$t = \frac{20}{4.145} = 4.82488\ \text{s} \approx 4.82\ \text{s}$",
        ),
        (
            r"$h = 98.8078\,\mathrm{m}$",
            r"h = 98.81\,\mathrm{m}",
            r"$h = 98.8078\,\mathrm{m} \approx 98.81\,\mathrm{m}$",
        ),
        # A chemistry card in its data's significant figures.
        (
            r"$c = \frac{0.0500}{0.3853} = 0.12976\,\mathrm{M}$",
            r"c = 0.1298\,\mathrm{M}",
            r"$c = \frac{0.0500}{0.3853} = 0.12976\,\mathrm{M} \approx 0.1298\,\mathrm{M}$",
        ),
        # The line's own sign and unit spelling; a card with no name.
        (r"$a = -3.4667\ \text{m/s}^2$", r"-3.47\ \text{m/s}^2", None),
        # A power of ten whose mantissa the line rounds to.
        (
            r"$P = 109324.04\,\mathrm{Pa}$",
            r"P = 1.09 \times 10^{5}\,\mathrm{Pa}",
            r"$P = 109324.04\,\mathrm{Pa} \approx 1.09 \times 10^{5}\,\mathrm{Pa}$",
        ),
        (r"$x = 2.2360679$", "x = 2.24", r"$x = 2.2360679 \approx 2.24$"),
    ],
)
def test_the_last_line_ends_on_the_cards_rounding(line: str, card: str, ended: str | None) -> None:
    reply = f"**Substitution**\n\n{line}\n\n**Answer**\n\n{_card(card)}"
    expected = ended or line[:-1] + r" \approx -3.47\ \text{m/s}^2$"
    assert rounded_ends(reply) == reply.replace(line, expected)


def test_display_maths_ends_on_the_rounding_too() -> None:
    reply = f"$$\nh = 98.8078\\,\\mathrm{{m}}\n$$\n\n{_card(r'h = 98.81\,\mathrm{m}')}"
    assert r"h = 98.8078\,\mathrm{m} \approx 98.81\,\mathrm{m}" in rounded_ends(reply)
    bracketed = f"\\[t = 4.82488\\ \\text{{s}}\\]\n\n{_card(r't = 4.82\ \text{s}')}"
    assert r"\[t = 4.82488\ \text{s} \approx 4.82\ \text{s}\]" in rounded_ends(bracketed)


@pytest.mark.parametrize(
    ("line", "card"),
    [
        # Already the card's number: nothing rounds.
        (r"$t = 4.82\ \text{s}$", r"t = 4.82\ \text{s}"),
        # A disagreement is another pass's: 4.91 never rounds to 4.82.
        (r"$t = 4.91372\ \text{s}$", r"t = 4.82\ \text{s}"),
        # Already rounding, the model's own "≈".
        (r"$t = 4.82488\ \text{s} \approx 4.82\ \text{s}$", r"t = 4.82\ \text{s}"),
        (r"$t = 4.82488\,\mathrm{s} ≈ 4.82\,\mathrm{s}$", r"t = 4.82\,\mathrm{s}"),
        # Money is exact to the cent; a pH keeps its concentration's figures.
        (r"$A = \$1234.5678$", r"A = \$1234.57"),
        (r"$\mathrm{pH} = 2.30103$", r"\mathrm{pH} = 2.30"),
        # Several values, an expression.
        (r"$x = 2.2360679$", "x = 2.24 or x = -2.24"),
        (r"$x = 2.2360679$", r"x = \sqrt{5}"),
        # A power of ten whose mantissa is not the line's.
        (r"$P = 109324.04\,\mathrm{Pa}$", r"P = 1.12 \times 10^{5}\,\mathrm{Pa}"),
        # Another unit, another quantity's name.
        (r"$t = 4.82488\ \text{min}$", r"t = 4.82\ \text{s}"),
        (r"$v_y = 3.2141\ \text{m/s}$", r"v_x = 3.21\ \text{m/s}"),
        # A count rounded as the question needs: 3.75 buses is 4.
        (r"$n = 3.75$", "n = 4"),
        # Not the line's own number alone: a word before it.
        (r"$t = \text{about }4.82488\ \text{s}$", r"t = 4.82\ \text{s}"),
    ],
)
def test_the_line_is_left_alone(line: str, card: str) -> None:
    reply = f"{line}\n\n{_card(card)}"
    assert rounded_ends(reply) == reply


def test_a_rounding_the_line_writes_takes_the_cards_number() -> None:
    """Review, #2577: the model's "\\approx 25.4 m" over a card the rule writes 25.39 m was
    the same two answers again; the line's rounding is the card's."""
    line = r"$h = 25.3874\ \text{m} \approx 25.4\ \text{m}$"
    reply = f"{line}\n\n{_card(r'h = 25.39\ \text{m}', 'false')}"
    assert rounded_ends(reply) == reply.replace("25.4\\ ", "25.39\\ ", 1)
    # A rounding in another unit, or of the other sign, is not the card's to change.
    for other in (r"\approx 2.54\ \text{cm}", r"\approx -25.4\ \text{m}"):
        odd = f"$h = 25.3874\\ \\text{{m}} {other}$\n\n{_card(r'h = 25.39\ \text{m}')}"
        assert rounded_ends(odd) == odd


@pytest.mark.parametrize(
    ("line", "ended"),
    [
        # Review, #2577: the unit on one side only, either side; the line ends on 4.82 s.
        (
            r"$t = 4.82488\,\mathrm{s} \approx 4.8$",
            r"$t = 4.82488\,\mathrm{s} \approx 4.82\,\mathrm{s}$",
        ),
        (
            r"$t = 4.82488 \approx 4.8\,\mathrm{s}$",
            r"$t = 4.82488 \approx 4.82\,\mathrm{s}$",
        ),
        # The card's number with no unit written: the unit is added.
        (
            r"$t = 4.82488\,\mathrm{s} \approx 4.82$",
            r"$t = 4.82488\,\mathrm{s} \approx 4.82\,\mathrm{s}$",
        ),
    ],
)
def test_a_unit_on_one_side_of_the_rounding_is_both_sides(line: str, ended: str) -> None:
    reply = f"{line}\n\n{_card(r't = 4.82\,\mathrm{s}', 'false')}"
    assert rounded_ends(reply) == reply.replace(line, ended)


def test_a_heading_naming_the_card_is_no_working() -> None:
    """Review, #2577: "**Answer for $t$**" between the working and the card; its $t$ was read
    as the working's last line."""
    reply = r"$t = 4.82488\ \text{s}$" + "\n\n**Answer for $t$**\n\n" + _card(r"t = 4.82\ \text{s}")
    done = rounded_ends(reply)
    assert r"$t = 4.82488\ \text{s} \approx 4.82\ \text{s}$" in done
    assert "**Answer for $t$**" in done


def test_only_headings_may_stand_between_the_line_and_the_card() -> None:
    sentence = (
        r"$t = 4.82488\ \text{s}$" + "\n\nSo the ball lands after that.\n\n" + _card("t = 4.82 s")
    )
    assert rounded_ends(sentence) == sentence
    stop = r"The time is $t = 4.82488\ \text{s}$." + "\n\n" + _card(r"t = 4.82\ \text{s}")
    assert r"4.82488\ \text{s} \approx 4.82\ \text{s}$." in rounded_ends(stop)


def test_each_part_pairs_with_its_own_line() -> None:
    reply = (
        "**(a)**\n\n"
        r"$t = 4.82488\ \text{s}$"
        "\n\n" + _card(r"t = 4.82\ \text{s}") + "\n\n**(b)**\n\n"
        r"$d = 98.8078\,\mathrm{m}$"
        "\n\n" + _card(r"d = 98.81\,\mathrm{m}") + "\n\n**(c)**\n\n"
        r"$v = 20.5\ \text{m/s}$"
        "\n\n" + _card(r"v = 20.50\ \text{m/s}")
    )
    done = rounded_ends(reply)
    assert r"4.82488\ \text{s} \approx 4.82\ \text{s}$" in done
    assert r"98.8078\,\mathrm{m} \approx 98.81\,\mathrm{m}$" in done
    # 20.5 is 20.50: the card adds a zero, it rounds nothing.
    assert r"$v = 20.5\ \text{m/s}$" in done


def test_a_picture_between_the_line_and_the_card_parts_them() -> None:
    reply = r"$t = 4.82488\ \text{s}$" + "\n\n```graph\n{}\n```\n\n" + _card("t = 4.82 s")
    assert rounded_ends(reply) == reply


def test_the_card_number_pass_still_reads_the_unrounded_value() -> None:
    """A saved reply's line ends on its rounding; the card's numbers and a follow-up's
    precision are still read from the value before it."""
    line = r"t = 4.82488\ \text{s} \approx 4.82\ \text{s}"
    reached = line_value(line)
    assert reached is not None and float(reached.value) == pytest.approx(4.82488)
    reply = f"${line}$\n\n{_card(r't = 4.82\ \text{s}', 'false')}"
    assert card_numbers(reply, RULE) == reply
    again = cards_again(reply, Precision(places=4))
    assert again is not None and "4.8249" in again[0][1]


def test_a_rounding_on_its_own_row_still_leaves_the_value_above_it() -> None:
    """The calculation layout sets a chain with no unit one state per row: "mu = 0.404026"
    then "mu \\approx 0.404". A follow-up's precision still reads 0.404026, and the pass
    leaves the rows alone."""
    reply = "$\\mu = 0.404026$  \n$\\mu \\approx 0.404$\n\n" + _card("0.404", "false")
    assert rounded_ends(reply) == reply
    again = cards_again(reply, Precision(figures=5))
    assert again is not None and "0.40403" in again[0][1]


def test_the_pass_runs_once_the_cards_numbers_are_final() -> None:
    from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES

    names = [finalize_pass.name for finalize_pass in FINALIZE_PASSES]
    # Only the row that reaches the card's value (``evaluated_end``) comes between them.
    between = names[names.index("card_numbers") + 1 : names.index("rounded_end")]
    assert between == ["evaluated_end"]


def test_rounding_twice_changes_nothing() -> None:
    reply = r"$t = 4.82488\ \text{s}$" + "\n\n" + _card(r"t = 4.82\ \text{s}")
    once = rounded_ends(reply)
    assert rounded_ends(once) == once != reply


_SMALL = "$t = 4.82488 \\times 10^{-3}\\,\\mathrm{s}$"


@pytest.mark.parametrize(
    ("card", "ended"),
    [
        (
            r"t = 4.82 \times 10^{-3}\,\mathrm{s}",
            "$t = 4.82488 \\times 10^{-3}\\,\\mathrm{s} \\approx 4.82 \\times 10^{-3}\\,\\mathrm{s}$",
        ),
        # TeX's spacing around the times sign is the card number's own (review of #2592).
        (
            r"t = 4.82\,\times\,10^{-3}\,\mathrm{s}",
            "$t = 4.82488 \\times 10^{-3}\\,\\mathrm{s} \\approx 4.82\\,\\times\\,10^{-3}\\,\\mathrm{s}$",
        ),
        # Prose's spellings are no line of maths: the line is left as it is (card_numbers,
        # before this pass, writes every card in TeX).
        (r"t = 4.82 × 10^-3\,\mathrm{s}", None),
        (r"t = 4.82 x 10^-3\,\mathrm{s}", None),
        (r"t = 4.82*10^-3\,\mathrm{s}", None),
        (r"t = 4.82 × 10⁻³\,\mathrm{s}", None),
        (r"t = 4.82e-3\,\mathrm{s}", None),
        # Another power: no rounding of the line.
        (r"t = 4.82 \times 10^{13}\,\mathrm{s}", None),
    ],
)
def test_a_card_in_powers_of_ten_ends_the_line_only_in_tex(card: str, ended: str | None) -> None:
    reply = f"{_SMALL}\n\n{_card(card)}\n"
    assert rounded_ends(reply) == (reply if ended is None else reply.replace(_SMALL, ended))


@pytest.mark.parametrize(
    ("closing", "said"),
    [
        # The CaCO₃ walkthrough (W6): the closing line said 250.225 under a card of 250 g.
        (
            "The mass of $2.5$ moles of calcium carbonate is **$250.225$ grams**.",
            "The mass of $2.5$ moles of calcium carbonate is **$250$ grams**.",
        ),
        ("So about 250.2 g of it.", "So about 250 g of it."),
        # Another value (the 2.5 mol, a 100.09 molar mass, 250.4 g that is no rounding of
        # the working's 250.225) is no saying of the card (review of #2710).
        (
            "From 2.5 mol at 100.09 g/mol, not 250.4 g.",
            "From 2.5 mol at 100.09 g/mol, not 250.4 g.",
        ),
        # A power of ten, a thousands comma, a table row, an equation's own result: left as
        # written (review of #2710).
        ("About $250.23 \\times 10^{0}$ g.", "About $250.23 \\times 10^{0}$ g."),
        ("Not 1,250.23 g.", "Not 1,250.23 g."),
        ("So $m = 2.5 \\times 100.09 = 250.225$ g.", "So $m = 2.5 \\times 100.09 = 250.225$ g."),
        # A check that puts the value back into the formula works with its own digits.
        ("**Check** $4 \\times 250.225 = 1000.9$", "**Check** $4 \\times 250.225 = 1000.9$"),
        ("Run `print(250.225)`.", "Run `print(250.225)`."),
        # A list's marker is no minus sign.
        ("- 250.225 g of calcium carbonate", "- 250 g of calcium carbonate"),
        ("| m | 250.225 g |", "| m | 250.225 g |"),
        # Said as the card says it: left as written.
        ("That is 250 g.", "That is 250 g."),
    ],
)
def test_the_closing_lines_say_the_last_card_s_number(closing: str, said: str) -> None:
    head = "$m = 250.225\\,\\mathrm{g}$\n\n**Answer**\n\n" + _card("m = 250\\,\\mathrm{g}", "false")
    shown = rounded_ends(f"{head}\n\n{closing}")
    assert shown.endswith(f"\n\n{said}")


def test_with_no_working_value_the_closing_lines_stand() -> None:
    head = "$m = 2.5 \\times 100.09$\n\n**Answer**\n\n" + _card("m = 250\\,\\mathrm{g}", "false")
    text = f"{head}\n\nIt is 250.225 g."
    assert rounded_ends(text) == text


def test_a_negative_card_s_closing_value_keeps_its_sign() -> None:
    head = "$q = -54.34\\,\\mathrm{kJ/mol}$\n\n**Answer**\n\n" + _card(
        "-54\\,\\mathrm{kJ/mol}", "false"
    )
    assert rounded_ends(f"{head}\n\nAbout -54.3 kJ/mol, or 54.3 kJ released.").endswith(
        "About -54 kJ/mol, or 54.3 kJ released."
    )
