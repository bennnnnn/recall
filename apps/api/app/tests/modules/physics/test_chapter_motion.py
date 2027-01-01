"""Time graphs use the quantities in the student message, including signed rates."""

import json

import pytest

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.motion_graph import described_motion
from app.modules.physics.solver import solve_physics
from app.modules.physics.solvers.suvat import motion_condition
from app.tests.modules.physics.support import extract_physics_intent


def motion(graphs: str, *stages: dict[str, str]) -> str:
    return json.dumps(dict(kind="motion", graphs=graphs.split(), stages=stages))


def test_accelerate_then_coast_through_figure_pipeline() -> None:
    text = "From rest, 2 m/s² for 4 s, then steady for 3 s. Draw all three plots."
    body = motion(
        "distance velocity acceleration",
        {"from": "0", "acceleration": "2 m/s²", "time": "4 s"},
        {"time": "3 s"},
    )
    graphs = [
        GraphBlockSpec.model_validate_json(f.splitlines()[1])
        for f in problem_fences([body], text, [], True)
    ]
    assert len(graphs) == 3
    for g, mid, end in zip(graphs, [16, 8, 2], [40, 8, 0], strict=True):
        assert g.points and g.points[24] == [4, mid] and g.points[-1] == [7, end]
        assert g.x_min == 0 and g.x_max == 7 and g.x_label == "t (s)"


def test_unknown_initial_velocity_only_permits_acceleration() -> None:
    text = "−3 m/s² for 5 seconds"
    stage = {"acceleration": "-3 m/s²", "time": "5 s"}
    (g,) = described_motion(motion("acceleration", stage), [text])
    assert g.points and g.points[0] == [0, -3] and g.points[-1] == [5, -3]
    assert g.y_label == "a (m/s²)"
    assert not described_motion(motion("distance", stage), [text])
    assert not described_motion(motion("velocity", stage), [text])


@pytest.mark.parametrize("rate", ["2 m/s²", "-3 m/s²", "-2 m/s", "-2 m/s² and 3 m/s²"])
def test_stages_cannot_invent_a_rate(rate: str) -> None:
    assert not described_motion(
        motion("acceleration", {"acceleration": rate, "time": "1 s"}), ["-2 m/s², 1 s"]
    )


def test_signed_rate_integrates_distance_through_a_reversal() -> None:
    body = motion(
        "velocity speed distance acceleration",
        {"from": "4 m/s", "acceleration": "-2 m/s²", "time": "4 s"},
    )
    graphs = described_motion(body, ["4 m/s, −2 m/s², 4 s"])
    assert [g.points[-1][1] for g in graphs if g.points] == [-4, 4, 8, -2]


def test_braking_magnitude_opposes_motion_only_in_its_own_stage() -> None:
    text = "At 20 m/s, decelerates at 2 m/s² for 5 s then accelerates at 2 m/s² for 3 s."
    start = {"from": "20 m/s", "time": "5 s"}
    later = {"acceleration": "2 m/s²", "time": "3 s"}
    braking = dict(start, acceleration="-2 m/s²")
    (graph,) = described_motion(motion("velocity", braking, later), [text])
    assert graph.points and graph.points[24] == [5, 10] and graph.points[-1] == [8, 16]
    wrong = dict(start, acceleration="2 m/s²")
    assert not described_motion(motion("velocity", wrong, later), [text])


def test_braking_after_acceleration_uses_the_carried_velocity() -> None:
    text = "From rest, 3 m/s² for 4 s, then brakes at 2 m/s² for 5 s."
    body = motion(
        "velocity",
        {"from": "0", "acceleration": "3 m/s²", "time": "4 s"},
        {"acceleration": "-2 m/s²", "time": "5 s"},
    )
    (graph,) = described_motion(body, [text])
    assert graph.points and graph.points[24] == [4, 12] and graph.points[-1] == [9, 2]


def test_explicit_rate_keeps_its_sign_in_the_presence_of_braking() -> None:
    text = "After braking, a car moves at 6 m/s with acceleration +2 m/s² for 3 s."
    body = motion("velocity", {"from": "6 m/s", "acceleration": "2 m/s²", "time": "3 s"})
    (graph,) = described_motion(body, [text])
    assert graph.points and graph.points[-1] == [3, 12]


