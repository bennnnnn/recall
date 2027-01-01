"""Semantic choices select a setup. Original measurements supply every coordinate."""

import json
import math

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.fit_picture import FitPicture
from app.modules.physics.scene_drawing.quantity_roles import setup_prompt


def _draw(text: str, **block: object) -> list[dict]:
    fences = problem_fences([json.dumps(block)], text, [], False)
    return [json.loads(fence.splitlines()[1]) for fence in fences]


@pytest.mark.parametrize("unit", ["", " m/s²"])
def test_flight_is_computed_from_the_stated_gravity(unit: str) -> None:
    q = f"A ball leaves level ground at 20 m/s, 30 degrees to horizontal. Use g=10{unit}."
    assert "angled_launch" in (setup_prompt(q) or "")
    (scene,) = _draw(q, kind="setup", system="angled_launch", choice=1)
    assert scene["type"] == "projectile_motion"
    path = scene["bodies"][0]["path"]
    assert path[-1][0] == pytest.approx(20 * math.sqrt(3), rel=1e-4)
    assert max(p[1] for p in path) - path[0][1] == pytest.approx(5, abs=0.01)


def test_same_measurements_two_mirror_geometries() -> None:
    q = "A 100 mm focal length mirror has an object 30 cm away. Compare concave and convex."
    a, b = _draw(q, kind="setup", system="mirrors", roles=["focal", "d_obj"])
    assert a["optics"]["element"] == "concave_mirror"
    assert b["optics"]["element"] == "convex_mirror"
    assert a["optics"]["image"]["x"] == pytest.approx(-0.15)
    virtual = b["optics"]["image"]
    assert virtual["virtual"] and virtual["x"] == pytest.approx(0.075)
    assert 0 < virtual["height"] < b["optics"]["object"]["height"]
    extensions = [ray for ray in b["optics"]["rays"] if ray.get("virtual")]
    assert len(extensions) == 2
    assert all(ray["points"][-1] == [virtual["x"], virtual["height"]] for ray in extensions)


def test_same_resistors_in_both_networks() -> None:
    question = "4 ohms and 6 ohms, supply 12 V, series and parallel."
    a, b = _draw(question, kind="setup", system="networks", roles=[])
    assert "1.20 A" in a["alt"] and "10 Ω" in a["alt"]
    assert "5 A" in b["alt"] and "2.4 Ω" in b["alt"]
    other = question.replace("series and parallel", "parallel and series")
    assert _draw(other, kind="setup", system="networks", roles=[], reverse=True) == [b, a]


def test_return_changes_displacement_but_adds_to_distance() -> None:
    text = "I walked out 12 m in 4 seconds, then back in 2."
    d, x = _draw(text, kind="setup", system="round_trip", roles=["length", "outward", "return"])
    assert d["points"] == [[0, 0], [4, 12], [6, 24]]
    assert x["points"] == [[0, 0], [4, 12], [6, 0]]


@pytest.mark.parametrize(
    ("text", "system", "roles"),
    [
        ("20 m/s at 30 degrees and 10", "angled_launch", ["speed", "angle", "g"]),
        ("4 m/s at 25 degrees with air resistance", "angled_launch", ["speed", "angle"]),
        ("5 m/s at 110 degrees", "angled_launch", ["speed", "angle"]),
        ("10 cm, 30 cm and 45 cm", "mirrors", ["focal", "d_obj"]),
        ("4 V, 3 ohms and 4 ohms with 1 A", "networks", []),
        ("4 V, 0 ohms and 4 ohms", "networks", []),
        ("12 m then 4 and 3", "round_trip", ["length", "outward", "return"]),
    ],
)
def test_incompatible_or_unaccounted_facts(text: str, system: str, roles: list[str]) -> None:
    assert not _draw(text, kind="setup", system=system, roles=roles)


def test_fitted_line_keeps_column_order_and_computes_coefficients() -> None:
    text = "Extensions in cm were 1.1, 2.0, 3.2, 3.9. Loads were 2, 4, 6, 8 newtons."
    block = dict(kind="fit", order="yx", x="Loads", y="Extensions", x_unit="newtons", y_unit="cm")
    assert '"fit"' in (setup_prompt(text) or "")
    (plot,) = _draw(text, **block)
    assert "Slope 0.48, intercept 0.15" in plot["alt"]
    automatic = {key: value for key, value in block.items() if key != "order"}
    assert _draw(text, **automatic) == [plot]
    for altered in [dict(x_unit="kg"), dict(order="xy"), dict(y="temperature"), dict(slope="5")]:
        assert not _draw(text, **(block | altered))
    assert not _draw(text.replace("2, 4, 6, 8", "2, 2, 2, 2"), **block)
    assert not _draw(text.replace("2, 4, 6, 8", "2, 4, 6"), **block)


