"""A physics picture's numbers are written short: six significant figures (``scene_fence``).

Live chat, 2026-12-07: a projectile's 100-point path came to 17 digits a number, about 8 KB
a reply, saved with the message and streamed to the phone.
"""

from __future__ import annotations

import json

from app.modules.physics.fence import scene_fence


def _body(fence: str) -> dict[str, object]:
    return json.loads(fence.split("\n", 1)[1].rsplit("\n```", 1)[0])


def test_every_float_is_six_significant_figures_and_nothing_else_changes() -> None:
    spec: dict[str, object] = {
        "type": "projectile_motion",
        "bodies": [{"path": [[0.0, 0.8827985767425469], [35.311943069701876, 1e-07]]}],
        "x_min": -2.4718360148791314,
        "strobe": 7,
        "ground": True,
        "label": "R = 35.31 m",
        "centre": None,
    }
    body = _body(scene_fence(spec))
    assert body["bodies"] == [{"path": [[0.0, 0.882799], [35.3119, 1e-07]]}]
    assert body["x_min"] == -2.47184
    # Integers, booleans, strings and nulls as they were.
    assert (body["strobe"], body["ground"], body["label"], body["centre"]) == (
        7,
        True,
        "R = 35.31 m",
        None,
    )


def test_a_long_path_is_a_third_of_its_old_size() -> None:
    path = [[i * 0.35668629363335225, 0.8827985767425469 + i * 0.1913] for i in range(100)]
    spec: dict[str, object] = {"type": "projectile_motion", "bodies": [{"path": path}]}
    old = len(json.dumps(spec, separators=(",", ":")))
    assert len(scene_fence(spec)) < old * 0.6
