"""Measure the memory reads: does the Decider say yes only to the lines its question names?

A script, not a test: ``read`` calls the Decider through its gateway, so it needs an
OpenRouter key in the environment, and nothing else (no database).

    python -m app.tests.behavior.memory_read_eval self --runs 3
    python -m app.tests.behavior.memory_read_eval self --runs 3 --at 0.5
    python -m app.tests.behavior.memory_read_eval forget --runs 3 --at 0.5

``self``: ``self_need_corpus.json``, each turn labelled ``yes`` when it asks what Recall knows
about the user (all of it, more of it, one part of their life, or pushes back that it knows
more), or not (a topic, the assistant, a remember or forget, an earlier conversation, a task
that only uses a fact); the question is ``chat.decision.self_read.SELF_QUESTION``.

``forget``: ``forget_need_corpus.json``, each line naming a removal (the lines the forget read
is asked about), labelled ``yes`` when it asks Recall to forget something about the user, or
not (dropping the topic, editing a text or list, deleting a file or account, "don't
forget"); the question is ``chat.decision.forget_read.FORGET_QUESTION``.

Each run reads the question at each threshold on the tuning turns, then on the held-out ones
(written before any tuning) at ``--at``. The ship rule, held out: yes on at least 90% of the
asks, and on at most 10% of the rest.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_HERE = Path(__file__).parent
_CONCURRENCY = 6
MIN_RECALL = 0.90
MAX_FALSE_YES = 0.10


@dataclass(frozen=True)
class Read:
    """One memory read: its corpus and its question's name."""

    corpus: Path
    answer: str
    # A choice question's choices that are the yes; None for a noul.
    choice: tuple[str, ...] | None = None

    def questions(self) -> Mapping[str, dict[str, Any]]:
        from app.modules.chat.decision.forget_read import FORGET_QUESTION
        from app.modules.chat.decision.self_read import SELF_QUESTION

        return SELF_QUESTION if self.answer in SELF_QUESTION else FORGET_QUESTION


READS: dict[str, Read] = {
    "self": Read(_HERE / "self_need_corpus.json", "about_me"),
    "forget": Read(_HERE / "forget_need_corpus.json", "memory", ("forget", "mute")),
}


@dataclass(frozen=True)
class LabelledTurn:
    """One labelled message, the chat before it, and whether the read should say yes."""

    id: str
    yes: bool
    prompt: str
    history: tuple[tuple[str, str], ...] = ()
    holdout: bool = False


def load(path: Path) -> list[LabelledTurn]:
    return [
        LabelledTurn(
            id=item["id"],
            yes=bool(item["yes"]),
            prompt=item["prompt"],
            history=tuple((role, text) for role, text in item.get("history", ())),
            holdout=bool(item.get("holdout")),
        )
        for item in json.loads(path.read_text(encoding="utf-8"))
    ]


@dataclass
class Outcome:
    turn: LabelledTurn
    odds: list[float] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)


def rates(outcomes: list[Outcome], at: float) -> tuple[float, float]:
    """(yes on the turns labelled yes, yes on the rest) over every answered run."""
    asked = [odds >= at for o in outcomes if o.turn.yes for odds in o.odds]
    rest = [odds >= at for o in outcomes if not o.turn.yes for odds in o.odds]
    return sum(asked) / max(1, len(asked)), sum(rest) / max(1, len(rest))


async def measure_read(
    read: Read, turns: list[LabelledTurn], runs: int
) -> tuple[list[Outcome], list[float]]:
    """The Decider's odds on each turn, ``runs`` times, and each call's cost."""
    from app.core.config import Settings
    from app.gateways.decider_gateway import decide
    from app.models import model_catalog
    from app.models.routing_lanes import ROUTING
    from app.modules.chat.decision.turn_decision import decision_messages

    settings = Settings()
    model = model_catalog.get(ROUTING.decider).model.removeprefix("openrouter/")
    outcomes = {turn.id: Outcome(turn) for turn in turns}
    costs: list[float] = []
    gate = asyncio.Semaphore(_CONCURRENCY)

    async def one(turn: LabelledTurn) -> None:
        async with gate:
            state = decision_messages(turn.prompt, list(turn.history))[-1]["content"]
            started = time.monotonic()
            try:
                reply = await decide(
                    settings,
                    model=model,
                    state=state,
                    questions=dict(read.questions()),
                    seconds=5.0,
                )
            except Exception as exc:  # A failed call is counted, never retried.
                print(f"  unread [{turn.id}] {type(exc).__name__}")
                return
            outcome = outcomes[turn.id]
            outcome.seconds.append(time.monotonic() - started)
            answer = reply.answers[read.answer]
            odds = (
                sum(answer.probabilities.get(name, 0.0) for name in read.choice)
                if read.choice
                else answer.noul
            )
            outcome.odds.append(float(odds or 0.0))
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
            f"  tuning at {threshold:.1f}: yes on asks {recall:.1%}  on the rest {false:.1%}"
        )
    if at is not None and held:
        recall, false = rates(held, at)
        verdict = "ship" if recall >= MIN_RECALL and false <= MAX_FALSE_YES else "hold"
        lines.append(
            f"  HELD OUT at {at:.2f}: yes on asks {recall:.1%}  on the rest {false:.1%}  "
            f"({verdict}; rule: >= {MIN_RECALL:.0%}, <= {MAX_FALSE_YES:.0%})"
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
        mark = "YES" if o.turn.yes else "no "
        lines.append(f"  {o.turn.id:16} {mark} odds {mean:.2f} {o.turn.prompt[:70]!r}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("read", choices=sorted(READS))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--at", type=float, help="the threshold to judge held-out turns at")
    args = parser.parse_args()
    read = READS[args.read]
    turns = load(read.corpus)
    if args.at is None:
        # Tuning: the held-out turns are not read at all until a threshold is chosen.
        turns = [turn for turn in turns if not turn.holdout]
    outcomes, costs = asyncio.run(measure_read(read, turns, args.runs))
    print(report_read(outcomes, costs, args.at))


if __name__ == "__main__":
    main()