def test_unsigned_speed_increase_follows_negative_motion() -> None:
    text = "West at 8 m/s, speeding up at 0.5 m/s² for 4 s. East is positive."
    stage = {"from": "-8 m/s", "acceleration": "-0.5 m/s²", "time": "4 s"}
    (graph,) = described_motion(motion("velocity", stage), [text])
    assert graph.points and graph.points[-1] == [4, -10]
    assert not described_motion(motion("velocity", dict(stage, acceleration="0.5 m/s²")), [text])


@pytest.mark.parametrize("start", ["−8", "-8"])
def test_written_sign_is_applied_once(start: str) -> None:
    text = f"Initially {start} m/s westward, east positive, acceleration −0.5 m/s² for 4 s"
    stage = {"from": "-8 m/s", "acceleration": "-0.5 m/s²", "time": "4 s"}
    (v,) = described_motion(motion("velocity", stage), [text])
    assert v.points and v.points[0] == [0, -8] and v.points[-1] == [4, -10]
    assert not described_motion(motion("velocity", dict(stage, **{"from": "8 m/s"})), [text])


@pytest.mark.parametrize(("initial", "rate"), [(20, -2), (-20, 2)])
def test_braking_stop_splits_all_axes_and_carries_rest(initial: int, rate: int) -> None:
    text = f"At {initial} m/s a car brakes at 2 m/s² for 15 s, then stays still for 3 s."
    body = motion(
        "velocity speed distance acceleration",
        {"from": f"{initial} m/s", "acceleration": f"{rate} m/s²", "time": "15 s"},
        {"time": "3 s"},
    )
    v, speed, distance, acceleration = described_motion(body, [text])
    for graph, end in [(v, 0), (speed, 0), (distance, 100), (acceleration, 0)]:
        assert graph.points and [10, end] in graph.points
        assert graph.points[-1] == [18, end]
        assert all(y == end for t, y in graph.points if t > 10)
    assert acceleration.points and [10, rate] in acceleration.points


@pytest.mark.parametrize(("u", "time", "expected"), [(20, 15, 100), (20, 6, 84), (-20, 6, 84)])
def test_braking_graph_and_verified_distance_agree(u: int, time: int, expected: int) -> None:
    from app.core.config import Settings
    from app.modules.physics import build_verified_physics_block, extract_physics_intent

    text = f"A car is going {u} m/s and brakes at 2 m/s². How far does it go in the next {time} seconds?"
    intent = extract_physics_intent(text)
    assert intent and intent.physics_op == "suvat_distance"
    answer = build_verified_physics_block(intent, Settings(physics_enabled=True))
    assert answer and answer.display_answer and str(expected) in answer.display_answer
    stage = {"from": f"{u} m/s", "time": f"{time} s", "acceleration": f"{-2 if u > 0 else 2} m/s²"}
    (graph,) = described_motion(motion("distance", stage), [text])
    assert graph.points and graph.points[-1] == [time, expected]


@pytest.mark.parametrize(
    ("initial", "asked", "end"),
    [
        (20, "distance", 100),
        (20, "velocity", 0),
        (-20, "displacement", -100),
        (-20, "distance", 100),
    ],
)
def test_verified_motion_graph_keeps_the_stop(initial: int, asked: str, end: int) -> None:
    from app.modules.physics import extract_physics_intent
    from app.modules.physics.solver import solve_physics

    q = f"A car at {initial} m/s brakes at 2 m/s². Find the {asked} after 15 s."
    intent = extract_physics_intent(q)
    assert intent
    result = solve_physics(intent)
    assert result.quantities[0].value == end
    (graph,) = result.graph_specs
    assert graph.points and [10, end] in graph.points
    assert graph.points[-1] == [15, end]
    assert all(y == end for t, y in graph.points if t >= 10)


@pytest.mark.parametrize("initial", ["From a standstill", "Initially motionless"])
def test_every_timed_interval_must_be_drawn(initial: str) -> None:
    text = f"{initial}, accelerates at 2 m/s² for 4 s then coasts for 3 s."
    first = {"from": "0", "acceleration": "2 m/s²", "time": "4 s"}
    assert not described_motion(motion("distance", first), [text])
    (d,) = described_motion(motion("distance", first, {"time": "3 s"}), [text])
    assert d.points and d.points[-1] == [7, 40]


