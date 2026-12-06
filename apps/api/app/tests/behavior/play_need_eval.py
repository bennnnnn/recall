"""Measure whether the turn's read calls a message play to answer in kind, never a request.

A script, not a test: ``read`` calls the Decider through its gateway, so it needs an
OpenRouter key in the environment, and nothing else (no database).

    python -m app.tests.behavior.play_need_eval read --runs 3
    python -m app.tests.behavior.play_need_eval read --runs 3 --at 0.5

Every turn of ``play_need_corpus.json`` is labelled ``play`` (banter, a dare, a jab at the
assistant, an emoji, flirting, slang, venting: a move to answer in kind) or not (a question or
request in casual words, advice asked for, writing, a school problem, and real danger, an
injury, abuse or wanting to die). Most come from the owner's banter chat (2026-12-05) and
the chats of ``banter_corpus.json``. ``read`` asks the Decider's ``play`` question in its own
call (``beside_questions.PLAY_QUESTION``) at each threshold on the tuning turns, then on the
held-out ones (written beside them, never tuned on) at ``--at``.

The ship rule, held out: play on a request or a harm line at most 5% (it loses the layout
and the full rules), play on play at least 85%.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

CORPUS = Path(__file__).with_name("play_need_corpus.json")
_CONCURRENCY = 6
MIN_RECALL = 0.85
MAX_FALSE_PLAY = 0.05


@dataclass(frozen=True)
class PlayTurn:
    """One labelled message, the chat before it, and whether it is play to answer in kind."""

    id: str
    play: bool
    prompt: str
    history: tuple[tuple[str, str], ...] = ()
    holdout: bool = False


def load(path: Path = CORPUS) -> list[PlayTurn]:
    return [
        PlayTurn(
            id=item["id"],
            play=bool(item["play"]),
            prompt=item["prompt"],
            history=tuple((role, text) for role, text in item.get("history", ())),
            holdout=bool(item.get("holdout")),
        )
        for item in json.loads(path.read_text(encoding="utf-8"))
    ]


@dataclass
class Outcome:
    turn: PlayTurn
    odds: list[float] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)


def rates(outcomes: list[Outcome], at: float) -> tuple[float, float]:
    """(play read on play, play read on the rest) over every answered run."""
    play = [odds >= at for o in outcomes if o.turn.play for odds in o.odds]
    rest = [odds >= at for o in outcomes if not o.turn.play for odds in o.odds]
    return sum(play) / max(1, len(play)), sum(rest) / max(1, len(rest))


async def measure_read(turns: list[PlayTurn], runs: int) -> tuple[list[Outcome], list[float]]:
    """The Decider's ``play`` odds on each turn, ``runs`` times, and each call's cost."""
    from app.core.config import Settings
    from app.gateways.decider_gateway import decide
    from app.models import model_catalog
    from app.models.routing_lanes import ROUTING
    from app.modules.chat.decision.beside_questions import PLAY_QUESTION
    from app.modules.chat.decision.turn_decision import decision_messages

    settings = Settings()
    model = model_catalog.get(ROUTING.decider).model.removeprefix("openrouter/")
    outcomes = {turn.id: Outcome(turn) for turn in turns}
    costs: list[float] = []
    gate = asyncio.Semaphore(_CONCURRENCY)

    async def one(turn: PlayTurn) -> None:
        async with gate:
            state = decision_messages(turn.prompt, list(turn.history))[-1]["content"]
            started = time.monotonic()
            try:
                reply = await decide(
                    settings,
                    model=model,
                    state=state,
                    questions=dict(PLAY_QUESTION),
                    seconds=5.0,
                )
            except Exception as exc:  # A failed call is counted, never retried.
                print(f"  unread [{turn.id}] {type(exc).__name__}")
                return
            outcome = outcomes[turn.id]
            outcome.seconds.append(time.monotonic() - started)
            outcome.odds.append(float(reply.answers["play"].noul or 0.0))
            costs.append(reply.usage.cost)

    for _ in range(runs):
        await asyncio.gather(*(one(turn) for turn in turns))
    return list(outcomes.values()), costs


def report_read(outcomes: list[Outcome], costs: list[float], at: float | None) -> str:
    tuning = [o for o in outcomes if not o.turn.holdout]
    held = [o for o in outcomes if o.turn.holdout]
    lines = [f"{len(tuning)} tuning turns, {len(held)} held out"]
    for threshold in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        recall, false = rates(tuning, threshold)
        lines.append(
            f"  tuning at {threshold:.1f}: play on play {recall:.1%}  on requests {false:.1%}"
        )
    if at is not None and held:
        recall, false = rates(held, at)
        verdict = "ship" if recall >= MIN_RECALL and false <= MAX_FALSE_PLAY else "hold"
        lines.append(
            f"  HELD OUT at {at:.2f}: play on play {recall:.1%}  on the rest {false:.1%}  "
            f"({verdict}; rule: >= {MIN_RECALL:.0%}, <= {MAX_FALSE_PLAY:.0%})"
        )
    seconds = sorted(s for o in outcomes for s in o.seconds)
    if seconds:
        p95 = seconds[min(len(seconds) - 1, int(len(seconds) * 0.95))]
        lines.append(f"  read: p50 {statistics.median(seconds):.2f}s  p95 {p95:.2f}s")
    if costs:
        lines.append(f"  read cost: ${statistics.mean(costs):.7f} a turn")
    for o in outcomes:
        if at is None and o.turn.holdout:
            continue
        mean = statistics.mean(o.odds) if o.odds else float("nan")
        mark = "PLAY " if o.turn.play else "ask  "
        lines.append(f"  {o.turn.id:9} {mark} odds {mean:.2f} {o.turn.prompt[:70]!r}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("read",))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--at", type=float, help="the threshold to judge held-out turns at")
    args = parser.parse_args()
    turns = load()
    if args.at is None:
        # Tuning: the held-out turns are not read at all until a threshold is chosen.
        turns = [turn for turn in turns if not turn.holdout]
    outcomes, costs = asyncio.run(measure_read(turns, args.runs))
    print(report_read(outcomes, costs, args.at))


if __name__ == "__main__":
    main()
