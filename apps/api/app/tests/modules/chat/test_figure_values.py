"""A figure's labelled values held to the reply beside it (QA, 2026-12-17: a follow-up that
changed the problem was drawn with the old values)."""

from __future__ import annotations

import json

import pytest

from app.modules.chat.figure_values import contradicts_the_reply


def _fence(*labels: str) -> str:
    vectors = [{"label": label} for label in labels]
    return (
        "```simulation\n" + json.dumps({"type": "projectile_motion", "vectors": vectors}) + "\n```"
    )


@pytest.mark.parametrize(
    ("labels", "reply", "last_reply", "line"),
    [
        # The legs doubled; the triangle kept 3 cm and 4 cm.
        (
            ("3 cm", "4 cm"),
            "$c_2^2 = 6^2 + 8^2$, so $c_2 = 10\\,\\mathrm{cm}$ for 6 cm and 8 cm.",
            "",
            "Check with Pythagoras?",
        ),
        # The range doubled to 6 m; the scene still lands at R = 3 m.
        (
            ("R = 3 m", "h = 5 m"),
            "Now $R = 6 \\times 1 = 6\\,\\mathrm{m}$, twice the previous 3 m.",
            "",
            "Double the speed?",
        ),
        # An explanation with no numbers after that change: the reply before it named R = 6 m.
        (
            ("R = 3 m", "h = 5 m"),
            "Gravity only pulls down.",
            "Now $R = 6\\,\\mathrm{m}$.",
            "Why the curve?",
        ),
        # g = 9.81 in the picture, g = 10 in the replies: 10.10 m for 10 m.
        (
            ("R = 10.10 m", "h = 20 m"),
            "Both drop the same 20 m together.",
            "$d = 10\\ \\text{m}$",
            "Which lands first?",
        ),
        # The object moved inside the focal length; the rays are the old 30 cm case.
        (
            ("dₒ = 30 cm", "dᵢ = 15 cm"),
            "With $d_o = 5$ cm and $f = 10$ cm, $d_i = -10\\,\\mathrm{cm}$.",
            "",
            "Inside the focal length?",
        ),
    ],
)
def test_contradicts_the_reply_a_stale_figure(
    labels: tuple[str, ...], reply: str, last_reply: str, line: str
) -> None:
    assert contradicts_the_reply(_fence(*labels), reply, last_reply, line)


@pytest.mark.parametrize(
    ("labels", "reply", "last_reply"),
    [
        # A value the reply never wrote beside ones it did: a resultant's 4 m.
        (("6 m", "2 m", "R = 4 m"), "$d_1 = 6\\,\\mathrm{m}$, $d_2 = 2\\,\\mathrm{m}$", ""),
        # An explanation of the same problem, the values in the reply before it.
        (
            ("dₒ = 30 cm", "dᵢ = 15 cm"),
            "The rays cross below the axis.",
            "$d_o = 30$ cm, $d_i = 15\\,\\mathrm{cm}$",
        ),
        # A size of a signed value, left positive.
        (("4 m/s", "2 m/s"), "$v_1 = -4\\,\\mathrm{m/s}$, $v_2 = 2\\,\\mathrm{m/s}$", ""),
        # A reply with no values at all, and nothing named before it.
        (
            ("3 cm", "4 cm"),
            "The hypotenuse is opposite the right angle.",
            "The legs are 3 cm and 4 cm.",
        ),
        # Rounded otherwise: 10.1 for 10.10, and lengths spelled out.
        (("R = 10.10 m", "h = 20 m"), "It lands 10.1 m out after falling 20 metres.", ""),
    ],
)
def test_contradicts_the_reply_keeps_a_figure_of_the_replys_values(
    labels: tuple[str, ...], reply: str, last_reply: str
) -> None:
    assert not contradicts_the_reply(_fence(*labels), reply, last_reply, "")


def test_contradicts_the_reply_a_figure_without_values_holds_nothing() -> None:
    assert not contradicts_the_reply(_fence("A", "θ"), "It is 6 cm long.", None, "")