def test_network_order_is_independent_of_component_order() -> None:
    q = "I have a 9 V battery and 3 and 6 ohm resistors, first in parallel then in series."
    parallel, series = _draw(q, kind="setup", system="networks", roles=["parallel", "series"])
    assert "parallel" in parallel["alt"] and "4.50 A" in parallel["alt"]
    assert "series" in series["alt"] and "1 A" in series["alt"]
    assert not _draw(q, kind="setup", system="networks", roles=["series", "series"])


@pytest.mark.parametrize("separation", [", ", ",", "; "])
def test_column_headings_bind_readings_even_without_an_order(separation: str) -> None:
    text = "Time (s): 1,2,3. Distance (cm): 2,4,6.".replace(",", separation)
    block = dict(kind="fit", x="Time", x_unit="s", y="Distance", y_unit="cm")
    assert '"fit"' in (setup_prompt(text) or "")
    (plot,) = _draw(text, **block)
    assert "Slope 2, intercept 0" in plot["alt"]
    for change in (dict(order="yx"), dict(x_unit="cm", y_unit="s"), dict(x="Distance", y="Time")):
        assert not _draw(text, **(block | change))


def test_constant_response_and_individually_labelled_measurements() -> None:
    text = "Time: 1s, 2s, 3s. Temperature: 300 K, 300 K, 300 K."
    block = dict(kind="fit", x="Time", x_unit="s", y="Temperature", y_unit="K")
    assert '"fit"' in (setup_prompt(text) or "")
    (plot,) = _draw(text, **block)
    assert "Slope 0, intercept 300" in plot["alt"]
    assert not _draw(text.replace("300 K,", "300 m,", 1), **block)
    assert not _draw(text.replace("300 K,", "300 K, 5 K,", 1), **block)


def test_network_comparison_uses_the_whole_resistance_list() -> None:
    question = "Compare series and parallel connections of resistors of 2, 3 and 6 Ω across 12 V"
    setup = dict(kind="setup", system="networks", roles=["series", "parallel"])
    assert _draw(question, **setup) == _draw(question.replace("2, 3", "2 Ω, 3 Ω"), **setup)
    series, parallel = _draw(question, **setup)
    assert "1.09 A" in series["alt"] and "12 A" in parallel["alt"]
    assert not _draw(question + " with 5 A", **setup)


@pytest.mark.parametrize(
    ("name", "symbol"), [("newtons", "N"), ("grams", "g"), ("centimetres", "cm")]
)
def test_header_and_measurement_units_have_the_same_identity(name: str, symbol: str) -> None:
    text = f"Time (s): 1, 2, 3. Reading ({name}): 2, 4, 6."
    block = dict(kind="fit", x="Time", y="Reading", x_unit="s", y_unit=symbol)
    (plot,) = _draw(text, **block)
    assert "Slope 2," in plot["alt"]
    assert _draw(text, **(block | dict(y_unit=name))) == [plot]
    assert not _draw(text, **(block | dict(y_unit="kW")))


@pytest.mark.parametrize("sep", ["; ", ";"])
def test_decimal_commas_survive_list_scanning(sep: str) -> None:
    from app.modules.physics.scene_drawing.quantity_roles import measurement_note

    question = "Time (s): 1,5; 2,5; 3,5. Force (N): 2,5; 4,5; 6,5.".replace("; ", sep)
    block = dict(kind="fit", x="Time", x_unit="s", y="Force", y_unit="N")
    assert '"fit"' in (setup_prompt(question) or "")
    (plot,) = _draw(question, **block)
    assert "3 observations. Slope 2, intercept -0.5" in plot["alt"]
    assert "slope 2, intercept -0.5" in (measurement_note(question) or "")
    assert _draw(question.replace(",", "."), **block) == [plot]


def test_resistor_identity_distinguishes_reference_from_count() -> None:
    desc = dict(kind="setup", system="networks", roles=[])
    text = "Compare a 4 Ω resistor and a 6 Ω resistor in series and parallel across 12 V."
    assert not _draw(text + " Find the voltage across the 4 Ω resistor in each case.", **desc)
    first, second = _draw("4 Ω, 4 Ω and 6 Ω across 12 V", **desc)
    assert "14 Ω" in first["alt"] and "8 A" in second["alt"]
    assert len(_draw("A 2 kΩ resistor and a 3 kΩ resistor across 12 V", **desc)) == 2


