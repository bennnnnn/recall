"""The figure read chooses roles. Only the question supplies the values."""

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.quantity_roles import setup_prompt
from app.tests.modules.physics.test_foundation_visuals import captions, diagram, figure, read


def test_measured_boundaries() -> None:
    mirror = figure("Object 48 cm from a concave mirror, focus 12 cm.", "concave", "d_obj focal")
    assert mirror.optics and mirror.optics.element == "concave_mirror"
    assert mirror.alt and "0.16 m" in mirror.alt
    ray = figure("Incidence 30°, n = 1 toward n = 1.5.", "interface", "angle n1 n2")
    assert ray.alt and "19.47°" in ray.alt
    piston = diagram("Input 120 N on 4 cm², output 24 cm².", "press", "F1 A1 A2")
    assert "Output   720 N" in captions(piston)


def test_compression_moves_but_coils_oscillate_along_one_axis() -> None:
    wave = diagram("Every 50 cm, 15 cycles in 5 s.", "longitudinal", "wavelength cycles duration")
    assert "λ = 0.5 m    ·    f = 3 Hz" in captions(wave)
    assert len(wave.tracks) == 15
    for track in wave.tracks:
        assert len({y for _, y, _ in track.samples}) == 1
        assert len({x for x, _, _ in track.samples}) > 10

    def spacing(frame: int) -> float:
        return wave.tracks[1].samples[frame][0] - wave.tracks[0].samples[frame][0]

    assert spacing(0) > spacing(36) > 0


def test_mechanical_motion_and_magnetic_poles_are_different_scenes() -> None:
    coil = diagram("Show the convention for a solenoid.", "coil")
    assert not coil.tracks
    # Outside N (left) to S (right).
    assert any(line.points == [(110, 36), (210, 36)] for line in coil.strokes)
    rotor = diagram("Show a rotating DC armature.", "motor")
    assert len(rotor.tracks) > 0
    x, y, _ = rotor.tracks[0].samples[0]
    x2, y2, _ = rotor.tracks[0].samples[36]
    assert x < 160 < x2 and y == pytest.approx(y2)
    assert "Current reverses each half-turn" in captions(rotor)


def test_qualitative_models() -> None:
    changes = diagram("Explain the changes of phase.", "matter")
    assert len(changes.tracks) == 15
    assert {"Melting", "Freezing", "Condensation", "Evaporation"} <= set(captions(changes))
    colour = diagram("How does white light disperse?", "prism")
    assert {"Red", "Violet"} <= set(captions(colour))


def test_initial_uniform_lap() -> None:
    q = "Motion on a circle at 3 m/s, radius 60 cm, mass 200 g. Compare with double speed."
    assert setup_prompt(q)
    orbit = figure(q, "orbit", "speed radius mass")
    assert orbit.arrow_labels["centripetal"] == "F = 3 N"


@pytest.mark.parametrize(
    ("system", "roles", "q"),
    [
        ("concave", "d_obj focal", "30 cm and 30 cm"),
        ("press", "A1 F1 A2", "5 cm², 10 cm², 2 N"),
        ("press", "A1 A2 F1", "0 cm², 10 cm², 2 N"),
        ("interface", "angle n1 n2", "120 degrees, 1 into 1.5"),
        ("longitudinal", "cycles wavelength duration", "5, 0.3 m, 0 s"),
        ("orbit", "mass radius speed", "2 kg 3 m 4 m/s 5 m/s"),
        ("motor", "", "A motor rated at 100 W."),
        ("matter", "", "Compare samples at 100 K and 500 K."),
    ],
)
def test_misbound_or_impossible_models_are_declined(system: str, roles: str, q: str) -> None:
    assert not problem_fences([read(system, roles)], q, [], True)
