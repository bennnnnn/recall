"""Measure whether the turn's read finds the messages that ask for a piece of writing.

A script, not a test: ``read`` calls the Decider through its gateway, so it needs an
OpenRouter key in the environment, and nothing else (no database).

    python -m app.tests.behavior.writing_need_eval read --runs 3
    python -m app.tests.behavior.writing_need_eval read --runs 3 --at 0.5

Every turn of ``writing_need_corpus.json`` is labelled ``writes`` (a text to use as it is: a
thesis, a paragraph for homework, an email, a translation of the user's own words) or not (a
question about writing, an explanation, advice, code, a fact, chat), in the app's eight
languages. ``read`` asks the Decider's ``writes`` question in the call the turn sends it
(``layout_questions.LAYOUT_QUESTIONS``) at each threshold on the tuning turns, then on the
held-out ones at ``--at``.

The ship rule, held out: a card on other turns at most 5%, the card on writing at least 90%.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

CORPUS = Path(__file__).with_name("writing_need_corpus.json")
_CONCURRENCY = 6
MIN_RECALL = 0.90
MAX_FALSE_CARDS = 0.05


@dataclass(frozen=True)
class WritingTurn:
    """One labelled message, the chat before it, and whether it asks for a piece of writing."""

    id: str
    writes: bool
    prompt: str
    history: tuple[tuple[str, str], ...] = ()
    holdout: bool = False


def load(path: Path = CORPUS) -> list[WritingTurn]:
    return [
        WritingTurn(
            id=item["id"],
            writes=bool(item["writes"]),
            prompt=item["prompt"],
            history=tuple((role, text) for role, text in item.get("history", ())),
            holdout=bool(item.get("holdout")),
        )
        for item in json.loads(path.read_text(encoding="utf-8"))
    ]


@dataclass
class Outcome:
    turn: WritingTurn
    odds: list[float] = field(default_factory=list)
    unread: int = 0
    seconds: list[float] = field(default_factory=list)


def rates(outcomes: list[Outcome], at: float) -> tuple[float, float]:
    """(the card on the writing, the card on the rest) over every answered run."""
    card = [odds >= at for o in outcomes if o.turn.writes for odds in o.odds]
    plain = [odds >= at for o in outcomes if not o.turn.writes for odds in o.odds]
    return sum(card) / max(1, len(card)), sum(plain) / max(1, len(plain))


async def measure_read(
    turns: list[WritingTurn], runs: int, *, alone: bool = False
) -> tuple[list[Outcome], list[float]]:
    """The Decider's ``writes`` odds on each turn, ``runs`` times, and each call's cost.
    ``alone``: the question by itself, as a lesson's turn asks it."""
    from app.core.config import Settings
    from app.gateways.decider_gateway import decide
    from app.models import model_catalog
    from app.models.routing_lanes import ROUTING
    from app.modules.chat.decision.layout_questions import LAYOUT_QUESTIONS, WRITING_QUESTION
    from app.modules.chat.decision.turn_decision import decision_messages

    settings = Settings()
    model = model_catalog.get(ROUTING.decider).model.removeprefix("openrouter/")
    outcomes = {turn.id: Outcome(turn) for turn in turns}
    costs: list[float] = []
    gate = asyncio.Semaphore(_CONCURRENCY)

    async def one(turn: WritingTurn) -> None:
        async with gate:
            state = decision_messages(turn.prompt, list(turn.history))[-1]["content"]
            started = time.monotonic()
            try:
                reply = await decide(
                    settings,
                    model=model,
                    state=state,
                    questions=dict(WRITING_QUESTION if alone else LAYOUT_QUESTIONS),
                    seconds=5.0,
                )
            except Exception as exc:  # A failed call is counted, never retried.
                print(f"  unread [{turn.id}] {type(exc).__name__}")
                outcomes[turn.id].unread += 1
                return
            outcome = outcomes[turn.id]
            outcome.seconds.append(time.monotonic() - started)
            outcome.odds.append(float(reply.answers["writes"].noul or 0.0))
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
            f"  tuning at {threshold:.1f}: card on writing {recall:.1%}  on the rest {false:.1%}"
        )
    if at is not None and held:
        recall, false = rates(held, at)
        verdict = "ship" if recall >= MIN_RECALL and false <= MAX_FALSE_CARDS else "hold"
        unread = sum(o.unread or not o.odds for o in held)
        if unread or len({o.turn.writes for o in held}) < 2:
            verdict = f"no verdict: {unread} reads missing"  # rates of what answered alone
        lines.append(
            f"  HELD OUT at {at:.2f}: card on writing {recall:.1%}  on the rest {false:.1%}  "
            f"({verdict}; rule: >= {MIN_RECALL:.0%}, <= {MAX_FALSE_CARDS:.0%})"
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
        mark = "WRITE" if o.turn.writes else "none "
        lines.append(f"  {o.turn.id:9} {mark} odds {mean:.2f} {o.turn.prompt[:70]!r}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("read",))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--at", type=float, help="the threshold to judge held-out turns at")
    parser.add_argument("--alone", action="store_true", help="as a lesson's turn asks it")
    args = parser.parse_args()
    turns = load()
    if args.at is None:
        # Tuning: the held-out turns are not read at all until a threshold is chosen.
        turns = [turn for turn in turns if not turn.holdout]
    outcomes, costs = asyncio.run(measure_read(turns, args.runs, alone=args.alone))
    print(report_read(outcomes, costs, args.at))


if __name__ == "__main__":
    main()
