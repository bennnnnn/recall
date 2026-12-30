"""Follow a selected problem through to the solver-owned pictures."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.chat.decision import posed_read
from app.modules.chat.decision.posed_read import PosedChange, PosedPick
from app.modules.chat.drawn_picture import replay_scene, solve_draws
from app.modules.chat.prompt.prompt_builder import fetch_subject
from app.modules.chat.turn_prep.followups import resolve_posed_followup, resolve_subject_followup
from app.services.solving import VerifiedPhysicsBlock
from app.services.subjects.registry import subject_adapter

pytestmark = pytest.mark.usefixtures("thread_sympy_executor")
_CAR = "A car moving at 20 m/s brakes uniformly to rest in 4 seconds. Find the stopping distance."
_LAUNCH = "A projectile leaves the ground at 25 m/s at 60 degrees above horizontal. What is its maximum height?"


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
    picture = next(
        f for f in subject_adapter("physics").fence.cards(original) if f.startswith("```simulation")
    )
    reply = "The maximum height is 23.89 m.\n\n" + picture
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
    from uuid import uuid4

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
    cards = (
        "**Answer**\n\n```answer\nverified: true\nnotation: chemistry\nCH₄ + 2 O₂ → CO₂ + 2 H₂O\n```\n\n"
        + scene
    )
    rows = [
        ("user", problem),
        ("assistant", "Working\n\n" + cards + "\n\nTry another?"),
        ("user", "Animate it again using those coefficients."),
        ("assistant", cards),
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
        patch.object(augment, "_asks_to_see_by_read", AsyncMock(return_value=True)),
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
