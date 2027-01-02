"""Follow a selected problem through to the solver-owned pictures."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.chat.decision import posed_read
from app.modules.chat.decision.posed_read import PosedChange, PosedPick
from app.modules.chat.drawn_picture import replay_scene, solve_draws
from app.modules.chat.prompt.prompt_builder import fetch_subject
from app.modules.chat.turn_prep.followups import resolve_posed_followup, resolve_subject_followup
from app.services.solving import VerifiedPhysicsBlock, VerifiedSolveBlock
from app.services.subjects.registry import subject_adapter

pytestmark = pytest.mark.usefixtures("thread_sympy_executor")
_CAR = "A car moving at 20 m/s brakes uniformly to rest in 4 seconds. Find the stopping distance."
_LAUNCH = "A projectile leaves the ground at 25 m/s at 60 degrees above horizontal. What is its maximum height?"


def _finalized(solved: VerifiedSolveBlock, text: str) -> str:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.finalize.finalize_subjects import (
        mark_server_cards,
        subject_fences,
        tidy_and_drop_unverified_notes,
    )
    from app.modules.chat.turn_prep import StreamContext

    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="everyday-chat",
        prompt_messages=[],
        run_title=False,
        user_message_content="Can you animate it?",
        reserved_tokens=0,
        max_output_tokens=0,
        verified_subject=solved,
        instant_reply=text,
    )
    state = FinalizeState(
        deps=MagicMock(),
        settings=Settings(),
        ctx=ctx,
        raw=text,
        text=text,
        usage={},
        outcome=None,
        was_cancelled=False,
        should_cancel=None,
    )
    state.text = subject_fences(solved.subject)(state)
    state.text = mark_server_cards(state)
    return tidy_and_drop_unverified_notes(state)


def _path(block: object) -> list[list[float]]:
    assert isinstance(block, VerifiedPhysicsBlock)
    specs = [block.canonical_fence, *block.canonical_fences]
    paths = [s["bodies"][0]["path"] for s in specs if s and s.get("bodies")]
    assert len(paths) == 1
    return list(paths[0])


@pytest.mark.asyncio
async def test_replaying_the_same_solve_enables_motion_without_mixing_in_the_request() -> None:
    line = "Can you animate that motion using your working?"
    settings = Settings()
    plain = await fetch_subject(_CAR, settings)
    assert not solve_draws(plain.verified, "diagram")
    follow = resolve_subject_followup(line, [], _CAR, asked=True, replay=True)
    assert follow.physics == _CAR
    shown = await fetch_subject(
        line, settings, physics_followup_problem=follow.physics, show_motion=True
    )
    assert replay_scene(plain.verified) is None
    assert (replay_scene(shown.verified) or "").startswith("```simulation")
    path = _path(shown.verified)
    assert [path[i][0] for i in (0, len(path) // 2, -1)] == [0, 30, 40]


@pytest.mark.asyncio
@pytest.mark.parametrize("same", [True, False])
async def test_a_new_value_after_a_picture_only_replay_uses_the_right_setup(same: bool) -> None:
    settings = Settings()
    original = (await fetch_subject(_LAUNCH, settings)).verified
    assert original is not None
    scene = replay_scene(original)
    assert scene
    picture = _finalized(original, scene)
    reply = _finalized(original, "The maximum height is 23.89 m.\n\n" + scene)
    recent = [
        SimpleNamespace(role=role, content=content)
        for role, content in [
            ("user", _LAUNCH),
            ("assistant", reply),
            ("user", "Can you animate it?"),
            ("assistant", picture if same else picture.replace("Projectile", "Other")),
        ]
    ]
    line = "Change the launch speed to 15 m/s and animate it again."
    pick = PosedPick(kind="change", message=1, changes=[PosedChange(given="25 m/s", new="15 m/s")])
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=pick)):
        posed = await posed_read.read_posed(settings, line, recent)
    if not same:
        assert posed is None
        return
    assert posed is not None
    follow = resolve_posed_followup(line, posed.problem, posed.reply, posed.changes)
    assert follow.physics == _LAUNCH.replace("25 m/s", "15 m/s")
    changed = await fetch_subject(line, settings, physics_followup_problem=follow.physics)
    path = _path(changed.verified)
    assert max(y for _, y in path) - path[0][1] == pytest.approx(8.60, abs=0.01)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("problem", "line"),
    [
        (
            "Balance CH4 + O2 -> CO2 + H2O.",
            "Can you animate this reaction using those coefficients?",
        ),
        (
            "What volume of 0.100 M NaOH will neutralize 25.0 mL of 0.200 M HCl?",
            "Show the titration with the volumes from that calculation.",
        ),
    ],
)
async def test_chemistry_replays_only_the_selected_unchanged_scene(problem: str, line: str) -> None:
    settings = Settings()
    solved = (await fetch_subject(problem, settings)).verified
    assert solved and solve_draws(solved, "diagram")
    assert (replay_scene(solved) or "").startswith("```chem_scene")
    cards = subject_adapter("chemistry").fence.cards(solved)
    history = [
        dict(role="user", content=problem),
        dict(role="assistant", content="\n\n".join(cards)),
    ]
    assert resolve_subject_followup(line, history, problem, replay=True).chemistry == problem
    assert resolve_subject_followup(line, history, problem, asked=True).chemistry == problem
    assert resolve_subject_followup("Show ethanol", history, problem, asked=True).chemistry is None
    for change in ("with twice the acid volume", "with double the HCl", "with 0.300 M HCl"):
        again = f"Show it again {change}"
        assert resolve_subject_followup(again, history, problem, asked=True).chemistry != problem
    assert resolve_subject_followup(line, history, problem).chemistry is None
    assert (
        resolve_subject_followup(
            line, [*history, dict(role="user", content="another problem")], problem, replay=True
        ).chemistry
        is None
    )
    assert (
        resolve_subject_followup("Use 42 mL instead", history, problem, replay=True).chemistry
        != problem
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("replay", [True, False])
async def test_repeated_replays_use_the_verified_source_even_after_prompt_formatting(
    replay: bool,
) -> None:
    from app.modules.chat.decision import referent_read
    from app.modules.chat.prompt.prompt_window import strip_prompt_owned_fences
    from app.modules.chat.turn_prep import augment
    from app.modules.chat.turn_prep.request import TurnRequest
    from app.services.subjects.dispatch import read_subject

    settings = Settings()
    problem = "Balance CH4 + O2 -> CO2 + H2O. Show the working and animate the atoms."
    solved = (await fetch_subject(problem, settings)).verified
    assert solved
    scene = replay_scene(solved)
    assert scene
    cards = _finalized(solved, scene)
    assert "verified: true" in cards and scene in cards
    rows = [
        ("user", problem),
        ("assistant", _finalized(solved, "Working\n\n" + scene) + "\n\nTry another?"),
        ("user", "Animate the CH4 reaction."),
        ("assistant", "Atoms regroup without changing counts.\n\n" + cards),
        ("user", "Show that same process once more."),
        ("assistant", cards),
    ]
    line = "Can you animate that reaction once more?"
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="auto",
        content=line,
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=[SimpleNamespace(role=r, content=c) for r, c in rows],
    )
    prompt = [dict(role=r, content=strip_prompt_owned_fences(c)) for r, c in rows]
    await read_subject(line, settings)
    pick = AsyncMock(return_value=referent_read.ReferentPick(message=1, replay=replay))
    with (
        patch.object(augment, "read_shows_it", AsyncMock(return_value=True)),
        patch.object(referent_read, "pick_referent", pick),
    ):
        follow, ref = await augment._turn_followup(request, settings, prompt, small_talk=False)
    assert ref and ref.replay == replay and follow.chemistry == problem
    assert pick.await_args is not None
    assert pick.await_args.args[2].count("] User:") == 1
    for changed in (
        cards + "\nExplanation",
        cards[:-3],
        cards.replace("2 O₂", "3 O₂"),
        cards.replace("balance", "different"),
    ):
        assert referent_read.problem_end([*rows[:-1], ("assistant", changed)]) == len(rows)
    assert referent_read.problem_end([*rows[:-2], ("user", "Use 3 mol"), rows[-1]]) == len(rows)


def test_presentation_metadata_is_owned_by_the_subjects_shape_reader() -> None:
    problem = "Why is water bent but carbon dioxide linear?"
    history = [dict(role="user", content=problem), dict(role="assistant", content="Water is bent.")]
    assert (
        resolve_subject_followup("Show both in 3D", history, problem, asked=True).chemistry
        == problem
    )
    assert not resolve_subject_followup(
        "Show both in 3D at 45 degrees", history, problem, asked=True
    ).found


@pytest.mark.asyncio
async def test_changed_value_alongside_quoted_and_unchanged_givens() -> None:
    problem = (
        "A ball is launched at 25 m/s at 60 degrees above the horizontal. Take g = 9.81 m/s². "
        "Find the maximum height, show your work and animate the flight."
    )
    line = (
        "Now use 15 m/s instead of 25 m/s. Keep 60 degrees and g = 9.81 m/s². "
        "Show the new maximum height and animate it."
    )
    settings = Settings()
    recorded = (await fetch_subject(problem, settings)).verified
    assert recorded
    recent = [
        SimpleNamespace(role="user", content=problem),
        SimpleNamespace(role="assistant", content=_finalized(recorded, "Working")),
    ]
    pick = PosedPick(
        kind="change",
        message=1,
        changes=[PosedChange(given="25 m/s", new="15 m/s")],
    )
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=pick)):
        posed = await posed_read.read_posed(settings, line, recent, claimed="physics")
    assert posed
    follow = resolve_posed_followup(line, posed.problem, posed.reply, posed.changes)
    assert follow.physics == problem.replace("25 m/s", "15 m/s")
    solved = (await fetch_subject(line, settings, physics_followup_problem=follow.physics)).verified
    path = _path(solved)
    assert path[-1][0] == pytest.approx(19.86, abs=0.01)
    assert not resolve_posed_followup(line, problem, posed.reply, [(None, "15 m/s")]).found
    for extra in ("45 degrees", "60 radians", "15 m/s", "1 kg"):
        assert not resolve_posed_followup(
            line + " Also " + extra, problem, posed.reply, posed.changes
        ).found


@pytest.mark.asyncio
@pytest.mark.parametrize("motion", [True, False])
async def test_narrated_motion_reaches_the_solver_without_suppressing_the_explanation(
    motion: bool,
) -> None:
    from app.modules.chat.decision import referent_read
    from app.modules.chat.turn_prep import augment
    from app.modules.chat.turn_prep.request import TurnRequest
    from app.modules.turn_reading.plan import single_plan

    line = "Can you animate that motion and explain the braking?"
    settings = Settings()
    rows = [
        SimpleNamespace(role="user", content=_CAR),
        SimpleNamespace(role="assistant", content="40 m"),
    ]
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        content=line,
        model="auto",
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=rows,
    )
    pick = referent_read.ReferentPick.model_validate(dict(message=1, motion=motion, replay=False))
    with patch.object(referent_read, "pick_referent", AsyncMock(return_value=pick)):
        ref = await referent_read.read_referent(settings, line, rows, asked=True)
    assert ref and not ref.replay
    follow = resolve_subject_followup(line, [], ref.problem, asked=True)
    assert follow.physics == _CAR
    fetched = await augment._fetch_subject_with_priors(
        request, MagicMock(), settings, MagicMock(), [], follow, single_plan(line), ref
    )
    assert fetched.verified
    scene = replay_scene(fetched.verified)
    assert bool(scene) == motion
    if motion:
        path = _path(fetched.verified)
        assert [path[i][0] for i in (0, len(path) // 2, -1)] == [0, 30, 40]
        augmented = augment.Augmentation([], verified_subject=fetched.verified)
        assert await augment._reply_for_followup(request, settings, follow, ref, augmented) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ask", ["Animate it", "Show it moving", "Can you animate that motion using your working?"]
)
async def test_first_playback_preserves_the_verified_setup_for_changes(ask: str) -> None:
    from app.modules.chat.decision.referent_read import problem_end

    settings = Settings()
    original = (await fetch_subject(_CAR, settings)).verified
    moving = (await fetch_subject(_CAR, settings, show_motion=True)).verified
    assert original and moving and not replay_scene(original)
    scene = replay_scene(moving)
    assert scene
    replay = _finalized(moving, scene)
    rows = [
        ("user", _CAR),
        ("assistant", _finalized(original, "Working")),
        ("user", ask),
        ("assistant", replay),
    ]
    assert problem_end(rows) == 2
    assert problem_end([*rows[:-1], ("assistant", replay.replace("40", "42"))]) == 4
    assert problem_end([*rows[:-2], ("user", "Change the motion"), rows[-1]]) == 4
    recent = [SimpleNamespace(role=r, content=c) for r, c in rows]
    line = "What if the braking time were 8 seconds?"
    pick = PosedPick(
        kind="change", message=1, changes=[PosedChange(given="4 seconds", new="8 seconds")]
    )
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=pick)):
        posed = await posed_read.read_posed(settings, line, recent)
    assert posed
    follow = resolve_posed_followup(line, posed.problem, posed.reply, posed.changes)
    assert follow.physics and "8 seconds" in follow.physics
    result = await fetch_subject(
        line, settings, physics_followup_problem=follow.physics, show_motion=True
    )
    assert _path(result.verified)[-1][0] == pytest.approx(80)


@pytest.mark.asyncio
@pytest.mark.parametrize("replay", [True, False])
async def test_checking_a_student_result_and_playing_the_motion(replay: bool) -> None:
    import asyncio

    from app.core.readings import LIVE_READ, begin_turn, keep_for_turn
    from app.modules.chat.decision import referent_read
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep import augment
    from app.modules.chat.turn_prep.request import TurnRequest
    from app.modules.turn_reading.plan import single_plan
    from app.services.subjects.dispatch import read_subject

    problem = "A rock falls from rest for 3 seconds. Use g = 10 m/s². How far does it fall? Please give me just one hint and wait. Let me solve it myself."
    line = "I get 45 m now. Is that right? Please show the full calculation and animate the fall."
    rows = [
        ("user", problem),
        ("assistant", "What equation relates distance and time?"),
        ("user", "My guess is 30 m."),
        ("assistant", "How did you arrive at 30 m?"),
    ]
    settings = Settings()
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        content=line,
        model="auto",
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=[SimpleNamespace(role=r, content=c) for r, c in rows],
    )
    begin_turn()
    await read_subject(line, settings)
    decision = TurnDecision(
        live=False, think=False, subject="physics", follow="answer", picture="diagram"
    )
    keep_for_turn(LIVE_READ, asyncio.create_task(asyncio.sleep(0, result=decision)))
    pick = referent_read.ReferentPick(message=1, motion=True, replay=replay)
    with patch.object(referent_read, "pick_referent", AsyncMock(return_value=pick)):
        follow, ref = await augment._turn_followup(
            request, settings, [dict(role=r, content=c) for r, c in rows], small_talk=False
        )
    assert ref and not ref.replay and follow.physics == problem
    result = await augment._fetch_subject_with_priors(
        request, MagicMock(), settings, MagicMock(), [], follow, single_plan(line), ref
    )
    path = _path(result.verified)
    assert abs(path[-1][1] - path[0][1]) == pytest.approx(45)
    assert not resolve_subject_followup(line, [], problem, asked=True).found
    for changed in (line + " Use 5 s instead.", "Use 6 seconds.", "Try 15 m/s²."):
        assert not resolve_subject_followup(
            changed, [], problem, asked=True, checking_answer=True
        ).found


@pytest.mark.asyncio
@pytest.mark.parametrize("motion", [True, False])
async def test_separate_presentation_part_keeps_motion_out_of_the_solver_data(motion: bool) -> None:
    from app.modules.chat.turn_prep import augment
    from app.modules.chat.turn_prep.followups import SubjectFollowup
    from app.modules.chat.turn_prep.reading import plan_of
    from app.modules.chat.turn_prep.request import TurnRequest

    problem = (
        "A car starts at 12 m/s and brakes uniformly to rest in 6 seconds. How far does it travel?"
    )
    line = problem + (
        " Show the calculation and animate the motion."
        if motion
        else " Show the calculation and explain the formula."
    )
    settings = Settings()
    plan = plan_of(line, settings)
    assert plan.multi and plan.of_kind("solve")[0].text == problem
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        content=line,
        model="auto",
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
    )
    result = await augment._fetch_subject_with_priors(
        request, MagicMock(), settings, MagicMock(), [], SubjectFollowup(), plan, None
    )
    assert result.verified
    assert bool(replay_scene(result.verified)) is motion
    if motion:
        path = _path(result.verified)
        assert [path[i][0] for i in (0, len(path) // 2, -1)] == [0, 27, 36]


@pytest.mark.asyncio
async def test_motion_request_in_a_changed_problem_uses_the_new_values() -> None:
    line = "What if the braking time were 8 seconds? Animate the new motion."
    follow = resolve_posed_followup(line, _CAR, "40 m", [("4 seconds", "8 seconds")])
    assert follow.physics and "8 seconds" in follow.physics
    result = await fetch_subject(line, Settings(), physics_followup_problem=follow.physics)
    assert _path(result.verified)[-1][0] == pytest.approx(80)


@pytest.mark.asyncio
async def test_replay_preserves_the_graph_and_simulation_together() -> None:
    from app.modules.chat.decision.referent_read import problem_end
    from app.services.text.md_fence_scan import iter_fences

    problem = "period of a 0.5 kg mass on a spring with k = 200 N/m"
    solved = (await fetch_subject(problem, Settings())).verified
    assert solved
    scene = replay_scene(solved)
    assert scene
    cards = _finalized(solved, scene)
    fences = list(iter_fences(cards))
    assert {f.lang for f in fences} == {"answer", "graph", "simulation"}
    rows = [("user", problem), ("assistant", _finalized(solved, "Working")), ("user", "Animate it")]
    assert problem_end([*rows, ("assistant", cards)]) == 2
    for f in fences:
        changed = cards[: f.body_start] + "different" + cards[f.body_start :]
        assert problem_end([*rows, ("assistant", changed)]) == 4


@pytest.mark.asyncio
async def test_a_long_change_can_restate_units_without_naming_its_subject() -> None:
    from app.modules.chat.turn_prep import augment
    from app.modules.chat.turn_prep.request import TurnRequest
    from app.services.subjects.dispatch import read_subject

    line = "What changes if the angle becomes 30 degrees? Keep the launch speed and gravity the same. Animate it again."
    rows = [
        SimpleNamespace(role="user", content=_LAUNCH),
        SimpleNamespace(role="assistant", content="23.9 m"),
    ]
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="auto",
        content=line,
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=rows,
    )
    pick = PosedPick(
        kind="change", message=1, changes=[PosedChange(given="60 degrees", new="30 degrees")]
    )
    # Prime the current turn's subject as production does before augmentation.
    assert await read_subject(line, Settings()) is None
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=pick)):
        follow, _ = await augment._turn_followup(request, Settings(), [], small_talk=False)
    assert follow.physics == _LAUNCH.replace("60 degrees", "30 degrees")


@pytest.mark.asyncio
async def test_chained_answers_keep_the_motion_request() -> None:
    question = (
        "car going 72 km/h slams the brakes and stops in 4 s. whats the deceleration "
        "and how far does it go before stopping"
    )
    settings = Settings()
    original = (await fetch_subject(question, settings)).verified
    moving = (await fetch_subject(question, settings, show_motion=True)).verified
    assert original and isinstance(moving, VerifiedPhysicsBlock) and len(moving.physics_parts) == 2
    assert original.display_answer == moving.display_answer
    assert _path(moving)[-1][0] == pytest.approx(40)


@pytest.mark.asyncio
async def test_motion_with_changed_givens_checks_the_selected_problem() -> None:
    from app.core.readings import begin_turn
    from app.modules.chat.decision import referent_read
    from app.modules.chat.turn_prep import augment
    from app.modules.chat.turn_prep.request import TurnRequest
    from app.services.subjects.dispatch import read_subject

    begin_turn()
    line = "Can you animate it with the angle changed to 30 degrees?"
    settings = Settings()
    solved = (await fetch_subject(_LAUNCH, settings)).verified
    assert solved
    rows = [("user", _LAUNCH), ("assistant", _finalized(solved, "Working"))]
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="auto",
        content=line,
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=[SimpleNamespace(role=r, content=c) for r, c in rows],
    )
    await read_subject(line, settings)
    selected = referent_read.ReferentPick(message=1, motion=True, replay=False)
    change = PosedPick(
        kind="change", message=1, changes=[PosedChange(given="60 degrees", new="30 degrees")]
    )
    with (
        patch.object(augment, "read_shows_it", AsyncMock(return_value=True)),
        patch.object(referent_read, "pick_referent", AsyncMock(return_value=selected)),
        patch.object(posed_read, "pick_posed", AsyncMock(return_value=change)),
    ):
        follow, ref = await augment._turn_followup(
            request, settings, [dict(role=r, content=c) for r, c in rows], small_talk=False
        )
    assert ref and ref.motion and not ref.replay
    assert follow.physics == ref.problem == _LAUNCH.replace("60 degrees", "30 degrees")


@pytest.mark.parametrize(
    "line",
    ["Animate it with twice the braking time.", "Show the motion with half the starting speed"],
)
def test_motion_with_a_scaled_given_never_reuses_the_old_answer(line: str) -> None:
    """The unchanged 40 m and its path were shown as the answer for 8 seconds of braking."""
    rows = [dict(role="user", content=_CAR), dict(role="assistant", content="40 m")]
    follow = resolve_subject_followup(line, rows, _CAR, asked=True)
    assert follow.physics != _CAR
    assert not follow.found or "4 seconds" not in (follow.physics or "")


@pytest.mark.asyncio
async def test_motion_asked_with_another_quantity_answers_that_quantity_too() -> None:
    line = "Animate it and find the deceleration."
    rows = [dict(role="user", content=_CAR), dict(role="assistant", content="40 m")]
    follow = resolve_subject_followup(line, rows, _CAR, asked=True)
    assert follow.physics
    solved = await fetch_subject(
        line, Settings(), physics_followup_problem=follow.physics, show_motion=True
    )
    assert isinstance(solved.verified, VerifiedPhysicsBlock)
    assert len(solved.verified.physics_parts) == 2
    shown = solved.verified.display_answer or ""
    assert "5" in shown and "40" in shown


def test_as_much_again_is_no_restated_given() -> None:
    """12 kg at 8 m/s² needs 96 N: "gains 6 kg" was read as the trolley's own 6 kg, 48 N."""
    trolley = "A 6 kg trolley accelerates at 7 m/s². What is the net force?"
    change = [("7 m/s²", "8 m/s²")]
    gained = "What if it gains 6 kg and acceleration is 8 m/s²?"
    assert not resolve_posed_followup(gained, trolley, "42 N", change).found
    restated = "What if the 6 kg trolley accelerates at 8 m/s²?"
    assert resolve_posed_followup(restated, trolley, "42 N", change).found


def test_another_length_asked_beside_a_replay_is_asked() -> None:
    problem = (
        "A ball is launched at 20 m/s at 30 degrees above the horizontal. Find its maximum height."
    )
    follow = resolve_subject_followup("Animate it and find the range.", [], problem, asked=True)
    assert follow.physics and "find the range" in follow.physics
    same = resolve_subject_followup("Animate it and find the height.", [], problem, asked=True)
    assert same.physics == problem
