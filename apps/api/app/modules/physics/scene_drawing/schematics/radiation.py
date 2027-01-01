"""Reference bands, stellar parallax and bound-state transitions."""

import math

from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import SimulationBlockSpec


def spectrum() -> SimulationBlockSpec:
    d = Drawing()
    d.arrow((18, 24), (302, 24))
    d.label(160, 14, "Increasing wavelength", "primary")
    for i, name in enumerate(
        ("Gamma", "X-rays", "Ultraviolet", "Visible", "Infrared", "Microwaves", "Radio")
    ):
        x = 28 + 44 * i
        d.label(x, 53 if i % 2 == 0 else 139, name)
        d.line((x, 64 if i % 2 == 0 else 116), (x, 75 if i % 2 == 0 else 106), ink="muted", width=1)
        d.line(
            *[
                (x - 22 + j * 0.5, 91 + 11 * math.sin(2 * math.pi * (7 - i) * j / 88))
                for j in range(89)
            ],
            ink="primary",
        )
    d.arrow((302, 158), (18, 158), "secondary")
    d.label(160, 176, "Increasing frequency and photon energy", "secondary")
    d.label(160, 195, "Bands schematic · not to scale", "muted")
    return d.scene(
        "Electromagnetic spectrum",
        "Increasing wavelength from gamma rays to X-rays, ultraviolet, visible, "
        "infrared, microwaves and radio. Frequency increases in the opposite direction.",
    )


def parallax(angle: float, *, full_shift: bool = False) -> SimulationBlockSpec:
    d = Drawing()
    d.label(160, 13, "Star")
    d.line((66, 149), (160, 23), (254, 149), ink="primary", width=2)
    d.line((66, 149), (254, 149))
    d.line((160, 23), (160, 149), ink="muted", width=1)
    d.line((160, 141), (168, 141), (168, 149), ink="muted")
    d.line(
        *[(160 + 40 * math.sin(i * 0.032), 23 + 40 * math.cos(i * 0.032)) for i in range(21)],
        ink="secondary",
        width=2,
    )
    d.label(232, 59, f"p = {angle:.4g} arcsec", "secondary")
    if full_shift:
        d.label(79, 59, f"2p = {2 * angle:.4g} arcsec", "secondary")
    d.label(113, 139, "1 AU")
    d.label(125, 99, f"{1 / angle:.4g} pc")
    for x, label in ((66, "Earth"), (160, "Sun"), (254, "Earth")):
        d.line((x - 1, 149), (x + 1, 149), ink="primary" if x != 160 else "secondary", width=6)
        d.label(x, 169, label)
    d.label(160, 191, "Six months apart · angle exaggerated", "muted")
    return d.scene(
        "Stellar parallax",
        f"A one AU baseline subtends {angle:.4g} arcseconds "
        f"at a star {1 / angle:.4g} parsecs away. The angle is exaggerated.",
    )


def hydrogen(initial: int, final: int, binding: float) -> SimulationBlockSpec | None:
    if not 1 <= initial <= 100 or not 1 <= final <= 100 or initial == final:
        return None
    d = Drawing()
    released = initial > final
    e1, e2 = -binding / initial**2, -binding / final**2
    a, b = (52, 139) if released else (139, 52)
    for n, e, y in ((initial, e1, a), (final, e2, b)):
        d.line((32, y), (288, y), ink="muted")
        d.label(65, y - 10, f"n = {n}")
        d.label(240, y - 10, f"{e:.5g} eV")
    d.arrow((124, a), (124, b))
    d.walk([(124, a + (b - a) * min(1, max(0, (i / FRAMES - 0.2) * 2)), 4) for i in range(FRAMES)])
    d.label(218, 82, "Emission" if released else "Absorption", "secondary")
    d.label(218, 103, f"{abs(e2 - e1):.5g} eV", "secondary")
    d.label(160, 176, "Energy increases upwards", "muted")
    return d.scene(
        "Hydrogen energy levels",
        f"Transition from n = {initial} to n = {final}. A photon "
        f"of {abs(e2 - e1):.5g} eV is {'emitted' if released else 'absorbed'}.",
    )
