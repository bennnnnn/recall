"""A topology change must be checked on the real chat figure path."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.config import Settings
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.figure_turn import _draw
from app.modules.chat.figure_values import contradicts_the_reply
from app.modules.physics.scene_drawing import figure_read
from app.modules.physics.schemas import SimulationBlockSpec

INITIAL = "A 6 V battery and two 3 ohm lamps are connected in series. Draw it."


async def changed(line: str, prior: str = INITIAL) -> str | None:
    async def decision() -> TurnDecision:
        return TurnDecision.model_validate(
            dict(live=False, subject="physics", follow="change", picture="diagram")
        )

    recent = [
        SimpleNamespace(role="user", content=prior),
        SimpleNamespace(role="assistant", content="1 A"),
    ]
    settings = Settings(physics_enabled=True, figure_read_enabled=True)
    sources: list[str] = []
    result = await _draw(
        settings, asyncio.create_task(decision()), line, recent, drawn_from=sources
    )
    if result:
        assert sources == [line, prior]
    return result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line",
    ["Put each in its own branch. Show me.", "En paralelo con la misma pila. Dibuja el circuito."],
)
async def test_rewire_without_a_rewritten_solve(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    reader = AsyncMock(return_value=[{"kind": "rewire", "arrangement": "parallel"}])
    monkeypatch.setattr(figure_read, "read_physics_picture", reader)
    result = await changed(line)
    reader.assert_awaited_once()
    assert reader.await_args and reader.await_args.args[1:] == (line, [INITIAL])
    assert result
    spec = SimulationBlockSpec.model_validate_json(result.splitlines()[1])
    assert spec.circuit and spec.circuit.load.parallel
    assert [a.label for a in spec.circuit.load.parallel] == ["3 Ω", "3 Ω"]
    assert spec.circuit.source.label == "6 V"
    # A single reply can mix mathematical markup for the parts and plain
    # text for the equivalent load. They still use the same unit.
    assert not contradicts_the_reply(result, r"Each has $3\,\Omega$. Equivalent 1.5 Ω.", INITIAL)
    assert contradicts_the_reply(result, r"Each has $8\,\Omega$. Equivalent 4 Ω.", INITIAL)


@pytest.mark.asyncio
async def test_new_measurements_or_unrelated_history_skip_the_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reader = AsyncMock()
    monkeypatch.setattr(figure_read, "read_physics_picture", reader)
    assert not await changed("Reconnect them in parallel with a 12 V battery. Draw it.")
    assert not await changed("Reconnect them in parallel. Draw it.", "A ball falls 3 m.")
    reader.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "blocks",
    [
        [],
        [{"kind": "rewire", "arrangement": "series"}],
        [{"kind": "rewire", "arrangement": "parallel", "voltage": 12}],
        [{"kind": "rewire", "arrangement": "parallel"}, {"kind": "other"}],
    ],
)
async def test_only_a_single_topology_change_can_reuse_supply(
    monkeypatch: pytest.MonkeyPatch, blocks: list[dict[str, object]]
) -> None:
    reader = AsyncMock(return_value=blocks)
    monkeypatch.setattr(figure_read, "read_physics_picture", reader)
    assert not await changed("Change the setup and redraw.")
    reader.assert_awaited_once()


@pytest.mark.parametrize(
    ("question", "line", "given", "new", "expected"),
    [
        (
            "At 3 m/s for 4 s.",
            "actually 6 seconds instead of 4",
            "4 s",
            "6 s",
            "At 3 m/s for 6 seconds.",
        ),
        ("90 g of ice", "80 grams now", "90 g", "80 g", "80 grams of ice"),
        ("15 pass in 5 s", "what if 20 go past?", "15", "20", "20 pass in 5 s"),
        ("Two legs of 4 s and 4 s", "6 s", "4 s", "6 s", None),
        ("At 30 m/s", "5 m", "30 m", "5 m", None),
        ("For 15 s", "5 s", "5 s", "7 s", None),
        ("For 5 s", "2 s longer", "5 s", "2 s", None),
        ("For 5 s", "8 minutes", "5 s", "8 s", None),
        ("For 5 s", "8 s at 10 m/s", "5 s", "8 s", None),
        ("For 5 s", "8 s", "5", "8", None),
        ("For 5 s", "8 s", "5 s", "9 s", None),
        ("90 g floats in water", "80 grams, in oil not water", "90 g", "80 g", None),
        ("90 g floats in water", "80 grams, not 90", "90 g", "80 g", "80 grams floats in water"),
    ],
)
def test_correction_uses_only_the_original_measurements(
    question: str, line: str, given: str, new: str, expected: str | None
) -> None:
    from app.modules.chat.decision.corrected_input import corrected_problem
    from app.modules.chat.decision.posed_read import PosedChange, PosedPick

    pick = PosedPick(kind="change", message=1, changes=[PosedChange(given=given, new=new)])
    assert corrected_problem(question, line, pick) == expected
    assert corrected_problem(question, line, pick.model_copy(update={"new_ask": True})) is None


async def test_teaching_figure_and_formal_reader_share_the_corrected_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.chat import formal_turn
    from app.modules.chat.decision import corrected_input
    from app.modules.chat.decision.posed_read import PosedChange, PosedPick

    prior = "A block of mass 90 g and volume 100 cm³ floats in water. How much is submerged?"
    line = "oops it's 80 grams"
    corrected = prior.replace("90 g", "80 grams")
    picked = PosedPick(kind="change", message=1, changes=[PosedChange(given="90 g", new="80 g")])
    task = asyncio.create_task(asyncio.sleep(0, result=picked))
    history = (("user", prior), ("assistant", "90%"))
    monkeypatch.setattr(corrected_input, "posed_started", lambda _: (history, task))
    reader = AsyncMock(
        return_value=[{"kind": "setup", "system": "buoyancy", "roles": ["mass", "volume"]}]
    )
    monkeypatch.setattr(figure_read, "_read_blocks", reader)
    decision = TurnDecision.model_validate(dict(live=False, subject="physics", follow="change"))
    read = asyncio.create_task(asyncio.sleep(0, result=decision))
    settings = Settings(
        physics_enabled=True, teaching_figures_enabled=True, figure_read_enabled=True
    )
    result = await _draw(settings, read, line, [])
    assert result and "80% submerged" in result
    assert reader.await_args and reader.await_args.args[1] == corrected
    answer = AsyncMock(return_value=None)
    adapter = SimpleNamespace(formal=SimpleNamespace(answer=answer))
    monkeypatch.setattr(formal_turn, "subject_adapter", lambda _: adapter)
    await formal_turn._work_out(settings, read, line, fallback=None)
    assert answer.await_args and answer.await_args.args[0] == corrected
