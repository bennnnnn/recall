"""From the actual physics figure read to the phone's saved simulation payload."""

import json
from itertools import pairwise

import pytest
from pydantic import ValidationError

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.schematics.read import schematic_for
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.schemas.schematic import Schematic


def block(system: str, **data: str) -> str:
    return json.dumps(dict(kind="schematic", system=system, data=data))


def picture(q: str, description: str | None = None) -> Schematic:
    (fence,) = problem_fences([description] if description else [], q, [], True)
    header, raw, end = fence.splitlines()
    assert header == "```simulation" and end == "```"
    spec = SimulationBlockSpec.model_validate_json(raw)
    assert spec.schematic and spec.alt and spec.title
    return spec.schematic


PIPE = "Water flows in a pipe of inlet radius 4 cm at 2 m/s. Its outlet radius is 2 cm. Animate it."
FLOW = dict(inlet_radius="4 cm", outlet_radius="2 cm", inlet_speed="2 m/s")


def test_pipe_motion_preserves_flux() -> None:
    scene = picture(PIPE, block("pipe", **FLOW))
    assert {c.text for c in scene.captions} >= {"2 m/s", "8 m/s"}
    steps = [x for x, _, _ in scene.tracks[0].samples]
    speeds = [(a, b - a) for a, b in pairwise(steps)]

    def average(start: int, end: int) -> float:
        samples = [v for x, v in speeds if start <= x < end]
        return sum(samples) / len(samples)

    assert average(215, 270) / average(25, 95) == pytest.approx(4, rel=0.08)


def test_pipe_expands_and_uses_mixed_dimensions() -> None:
    q = "A pipe has inlet diameter 0.04 m and outlet radius 4 cm. The outlet speed is 3 m/s. Animate it."
    scene = picture(
        q, block("pipe", inlet_diameter="0.04 m", outlet_radius="4 cm", outlet_speed="3 m/s")
    )
    assert {c.text for c in scene.captions} >= {"12 m/s", "3 m/s"}


@pytest.mark.parametrize(
    "replacement",
    [
        dict(inlet_radius="4 m"),
        dict(outlet_radius="4 cm"),
        dict(inlet_speed="5 m/s"),
        dict(inlet_radius="2 cm", outlet_radius="4 cm"),
        dict(outlet_speed="2 m/s"),
        dict(radius="2 cm"),
    ],
)
def test_unheld_inputs_cannot_draw(replacement: dict[str, str]) -> None:
    assert schematic_for([block("pipe", **(FLOW | replacement))], PIPE) is None


def test_data_must_belong_to_the_same_section() -> None:
    flow = dict(inlet_radius="4 cm", outlet_radius="2 cm", outlet_speed="2 m/s")
    assert schematic_for([block("pipe", **flow)], PIPE) is None
    unlabeled = PIPE.replace("inlet ", "").replace("outlet ", "")
    swapped = dict(inlet_radius="2 cm", outlet_radius="4 cm", outlet_speed="2 m/s")
    assert schematic_for([block("pipe", **swapped)], unlabeled) is None


def test_followup_needs_a_matching_read() -> None:
    original = "An electron in hydrogen goes from n=3 to n=2."
    assert not problem_fences([block("pipe", **FLOW)], "Show a pipe.", [original], True)
    assert problem_fences([block("hydrogen")], "Show it.", [original], True)


def test_slits_without_a_model_block() -> None:
    q = "Light of wavelength 500 nm passes through two slits 0.25 mm apart. A screen is 2 m away. Show the pattern."
    s = picture(q)
    assert "4 mm" in [c.text for c in s.captions]
    assert not s.tracks
    assert schematic_for([], q.replace("two slits", "a single slit")) is None


@pytest.mark.parametrize("motion,frequency", [("toward", "637.5 Hz"), ("away from", "566.67 Hz")])
def test_doppler_rings_keep_their_emission_centres(motion: str, frequency: str) -> None:
    q = f"A 600 Hz source moves {motion} a stationary listener at 20 m/s. Speed of sound is 340 m/s. Find the frequency heard. Draw the wavefronts."
    s = picture(q, block("doppler"))
    assert frequency in [c.text for c in s.captions]
    for t in s.tracks:
        if t.ring:
            assert len({x for x, _, _ in t.samples}) == 1
    moving = s.tracks[-1].samples
    assert (moving[-1][0] > moving[0][0]) == (motion == "toward")


def test_turn_count_and_terminal_ownership() -> None:
    q = "An ideal transformer has 1200 primary turns and 60 secondary turns. Draw it."
    s = picture(q, block("transformer", primary_turns="1200", secondary_turns="60"))
    assert any(c.text.endswith("0.05") for c in s.captions)
    swapped = block("transformer", primary_turns="60", secondary_turns="1200")
    assert schematic_for([swapped], q) is None