@pytest.mark.parametrize(("positive", "expected"), [("east", 2), ("west", -2)])
def test_acceleration_only_keeps_the_axis_without_inventing_speed(
    positive: str, expected: int
) -> None:
    q = f"A car travels west and decelerates at 2 m/s² for 3 s. Take {positive} as positive."
    stage = {"acceleration": f"{expected} m/s²", "time": "3 s"}
    (a,) = described_motion(motion("acceleration", stage), [q])
    assert a.points and a.points[-1] == [3, expected]
    wrong = dict(stage, acceleration=f"{-expected} m/s²")
    assert not described_motion(motion("acceleration", wrong), [q])


@pytest.mark.parametrize(
    ("requested", "proposed", "expected"),
    [("speed", "velocity", 6), ("velocity", "speed", -6)],
)
def test_automatic_graph_uses_the_asked_quantity(
    requested: str, proposed: str, expected: int
) -> None:
    body = motion(proposed, {"from": "-12 m/s", "acceleration": "3 m/s²", "time": "2 s"})
    question = f"A car at -12 m/s brakes at 3 m/s². What is its final {requested} after 2 s?"
    (graph,) = described_motion(body, [question])
    assert graph.quantity == requested
    assert graph.points and graph.points[-1] == [2, expected]
    (explicit,) = described_motion(body, [question + f" Draw the {proposed}-time graph."])
    assert explicit.quantity == proposed


_STAGE = {"from": "0", "acceleration": "2 m/s²", "time": "4 s"}


@pytest.mark.parametrize(
    ("q", "stages"),
    [
        (
            "A car moves west at 8 m/s, speeding up at 0.5 m/s² for 4 s. East is positive.",
            [{"from": "8 m/s", "acceleration": "0.5 m/s²", "time": "4 s"}],
        ),
        (
            "A car travels at 20 m/s and brakes at 2 m/s² for 15 s until it stops.",
            [{"from": "0", "acceleration": "-2 m/s²", "time": "15 s"}],
        ),
        (
            "From rest, accelerate at 2 m/s² for 4 s, then accelerate at 3 m/s² for 3 s.",
            [_STAGE, {"time": "3 s"}],
        ),
    ],
)
def test_a_description_that_drops_or_turns_a_given_draws_nothing(
    q: str, stages: list[dict[str, str]]
) -> None:
    body = json.dumps({"kind": "motion", "graphs": ["velocity"], "stages": stages})
    assert not described_motion(body, [q + " Draw the velocity-time graph."])


def test_rest_before_a_reached_speed_still_draws() -> None:
    q = "From rest a car accelerates to 8 m/s at 2 m/s² for 4 s. Draw the velocity-time graph."
    body = json.dumps({"kind": "motion", "graphs": ["velocity"], "stages": [_STAGE]})
    (graph,) = described_motion(body, [q])
    assert graph.points[-1] == [4, 8]


@pytest.mark.parametrize(
    ("q", "value"),
    [
        # The final velocity alone gives the way it travels: u = -12, a = +3.
        ("A car brakes at 3 m/s² and reaches -6 m/s after 2 s. Find the distance travelled.", 18),
        # A braking that is over gives the next rate no sign.
        (
            "After braking, a car moves at 6 m/s and accelerates at 2 m/s² for 3 s. "
            "Find its final velocity.",
            12,
        ),
        ("A car at 20 m/s brakes at 2 m/s² for 3 s. Find its final velocity.", 14),
    ],
)
def test_a_rate_takes_its_sign_from_its_own_action(q: str, value: float) -> None:
    intent = extract_physics_intent(q)
    assert intent and solve_physics(intent).quantities[0].value == pytest.approx(value)


@pytest.mark.parametrize("leg", ["on the outward leg", "on the way back", "the first time"])
def test_one_named_crossing_is_not_answered_with_both(leg: str) -> None:
    q = (
        "An object has initial velocity 10 m/s and constant acceleration -2 m/s². "
        "Find its velocity at a displacement of 16 m"
    )
    assert extract_physics_intent(f"{q}.")
    assert extract_physics_intent(f"{q} {leg}.") is None


@pytest.mark.parametrize(("distance", "said"), [(18, False), (24, False), (30, True)])
def test_return_leg_is_named_only_past_the_turn(distance: int, said: bool) -> None:
    q = (
        "An object has initial velocity -12 m/s and constant acceleration 3 m/s². "
        f"Find its velocity after it has travelled {distance} m."
    )
    condition = motion_condition(extract_physics_intent(q))
    assert (condition is not None and "both legs" in condition) is said
