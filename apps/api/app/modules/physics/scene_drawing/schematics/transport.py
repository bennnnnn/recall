"""Conservation of fluid volume, acoustic wavefronts and two-slit interference."""

import math
from bisect import bisect_left
from itertools import accumulate

from app.modules.physics.extractors.waves import stated_wave
from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solver import solve_physics
from app.modules.physics.solvers.si import params_in_si


def _radius(data: dict[str, float], end: str) -> float:
    if end + "_area" in data:
        return math.sqrt(data[end + "_area"] / math.pi)
    if end + "_diameter" in data:
        return data[end + "_diameter"] / 2
    return data[end + "_radius"]


def flow(data: dict[str, float]) -> SimulationBlockSpec | None:
    left, right = _radius(data, "inlet"), _radius(data, "outlet")
    ratio = (left / right) ** 2
    if not 1 / 16 <= ratio <= 16:
        return None
    speed = data["inlet_speed"] if "inlet_speed" in data else data["outlet_speed"] / ratio
    d = Drawing()
    # The taper interpolates radius. Integrating area along the pipe gives
    # a clock in displaced volume, so every equal time advances equal volume.
    radii = []
    for i in range(281):
        f = min(1.0, max(0.0, (i - 94) / 92))
        radii.append(46 * (left + (right - left) * f) / max(left, right))
    for sign in (1, -1):
        d.line(*[(20 + i, 100 + sign * radii[i]) for i in (0, 94, 186, 280)])
    clock = list(accumulate(r * r for r in radii))
    for j in range(12):
        samples = []
        for frame in range(FRAMES):
            volume = ((j / 12 + frame / FRAMES) % 1) * clock[-1]
            index = bisect_left(clock, volume)
            samples.append((20.0 + index, 100 + (j % 3 - 1) * 0.57 * radii[index], 2.8))
        d.walk(samples, "secondary" if j % 3 else "primary")
    for x, r, v, name in ((66, left, speed, "r₁"), (254, right, speed * ratio, "r₂")):
        d.label(x, 21, f"{name} = {r * 100:.4g} cm")
        d.arrow((x - 23, 37), (x + 23, 37))
        d.label(x, 167, f"{v:.4g} m/s", "primary")
    d.label(160, 192, "A₁ v₁ = A₂ v₂", "muted")
    return d.scene(
        "Steady flow",
        f"Flow is left to right at {speed:.4g} and {speed * ratio:.4g} m/s. "
        "Equal volumes cross each section in the same time.",
    )


def sound(question: str) -> SimulationBlockSpec | None:
    intent = stated_wave(question)
    if not intent or intent.physics_op != "doppler_frequency" or not intent.physics_params:
        return None
    p = params_in_si(intent)
    if not {"v_src", "v_sound", "freq"} <= p.keys() or p["freq"] <= 0:
        return None
    if p.get("v_obs") or p["v_sound"] <= 0 or not 0 < abs(p["v_src"]) < p["v_sound"]:
        return None
    observed = solve_physics(intent).quantities[0].value
    # One wavelength is 14 drawing units. Each front expands from the
    # source's position at emission, which stays fixed as the source moves.
    d = Drawing()
    step = 14 * p["v_src"] / p["v_sound"]
    times = [4 * i / FRAMES for i in range(FRAMES)]
    for emission in range(-5, 5):
        x = 141 + step * emission
        d.walk(
            [(x, 100, 14 * (t - emission) if 0 < t - emission <= 5 else 0) for t in times],
            "muted",
            ring=True,
        )
    d.walk([(141 + step * t, 100, 4) for t in times])
    d.line((282, 97), (282, 103), width=7, ink="secondary")
    start, end = (104, 171) if step > 0 else (171, 104)
    d.arrow((start, 26), (end, 26))
    d.label(141, 14, f"Source · {p['freq']:g} Hz", "primary")
    d.label(280, 77, "Listener", "secondary")
    d.label(280, 128, f"{observed:.5g} Hz", "secondary")
    d.label(160, 190, f"Source {abs(p['v_src']):g} m/s   ·   Sound {p['v_sound']:g} m/s")
    return d.scene(
        "Doppler wavefronts",
        f"Successive circles spread from earlier source positions. "
        f"The listener on the right hears {observed:.5g} Hz.",
    )


def slits(data: dict[str, float]) -> SimulationBlockSpec | None:
    wave, gap, screen = data["wavelength"], data["slit_gap"], data["screen_distance"]
    if min(wave, gap, screen) <= 0 or wave / gap > 0.05 or screen < 10 * gap:
        return None
    spacing = wave * screen / gap
    d = Drawing()
    for a, b in ((35, 73), (81, 119), (127, 165)):
        d.line((68, a), (68, b), width=4)
    for x in (14, 30, 46):
        d.line((x, 41), (x, 159), ink="muted", width=1)
    for y in (77, 123):
        for end in (80, 100, 120):
            d.line((68, y), (223, end), ink="muted", width=0.8)
    d.line((224, 29), (224, 171))
    for j in range(-3, 4):
        y = 100 + j * 20
        d.line((228, y), (251, y), width=6, ink="primary" if j else "secondary")
    d.line((262, 80), (268, 80), (265, 80), (265, 100), (262, 100), (268, 100))
    d.label(292, 94, f"{spacing * 1000:.3g} mm")
    d.label(68, 18, f"Gap {gap * 1000:.4g} mm")
    d.label(232, 18, "Bright fringes")
    d.label(150, 156, f"L = {screen:.4g} m")
    d.label(160, 191, f"λ = {wave * 1e9:.4g} nm   ·   Schematic")
    return d.scene(
        "Double-slit interference",
        f"Light passes through two slits. Neighbouring bright fringes are "
        f"approximately {spacing * 1000:.4g} mm apart on the screen.",
    )