def test_series_current_and_reverse_bias() -> None:
    q = "A forward biased diode drops 0.7 V in series with 430 ohms across 5 V. Draw it."
    desc = block("diode", supply="5 V", drop="0.7 V", resistance="430 ohms")
    assert "10 mA" in [c.text for c in picture(q, desc).captions]
    assert schematic_for([desc], q.replace("forward", "reverse")) is None


def test_parallax_uses_one_au_and_only_arcseconds() -> None:
    q = "A star has a parallax of 0.2 arcseconds. Sketch the geometry."
    desc = block("parallax", angle="0.2 arcseconds")
    assert {"1 AU", "5 pc"} <= {c.text for c in picture(q, desc).captions}
    assert not schematic_for([], q)  # the scalar alone cannot establish a baseline
    assert schematic_for([desc], q.replace("arcseconds", "degrees")) is None
    assert schematic_for([], q.replace("star", "satellite")) is None
    assert schematic_for([], q + " The baseline is 3 AU.") is None


def test_spectrum_order() -> None:
    s = picture("Draw the electromagnetic spectrum.", block("spectrum"))
    assert [c.text for c in s.captions][1:8] == [
        "Gamma",
        "X-rays",
        "Ultraviolet",
        "Visible",
        "Infrared",
        "Microwaves",
        "Radio",
    ]


@pytest.mark.parametrize("a,b,action", [(2, 4, "Absorption"), (3, 2, "Emission")])
def test_energy_direction(a: int, b: int, action: str) -> None:
    s = picture(f"Draw the hydrogen transition n={a} to n={b}.")
    assert action in [c.text for c in s.captions]
    samples = s.tracks[0].samples
    assert (samples[0][1] < samples[-1][1]) == (a > b)


def test_no_scene_leaks_to_other_requests() -> None:
    assert not problem_fences([], PIPE, [], False)
    blocks = [block("pipe", **FLOW)]
    assert problem_fences(blocks, PIPE, [], False) == problem_fences(blocks, PIPE, [], True)
    assert schematic_for(['{"kind":"schematic","system":[]}', "bad"], PIPE) is None
    assert schematic_for([block("pipe", **FLOW)], PIPE + " Now change the radius to 6 cm.") is None


def test_malformed_clock_is_refused() -> None:
    s = picture(PIPE, block("pipe", **FLOW)).model_dump()
    s["tracks"][0]["samples"].pop()
    with pytest.raises(ValidationError):
        Schematic.model_validate(s)


@pytest.mark.parametrize(
    "overlay",
    [
        {"angles": [{"vertex": [10, 10], "start_deg": 0, "end_deg": 45}]},
        {"vectors": [{"anchor": [10, 10], "dx": 1, "dy": 0, "role": "measure", "label": "d"}]},
    ],
)
def test_schematic_cannot_carry_overlays_the_phone_would_refuse(overlay: dict[str, object]) -> None:
    spec = picture(PIPE, block("pipe", **FLOW))
    with pytest.raises(ValidationError, match="schematic"):
        SimulationBlockSpec.model_validate(
            {"type": "schematic", "schematic": spec, "x_max": 320, "y_max": 200, **overlay}
        )


@pytest.mark.parametrize("turns", ["100", "1,200"])
@pytest.mark.parametrize("reverse", [False, True])
def test_equivalent_coils_are_independent_of_key_order(turns: str, reverse: bool) -> None:
    q = f"An ideal transformer has {turns} primary turns and {turns} secondary turns. Draw it."
    data = {"primary_turns": turns, "secondary_turns": turns.replace(",", "")}
    if reverse:
        data = dict(reversed(list(data.items())))
    s = picture(q, block("transformer", **data))
    assert any(c.text.endswith(" = 1") for c in s.captions)


def test_partially_labeled_equal_coils() -> None:
    q = "An ideal transformer has 100 turns on one coil and 100 primary turns. Draw it."
    assert picture(q, block("transformer", primary_turns="100", secondary_turns="100"))


@pytest.mark.parametrize(
    "atom",
    [
        "hydrogen-like ion",
        "hydrogen with Z=2",
        "hydrogen with atomic number 2",
        "hydrogen‑like ion",
    ],
)
def test_nonhydrogen_transition_cannot_draw(atom: str) -> None:
    q = f"Draw the transition n=3 to n=2 for a {atom}."
    assert schematic_for([], q) is None
    assert schematic_for([block("hydrogen")], q) is None


def test_suffix_roles_override_order_for_both_sections_and_speed() -> None:
    q = "A pipe has 2 cm outlet radius and 4 cm inlet radius. The inlet speed is 2 m/s. Animate it."
    assert "8 m/s" in {x.text for x in picture(q, block("pipe", **FLOW)).captions}
    swapped = dict(inlet_radius="2 cm", outlet_radius="4 cm", inlet_speed="2 m/s")
    assert not schematic_for([block("pipe", **swapped)], q)
    assert picture(
        q.replace("The inlet speed is 2 m/s", "It has 2 m/s inlet speed"), block("pipe", **FLOW)
    )


