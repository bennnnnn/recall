"""Single-stage capacitor voltage curves at the chat boundary."""

import json
import math

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences

_CHARGE = "An uncharged 100 μF capacitor is connected through 20 kΩ to a 12 V supply. Plot capacitor voltage against time and find the voltage at 2 seconds."
_FALL = "A 100 μF capacitor initially at 12 V discharges through 20 kΩ. Find its voltage after 2 seconds and plot voltage versus time."
_SHORT = "A 2 μF capacitor initially at 5 V discharges through 500 Ω. Plot capacitor voltage vs time for 3 ms. Find the final voltage."


@pytest.mark.parametrize(
    ("question", "initial", "supply", "tau", "end", "unit"),
    [
        (_CHARGE, 0, 12, 2, 2, "seconds"),
        (_FALL, 12, 0, 2, 2, "seconds"),
        (_SHORT, 5, 0, 1, 3, "ms"),
    ],
)
def test_voltage_curve(
    question: str, initial: int, supply: int, tau: int, end: int, unit: str
) -> None:
    (fence,) = problem_fences([], question, [], True)
    assert fence.startswith("```graph")
    graph = json.loads(fence.splitlines()[1])
    assert graph["x_label"] == f"t ({unit})"
    assert graph["y_label"] == "V (V)"
    points = graph["points"]
    assert points[0] == [0, initial]
    assert points[-1][0] == end
    assert len(points) > 40
    # The fence rounds both axes to six significant figures independently.
    for index, (t, v) in enumerate(points):
        at = end * index / (len(points) - 1)
        assert t == pytest.approx(at, rel=5e-6, abs=1e-6)
        expected = supply + (initial - supply) * math.exp(-at / tau)
        assert v == pytest.approx(expected, rel=5e-6, abs=1e-6)
    assert not problem_fences([], question, ["Earlier setup."], True)
    assert not problem_fences([], question, [], False)


@pytest.mark.parametrize(
    "question",
    [
        _CHARGE.replace("uncharged", "partially charged"),
        _CHARGE.replace("uncharged", "precharged").replace("connected", "charging"),
        _CHARGE.replace("uncharged", "").replace("connected", "charging"),
        _CHARGE.replace("at 2 seconds", ""),
        _CHARGE.replace("20 kΩ", "20 kΩ and 2 kΩ"),
        _CHARGE.replace("capacitor voltage", "resistor voltage"),
        _CHARGE.replace("voltage against time", "current against time"),
        _CHARGE.replace("12 V supply", "12 V target"),
        _CHARGE.replace("12 V supply", "12 V supply, but the switch stays open"),
        _CHARGE.replace("capacitor voltage", "supply voltage"),
        _CHARGE.replace("capacitor voltage", "the resistor's voltage"),
        _FALL.replace("initially at 12 V discharges", "discharges to 12 V"),
        _FALL.replace("discharges", "charges then discharges"),
        _SHORT.replace("500 Ω", "0 Ω"),
        _SHORT.replace("for 3 ms", "with a time constant of 3 ms"),
    ],
)
def test_no_invented_curve(question: str) -> None:
    assert not problem_fences([], question, [], True)


@pytest.mark.parametrize(
    "state", ["precharged", "partially charged", "initially charged", "half-charged"]
)
def test_stored_charge_invalidates_the_zero_start_law(state: str) -> None:
    from app.modules.physics import extract_physics_intent

    setup = f"A {state} 100 μF capacitor is charging through 20 kΩ from a 12 V supply."
    question = setup + " Find the capacitor voltage after 2 seconds."
    assert extract_physics_intent(question) is None
    assert not problem_fences([], setup + " Plot voltage vs time for 2 seconds.", [], True)
    empty = extract_physics_intent(question.replace(state, "initially uncharged"))
    assert empty and empty.physics_op == "capacitor_charging_voltage"


@pytest.mark.parametrize(
    "question",
    [
        _CHARGE.replace("capacitor voltage against time", "V against t"),
        _CHARGE.replace("and find the voltage at 2 seconds", "from 0 to 2 seconds"),
        _CHARGE + " Explain how the stored charge changes.",
        _CHARGE.replace("find the voltage", "find the current and the voltage"),
        _CHARGE.replace("An uncharged", "A").replace(
            "supply.", "supply. Its initial voltage is zero."
        ),
    ],
)
def test_the_same_charging_curve(question: str) -> None:
    (fence,) = problem_fences([], question, [], True)
    points = json.loads(fence.splitlines()[1])["points"]
    assert points[-1] == pytest.approx([2, 7.58545], rel=1e-5)


@pytest.mark.parametrize(
    ("initial", "empty"),
    [
        ("Its initial voltage is zero.", True),
        ("Its initial voltage is 0 V.", True),
        ("Its initial voltage is 0.5 V.", False),
        ("Its initial voltage is 3 V.", False),
        ("What is the stored charge?", None),
    ],
)
def test_the_initial_voltage_says_how_it_starts(initial: str, empty: bool | None) -> None:
    from app.modules.physics.catalog.capacitors import starts_empty

    assert starts_empty(f"a capacitor is charging. {initial}".lower()) is empty


@pytest.mark.parametrize(
    ("question", "drawn"),
    [
        (
            "A 100 μF capacitor with a non-zero initial voltage is connected through 20 kΩ to a 12 V supply. Plot capacitor voltage against time for 2 seconds.",
            False,
        ),
        (
            "A 100 μF capacitor with zero initial voltage is connected through 20 kΩ to a 12 V supply. Plot capacitor voltage against time for 2 seconds.",
            True,
        ),
        (
            "An uncharged 100 μF capacitor is connected through 20 kΩ and an LED in series to a 12 V supply. Plot capacitor voltage against time for 2 seconds.",
            False,
        ),
        (
            "An uncharged 100 μF capacitor is connected through 20 kΩ to a 12 V supply when the switch is closed. Plot capacitor voltage against time for 2 seconds.",
            True,
        ),
    ],
)
def test_only_the_laws_own_circuit_and_start_are_plotted(question: str, drawn: bool) -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    assert bool(problem_fences([], question, [], True)) is drawn
