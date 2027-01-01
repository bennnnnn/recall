"""Pictures where the measured media, boundaries and directions determine the geometry."""

import math

from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solver import solve_physics


def _echo_path(data: dict[str, float]) -> tuple[float, float, float]:
    # The given distance is to the reflecting surface. The rate laws
    # operate on the full path out and back.
    if "distance" not in data:
        v, t = data["speed"], data["round_trip"]
        intent = PhysicsIntent(
            kind="waves",
            physics_op="echo_distance",
            physics_params={"v": v, "t": t},
            physics_units={"v": "m/s", "t": "s"},
        )
        length = solve_physics(intent).quantities[0].value
    else:
        length = data["distance"]
        if "speed" in data:
            v = data["speed"]
            intent = PhysicsIntent(
                kind="kinematics",
                physics_op="rate_time",
                physics_params={"d": 2 * length, "v": v},
                physics_units={"d": "m", "v": "m/s"},
            )
            t = solve_physics(intent).quantities[0].value
        else:
            t = data["round_trip"]
            intent = PhysicsIntent(
                kind="kinematics",
                physics_op="rate_speed",
                physics_params={"d": 2 * length, "t": t},
                physics_units={"d": "m", "t": "s"},
            )
            v = solve_physics(intent).quantities[0].value
    return length, v, t


def echo(data: dict[str, float]) -> SimulationBlockSpec | None:
    if not all(0 < value < 1e6 for value in data.values()):
        return None
    length, v, t = _echo_path(data)
    if not 0 < v < 1e6 or not 0 < t < 1e6:
        return None
    d = Drawing()
    d.line((40, 65), (40, 134), width=6)
    d.line((280, 53), (280, 146), width=6)
    d.label(45, 37, "Source")
    d.label(268, 37, "Reflector")
    d.arrow((44, 75), (276, 75))
    d.arrow((276, 125), (44, 125), "secondary")
    d.label(160, 60, f"Out   {t / 2:.5g} s", "primary")
    d.label(160, 148, f"Back   {t / 2:.5g} s", "secondary")
    d.label(160, 104, f"{length:.5g} m")
    d.label(160, 183, f"{v:.5g} m/s   ·   Total time {t:.5g} s")
    for j in range(2):
        d.walk(
            [
                (
                    44 + 232 * (1 - abs(2 * i / FRAMES - 1)),
                    75 + 50 * j,
                    5 if (2 * i // FRAMES) == j else 0,
                )
                for i in range(FRAMES)
            ],
            "primary" if j == 0 else "secondary",
        )
    return d.scene(
        "Echo path", f"The pulse covers {length:.5g} m each way in {t:.5g} seconds total."
    )


def shadow(data: dict[str, float]) -> SimulationBlockSpec | None:
    a, h = data["distance"], data["height"]
    b = data["gap"] if "gap" in data else data["screen"] - a
    if not all(1e-6 < v < 1e6 for v in (a, b, h)):
        return None
    ratio = a / (a + b)
    if not 0.12 <= ratio <= 0.85:
        return None
    d = Drawing()
    x = 32 + 232 * ratio
    d.line((264, 26), (264, 148), ink="muted", width=3)
    for y in (34, 140):
        d.line((32, 87), (264, y), ink="primary")
    d.line((32, 86), (32, 88), width=7, ink="primary")
    d.line((x, 87 - 53 * ratio), (x, 87 + 53 * ratio), width=6)
    d.line((264, 34), (264, 140), width=6, ink="secondary")
    d.label(31, 66, "Point")
    d.label(264, 17, "Screen")
    d.label(x, 159, f"{h:.4g} m")
    d.label(160, 186, f"Shadow   {h / ratio:.5g} m", "secondary")
    return d.scene(
        "Point source shadow",
        f"Rays from a point past a {h:.4g} m object at {a:.4g} m reach a screen "
        f"another {b:.4g} m beyond. Shadow height {h / ratio:.5g} m.",
    )


def buoyancy(data: dict[str, float]) -> SimulationBlockSpec | None:
    if not all(1e-12 < v < 1e12 for v in data.values()):
        return None
    rho = data["mass"] / data["volume"]
    liquids = [data[k] for k in ("fluid", "second") if k in data]
    d = Drawing()
    d.label(160, 15, f"Object   {rho:.5g} kg/m³")
    labels = []
    for i, g in enumerate(liquids):
        x = 160 if len(liquids) == 1 else 83 + i * 154
        d.label(x, 39, f"{g:.5g} kg/m³", "primary")
        d.line((x - 64, 53), (x - 64, 157), (x + 64, 157), (x + 64, 53))
        fraction = rho / g
        neutral = math.isclose(fraction, 1, rel_tol=1e-10)
        if neutral:
            y, label = 94.0, "Neutral"
        elif fraction < 1:
            y, label = 86 - 48 * (1 - fraction), f"{100 * fraction:.4g}% submerged"
        else:
            y, label = 108.0, "Sinks"
        d.line((x - 22, y), (x + 22, y), (x + 22, y + 48), (x - 22, y + 48), (x - 22, y), width=2)
        d.line((x - 62, 86), (x + 62, 86), ink="primary", width=2)
        d.label(x, 182, label, "secondary")
        labels.append(f"At {g:.5g} kg/m³: {label.lower()}.")
    return d.scene("Buoyancy", f"Object density {rho:.5g} kg/m³. " + " ".join(labels))
