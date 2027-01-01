"""The capacitor schematic belongs to exactly one fully specified DC bank."""

import json

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences

_SERIES = "Capacitors of 3 μF and 6 μF are connected in series across 12 V. Find each voltage and draw the circuit."


@pytest.mark.parametrize(
    ("question", "wiring", "labels", "supply"),
    [
        (_SERIES, "series", ["3 µF", "6 µF"], "12 V"),
        (
            "A 0.002 mF capacitor and a 4000 nF capacitor are wired in parallel to a 9 V battery. Draw it.",
            "parallel",
            ["2 µF", "4 µF"],
            "9 V",
        ),
        (
            "A 12 V supply powers two capacitors, 2 µF and 4 µF, in series. Draw it.",
            "series",
            ["2 µF", "4 µF"],
            "12 V",
        ),
        (
            "Two capacitors, each of capacitance 2 µF, are in series across 12 V. Draw the circuit.",
            "series",
            ["2 µF"] * 2,
            "12 V",
        ),
        (
            "A 3 µF capacitor is connected in series with a 6 µF capacitor across 12 V. Draw it.",
            "series",
            ["3 µF", "6 µF"],
            "12 V",
        ),
        (
            "Three 2 µF capacitors are in series across 12 V. Draw the circuit.",
            "series",
            ["2 µF"] * 3,
            "12 V",
        ),
        (
            "Capacitors of 1 nF, 2 nF, 3 nF and 4 nF are in parallel across 5 V. Draw.",
            "parallel",
            ["1 nF", "2 nF", "3 nF", "4 nF"],
            "5 V",
        ),
    ],
)
def test_bank(question: str, wiring: str, labels: list[str], supply: str) -> None:
    (fence,) = problem_fences([], question, [], True)
    diagram = json.loads(fence.splitlines()[1])["circuit"]
    assert diagram["source"] == {"kind": "battery", "label": supply}
    assert "current" not in diagram
    assert diagram["load"] == {
        wiring: [
            {"part": "capacitor", "label": f"C{i} = {label}"}
            for i, label in zip("₁₂₃₄", labels, strict=False)
        ]
    }
    assert not problem_fences([], question, [], False)
    assert not problem_fences([], question, ["A previous supply."], True)


@pytest.mark.parametrize(
    "setup",
    [
        "Three capacitors of 3 μF and 6 μF in series across 12 V",
        "Capacitors of 3 μF and 6 μF in series with a resistor across 12 V",
        "Capacitors of 3 μF and 6 μF in series with a switch across 12 V",
        "Capacitors of 3 μF and 6 μF in series, the first has a drop of 12 V",
        "Capacitors of 3 μF and 6 μF in series across 12 V AC",
        "Capacitors of 3 μF and 6 μF in parallel with a 1 μF capacitor in series across 12 V",
        "Capacitors of 3 μF and 6 μF in series across 12 V or 24 V",
        "Capacitors of 3 μF and 6 μF across 12 V",
        "Capacitors of 3 μF and 6 μF in parallel",
        "Capacitors of 3 μF and 0 μF in parallel across 5 V",
        "A 2 μF capacitor and a 4 μF capacitor and a capacitor in parallel across 5 V",
        "Five 2 μF capacitors in parallel across 5 V",
        "Capacitors of 1, 2 and 3 μF in series across 12 V",
        "Capacitors of 3 μF and 6 μF in series across 12 V. The second is shorted",
        "Capacitors of 3 μF and 6 μF in series across 12 V. The first is removed",
        "Seven 2 μF capacitors in series across 5 V",
    ],
)
def test_incomplete_bank(setup: str) -> None:
    assert not problem_fences([], setup + ". Draw the circuit.", [], True)


@pytest.mark.parametrize(
    ("question", "drawn"),
    [
        (
            "Capacitors of 3 µF and 6 µF are connected in series. A 12 V battery is connected across the first capacitor. Draw the circuit.",
            False,
        ),
        (
            "Capacitors of 3 µF and 6 µF are connected in series across 12 V sinusoidal supply. Draw the circuit.",
            False,
        ),
        (
            "Capacitors of 3 µF and 6 µF are connected in series across a 12 V battery. Draw the circuit.",
            True,
        ),
    ],
)
def test_only_a_steady_supply_across_the_whole_bank_is_drawn(question: str, drawn: bool) -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    assert bool(problem_fences([], question, [], True)) is drawn
