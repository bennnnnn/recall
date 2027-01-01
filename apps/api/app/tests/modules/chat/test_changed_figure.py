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