def test_one_list_cannot_be_split_into_two_measurements() -> None:
    from app.modules.physics.scene_drawing.lab_plot import FIT_CONTRACT
    from app.modules.physics.scene_drawing.quantity_roles import measurement_note

    for question in ("Distances in cm: 1,2,3,4,5,6", "Time: 1s, 2s, 3s. Length: 2cm, 4m, 6cm"):
        assert setup_prompt(question) != FIT_CONTRACT
        assert not measurement_note(question)


def test_new_axis_terms_are_bound_by_unique_units_only() -> None:
    from app.modules.physics.scene_drawing.quantity_roles import measurement_note

    data = "Stretch (cm): 1.1,2.0,3.2,3.9. Loads (N): 2,4,6,8."
    question = data + " Find force against extension."
    block = dict(kind="fit", x="extension", y="force", x_unit="cm", y_unit="N")
    (plot,) = _draw(question, **block)
    assert "force (N) against extension (cm)" in plot["alt"]
    assert "Slope 2.0645" in plot["alt"]
    assert not _draw(data, **block)
    assert not _draw(question, **(block | dict(y_unit="kg")))
    assert not _draw(question.replace("(N)", "(cm)"), **(block | dict(y_unit="cm")))
    assert not _draw(
        data + " Find loads against stretch.", **(block | dict(x="Loads", y="Stretch"))
    )
    note = measurement_note(question) or ""
    assert "0.484375" in note and "0.48." in note


@pytest.mark.parametrize("components", ["2 Ω, 3 and 6 Ω", "2, 3 Ω and 6 Ω", "2 Ω, 3, 6 Ω"])
def test_partly_shared_units_preserve_the_complete_network(components: str) -> None:
    from app.modules.physics.extractors.circuit_patterns import resistor_values

    question = f"Compare {components} resistors in series and parallel across 12 V."
    assert resistor_values(question) == [2, 3, 6]
    setup = dict(kind="setup", system="networks", roles=["series", "parallel"])
    series, parallel = _draw(question, **setup)
    assert "11 Ω" in series["alt"] and "12 A" in parallel["alt"]
    assert not _draw(question + " What is the voltage across the 2 Ω resistor?", **setup)


def test_prefixed_components_allow_conversion_roundoff() -> None:
    text = "Compare an 8.2 MΩ resistor and a 10 MΩ resistor in series and parallel across 12 V."
    assert len(_draw(text, kind="setup", system="networks", roles=[])) == 2


@pytest.mark.parametrize(
    ("value", "unit", "slope"),
    [
        ("2", "m/s^2", "2"),
        ("200", "cm·s⁻²", "2"),
        ("2", "m s^-2", "2"),
        ("0.5", "s²/m", "0.5"),
        ("2", "m/s²/kg", "0.5"),
    ],
)
def test_velocity_fit_uses_the_complete_answer_dimension(value: str, unit: str, slope: str) -> None:
    source = "Velocity (m/s): 2,4,6,8. Time (s): 1,2,3,4."
    choice = dict(kind="fit", x="Velocity", x_unit="m/s", y="Time", y_unit="s")
    (plot,) = problem_fences([json.dumps(choice)], source, [], False)
    assert isinstance(plot, FitPicture)
    body = f"```answer\nverified: false\nm = {value}\\,\\mathrm{{{unit}}}\n```"
    assert f"Slope {slope}," in (plot.for_reply(body) or "")


def _spring_fit() -> FitPicture:
    source = "Extensions in cm: 1.1, 2.0, 3.2, 3.9. Loads in N: 2, 4, 6, 8."
    choice = dict(kind="fit", x="Extensions", x_unit="cm", y="Loads", y_unit="N")
    (plot,) = problem_fences([json.dumps(choice)], source, [], False)
    assert isinstance(plot, FitPicture)
    return plot


@pytest.mark.parametrize("unit", ["cm/N", "cm\\,N^{-1}"])
def test_a_slope_with_its_uncertainty_chooses_its_axes(unit: str) -> None:
    plot = _spring_fit()
    answer = f"**Answer**\n$m = (0.48 \\pm 0.02)\\,\\mathrm{{{unit}}}$"
    assert plot.swapped and plot.for_reply(answer) == plot.swapped


@pytest.mark.parametrize(("mark", "kept"), [("line", False), ("step-after", True)])
def test_a_stepped_curve_is_no_copy_of_the_fit(mark: str, kept: bool) -> None:
    plot = _spring_fit()
    axes = {a: {"field": a, "type": "quantitative"} for a in ("x", "y")}
    shape = {"type": "line"} | ({"interpolate": mark} if kept else {})
    rows = [{"x": x, "y": y} for x, y in plot.points]
    chart = json.dumps({"data": {"values": rows}, "mark": shape, "encoding": axes})
    text = f"Here.\n\n```chart\n{chart}\n```"
    assert ("```chart" in plot.without_duplicates(text, plot)) is kept
