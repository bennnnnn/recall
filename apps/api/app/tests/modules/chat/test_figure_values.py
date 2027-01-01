"""A figure's labelled values held to the reply beside it (QA, 2026-12-17: a follow-up that
changed the problem was drawn with the old values)."""

from __future__ import annotations

import json
import time

import pytest

from app.modules.chat.figure_values import contradicts_the_reply


def _fence(*labels: str) -> str:
    vectors = [{"label": label} for label in labels]
    return (
        "```simulation\n" + json.dumps({"type": "projectile_motion", "vectors": vectors}) + "\n```"
    )


@pytest.mark.parametrize(
    ("labels", "reply", "line"),
    [
        # The legs doubled; the triangle kept 3 cm and 4 cm.
        (
            ("3 cm", "4 cm"),
            "$c_2^2 = 6^2 + 8^2$, so $c_2 = 10\\,\\mathrm{cm}$ for 6 cm and 8 cm.",
            "Check with Pythagoras?",
        ),
        # The range doubled to 6 m; the scene still lands at R = 3 m.
        (
            ("R = 3 m", "h = 5 m"),
            "Now $R = 6 \\times 1 = 6\\,\\mathrm{m}$, twice the previous 3 m.",
            "Double the speed?",
        ),
        # The object moved inside the focal length; the rays are the old 30 cm case.
        (
            ("dₒ = 30 cm", "dᵢ = 15 cm"),
            "With $d_o = 5$ cm and $f = 10$ cm, $d_i = -10\\,\\mathrm{cm}$.",
            "Inside the focal length?",
        ),
        # A name the reply gives zero: zero is a value, not "none given".
        (
            ("v = 3 m/s",),
            "It left at $u = 3$ m/s; at the top $v = 0\\,\\mathrm{m/s}$.",
            "At the top?",
        ),
        # g = 9.81 in the picture, g = 10 in the reply: 10.4 m for its 10.0 m.
        (("R = 10.4 m",), "It lands $R = 10.0$ m out.", "How far?"),
    ],
)
def test_contradicts_the_reply_a_stale_figure(
    labels: tuple[str, ...], reply: str, line: str
) -> None:
    assert contradicts_the_reply(_fence(*labels), reply, line)


@pytest.mark.parametrize(
    ("labels", "reply", "line"),
    [
        # A value the reply never wrote beside ones it did: a resultant's 4 m.
        (("6 m", "2 m", "R = 4 m"), "$d_1 = 6\\,\\mathrm{m}$, $d_2 = 2\\,\\mathrm{m}$", ""),
        # An explanation with no values keeps its picture, whatever the replies before said.
        (("dₒ = 30 cm", "dᵢ = 15 cm"), "The rays cross below the axis.", "Why below?"),
        (("R = 3 m", "h = 5 m"), "Gravity only pulls down.", "Why the curve?"),
        # A size of a signed value, left positive.
        (("4 m/s", "2 m/s"), "$v_1 = -4\\,\\mathrm{m/s}$, $v_2 = 2\\,\\mathrm{m/s}$", ""),
        # Rounded otherwise: 10.1 for 10.10, and lengths spelled out.
        (("R = 10.10 m", "h = 20 m"), "It lands 10.1 m out after falling 20 metres.", ""),
        # The reply rounds coarser than the label: 2.02 s is its 2.0 s.
        (("t = 2.02 s", "h = 20 m"), "It lands after $t \\approx 2.0$ s from 20 m.", ""),
        # A new problem told in words (an earlier one had F = 12 N): its own figure stays.
        (
            ("F = 20 N", "4 kg"),
            "A 20 N push on the 4 kg box gives $a = 20/4 = 5\\,\\mathrm{m/s^2}$.",
            "A 20 N force pushes a 4 kg box. Its acceleration?",
        ),
        (("c = 12.81 cm",), "The hypotenuse is about 12.8 cm.", ""),
        # A zero this reply states is the figure's zero (an earlier reply's 10 m/s holds nothing).
        (("v = 0 m/s",), "At the top $v = 0\\,\\text{m/s}$.", "And at the top?"),
        # A decimal comma is a decimal point (fr, es, pt, ru, tr).
        (
            ("3.5 cm", "4.5 cm"),
            "Les côtés mesurent 3,5 cm et 4,5 cm, donc l'aire vaut 7,875 cm².",
            "",
        ),
        (("1000 m",), "The track is 1,000 m long.", ""),
        # A formula with no value ends at the next statement's name: R never takes F₁'s 3 N
        # (review of #3106).
        (
            ("R = 5 N", "3 N", "4 N"),
            "The resultant is $R = \\sqrt{F_1^2 + F_2^2}$ with $F_1 = 3\\,\\mathrm{N}$ and "
            "$F_2 = 4\\,\\mathrm{N}$, which gives 5 N.",
            "Two forces of 3 N and 4 N act at right angles. Find the resultant.",
        ),
        # An operator before a name keeps it in the chain: R's value is the chain's 5 N.
        (("R = 5 N",), "$R = F_1 + F_2 = 5\\,\\mathrm{N}$", ""),
    ],
)
def test_contradicts_the_reply_keeps_a_figure_of_the_replys_values(
    labels: tuple[str, ...], reply: str, line: str
) -> None:
    assert not contradicts_the_reply(_fence(*labels), reply, line)