def test_full_parallax_baseline() -> None:
    q = "A star's total angular displacement between opposite points of Earth's orbit is 0.2 arcseconds. Draw the annual parallax geometry."
    desc = block("parallax", full_shift="0.2 arcseconds")
    assert {"p = 0.1 arcsec", "2p = 0.2 arcsec", "10 pc"} <= {
        x.text for x in picture(q, desc).captions
    }
    assert not schematic_for([desc], q.replace("0.2", "0.4"))
    assert not schematic_for(
        [block("parallax", angle="0.2 arcseconds", full_shift="0.2 arcseconds")], q
    )
    assert not schematic_for(
        [], q.replace("between opposite points of Earth's orbit", "over a month")
    )


def test_independent_schematics() -> None:
    q = "Draw the electromagnetic spectrum and the hydrogen transition n=3 to n=2."
    requests = [block("spectrum"), block("hydrogen")]
    fences = problem_fences(requests, q, [], True)
    assert len(fences) == 2
    for kind, key in [("illustration", "of"), ("scene", "scene"), ("schematic", "of")]:
        blocks = [json.dumps({"kind": kind, key: system}) for system in ("spectrum", "hydrogen")]
        assert problem_fences(blocks, q, [], True) == fences
    assert [
        SimulationBlockSpec.model_validate_json(f.splitlines()[1]).schematic for f in fences
    ] == [picture("Draw the electromagnetic spectrum.", requests[0]), picture(q)]
    assert problem_fences([*requests, requests[0]], q, [], True) == fences


def test_ideal_diode_only_drop_can_be_zero() -> None:
    q = "A forward biased ideal diode drops 0 V in series with 1000 ohms across 5 V. Draw it."
    desc = block("diode", supply="5 V", drop="0 V", resistance="1000 ohms")
    assert "5 mA" in {x.text for x in picture(q, desc).captions}
    assert not schematic_for([desc.replace("1000", "0")], q.replace("1000", "0"))


@pytest.mark.parametrize("motion", ["toward", "away from"])
def test_source_setup_needs_no_calculation_request(motion: str) -> None:
    q = f"A 600 Hz source moves {motion} a stationary listener at 20 m/s."
    assert picture(q + " Animate it.", block("doppler")) == picture(
        q + " Find the observed frequency.", block("doppler")
    )


@pytest.mark.parametrize("first,second", [("primary", "secondary"), ("secondary", "primary")])
def test_turns_before_winding_labels(first: str, second: str) -> None:
    q = f"An ideal transformer has 1200 turns on the {first} coil and 60 turns on the {second} coil. Draw it."
    direct = {first + "_turns": "1200", second + "_turns": "60"}
    swapped = {first + "_turns": "60", second + "_turns": "1200"}
    assert picture(q, block("transformer", **direct))
    assert not schematic_for([block("transformer", **swapped)], q)


def test_pipe_sections_have_distinct_identifiers() -> None:
    assert {"r₁ = 4 cm", "r₂ = 2 cm"} <= {
        c.text for c in picture(PIPE, block("pipe", **FLOW)).captions
    }


def test_the_picture_named_comes_before_the_setup_stated() -> None:
    q = (
        "An electron in hydrogen goes from n=3 to n=2. Draw the electromagnetic spectrum and "
        "mark the emitted photon band."
    )
    assert "Gamma" in {c.text for c in picture(q, block("spectrum")).captions}
    assert "Emission" in {c.text for c in picture(q).captions}


def test_trailing_winding_owns_its_voltage() -> None:
    q = (
        "An ideal transformer has 1200 primary turns and 60 secondary turns. There are 240 V "
        "across the primary coil and 12 V across the secondary coil. Draw it."
    )
    turns = {"primary_turns": "1200", "secondary_turns": "60"}
    held = {"primary_voltage": "240 V", "secondary_voltage": "12 V"}
    assert picture(q, block("transformer", **turns, **held))
    swapped = {"primary_voltage": "12 V", "secondary_voltage": "240 V"}
    assert not schematic_for([block("transformer", **turns, **swapped)], q)


def test_the_slit_count_is_no_length() -> None:
    q = "Light of wavelength 500 nm passes through {} slits 0.25 mm apart. A screen is 2 m away. Show the pattern."
    assert picture(q.format("2")) == picture(q.format("two"))


def test_a_heard_frequency_is_not_the_sources() -> None:
    q = "A stationary listener hears 600 Hz from a siren approaching at 20 m/s. The speed of sound is 340 m/s."
    assert not schematic_for([block("doppler")], f"{q} Animate it.")