def test_contradicts_the_reply_a_figure_without_values_holds_nothing() -> None:
    assert not contradicts_the_reply(_fence("A", "θ"), "It is 6 cm long.", "")


@pytest.mark.wall_clock
def test_contradicts_the_reply_reads_a_long_chain_once() -> None:
    """Each "=" of a chain read once: a lazy repeat of "… =" read 2^n ways (review, #3109)."""
    chain = "x = " + " = ".join(["2 + 3"] * 200) + " = and on"
    started = time.perf_counter()
    assert not contradicts_the_reply(_fence("x = 5 m"), chain, "")
    assert time.perf_counter() - started < 0.01


@pytest.mark.wall_clock
def test_contradicts_the_reply_reads_a_spaced_chain_with_no_unit_once() -> None:
    """TeX spaces around each "=" and no unit at the end (review of #3109): read once."""
    chain = "$x \\;=\\; " + " \\;=\\; ".join(["a"] * 200) + " \\;=\\; 5$"
    started = time.perf_counter()
    assert not contradicts_the_reply(_fence("x = 5 m"), chain, "")
    assert time.perf_counter() - started < 0.01


def test_caption_text_compares_only_visible_measurements() -> None:
    data = {
        "type": "schematic",
        "schematic": {"captions": [{"text": "5 pc"}]},
        "metadata": {"text": "10 pc"},
    }
    fence = "```simulation\n" + json.dumps(data) + "\n```"
    assert contradicts_the_reply(fence, "The distance is 10 pc.", "Draw it.")
    assert not contradicts_the_reply(fence, "The distance is 5 pc.", "Draw it.")


@pytest.mark.parametrize(
    ("symbol", "unit", "factor"), [("p", "arcsec", 2), ("F", "N", 3), ("x", "m", 5)]
)
def test_multiple_of_a_variable_is_not_an_assignment(symbol: str, unit: str, factor: int) -> None:
    single = f"{symbol} = 1 {unit}"
    multiple = f"{factor}{symbol} = {factor} {unit}"
    assert not contradicts_the_reply(
        _fence(single, multiple), single + " and " + multiple, "Draw it."
    )
    assert contradicts_the_reply(
        _fence(single, multiple), f"{symbol} = {factor} {unit}", "Draw it."
    )


@pytest.mark.parametrize(
    ("label", "same", "wrong"),
    [
        ("0.90 m", "90 cm", "91 cm"),
        ("1.25 kΩ", "1250 Ω", "1250 MΩ"),
        ("10.0 cm²", "1000 mm²", "100 mm²"),
        ("3.00 mA", "3000 µA", "3 A"),
        ("2.00 m³", "2000000 cm³", "2000 cm³"),
    ],
)
def test_compare_the_same_quantity_across_prefixes(label: str, same: str, wrong: str) -> None:
    assert not contradicts_the_reply(_fence(f"x = {label}"), f"x = {same}", "")
    assert contradicts_the_reply(_fence(f"x = {label}"), f"x = {wrong}", "")


def test_mixed_units_in_one_drawing() -> None:
    assert not contradicts_the_reply(
        _fence("0.3 m", "0.9 m"), "At 1.2 m and 3.6 m the height is 90 cm.", "30 cm high"
    )
