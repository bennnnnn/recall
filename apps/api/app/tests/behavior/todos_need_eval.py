"""Measure whether the turn's read calls a message a question about the user's own to-dos.

A script, not a test: ``read`` calls the Decider through its gateway, so it needs an
OpenRouter key in the environment, and nothing else (no database).

    python -m app.tests.behavior.todos_need_eval read --runs 3
    python -m app.tests.behavior.todos_need_eval read --runs 3 --at 0.9

Every turn of ``todos_need_corpus.json`` is labelled ``todos`` (the message only asks what the
user's saved to-dos or reminders hold, the server then answering from the rows) or not (a
request to add or change one, a plan or list to write, a to-do app, someone else's schedule,
a message that also asks something else, a question about one event of the user's own: "when's
my chem quiz again"). ``read`` asks the layout call's questions as the
turn does (``layout_questions.LAYOUT_QUESTIONS``) and reads ``todos`` at each threshold on the
tuning turns, then on the held-out ones (written before any tuning) at ``--at``.

The ship rule, held out: the rows read back on at most 5% of the rest (a reply replaced by
the list is a lost answer), on at least 90% of the questions about the list.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

CORPUS = Path(__file__).with_name("todos_need_corpus.json")
_CONCURRENCY = 6
MIN_RECALL = 0.90
MAX_FALSE_READS = 0.05


@dataclass(frozen=True)
class TodosTurn:
    """One labelled message, the chat before it, and whether it asks what the list holds."""

    id: str
    todos: bool
    prompt: str
    history: tuple[tuple[str, str], ...] = ()
    holdout: bool = False


def load(path: Path = CORPUS) -> list[TodosTurn]:
    return [
        TodosTurn(
            id=item["id"],
            todos=bool(item["todos"]),
            prompt=item["prompt"],
            history=tuple((role, text) for role, text in item.get("history", ())),
            holdout=bool(item.get("holdout")),
        )
        for item in json.loads(path.read_text(encoding="utf-8"))
    ]


@dataclass
class Outcome:
    turn: TodosTurn
    odds: list[float] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)


def rates(outcomes: list[Outcome], at: float) -> tuple[float, float]:
    """(read back on the list questions, read back on the rest) over every answered run."""
    asked = [odds >= at for o in outcomes if o.turn.todos for odds in o.odds]
    other = [odds >= at for o in outcomes if not o.turn.todos for odds in o.odds]
    return sum(asked) / max(1, len(asked)), sum(other) / max(1, len(other))


async def measure_read(turns: list[TodosTurn], runs: int) -> tuple[list[Outcome], list[float]]:
    """The Decider's ``todos`` odds on each turn, ``runs`` times, and each call's cost."""
    from app.core.config import Settings
    from app.gateways.decider_gateway import decide
    from app.models import model_catalog
    from app.models.routing_lanes import ROUTING
    from app.modules.chat.decision.layout_questions import LAYOUT_QUESTIONS
    from app.modules.chat.decision.turn_decision import decision_messages

    settings = Settings()
    model = model_catalog.get(ROUTING.decider).model.removeprefix("openrouter/")
    outcomes = {turn.id: Outcome(turn) for turn in turns}
    costs: list[float] = []
    gate = asyncio.Semaphore(_CONCURRENCY)

    async def one(turn: TodosTurn) -> None:
        async with gate:
            state = decision_messages(turn.prompt, list(turn.history))[-1]["content"]
            started = time.monotonic()
            try:
                reply = await decide(
                    settings,
                    model=model,
                    state=state,
                    questions=dict(LAYOUT_QUESTIONS),
                    seconds=5.0,
                )
            except Exception as exc:  # A failed call is counted, never retried.
                print(f"  unread [{turn.id}] {type(exc).__name__}")
                return
            outcome = outcomes[turn.id]
            outcome.seconds.append(time.monotonic() - started)
            outcome.odds.append(float(reply.answers["todos"].noul or 0.0))
            costs.append(reply.usage.cost)

    for _ in range(runs):
        await asyncio.gather(*(one(turn) for turn in turns))
    return list(outcomes.values()), costs


def report_read(outcomes: list[Outcome], costs: list[float], at: float | None) -> str:
    tuning = [o for o in outcomes if not o.turn.holdout]
    held = [o for o in outcomes if o.turn.holdout]
    lines = [f"{len(tuning)} tuning turns, {len(held)} held out"]
    for threshold in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        recall, false = rates(tuning, threshold)
        lines.append(
            f"  tuning at {threshold:.1f}: read back on list questions {recall:.1%}  "
            f"on the rest {false:.1%}"
        )
    if at is not None and held:
        recall, false = rates(held, at)
        verdict = "ship" if recall >= MIN_RECALL and false <= MAX_FALSE_READS else "hold"
        lines.append(
            f"  HELD OUT at {at:.2f}: read back on list questions {recall:.1%}  on the rest "
            f"{false:.1%}  ({verdict}; rule: >= {MIN_RECALL:.0%}, <= {MAX_FALSE_READS:.0%})"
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
        mark = "TODOS" if o.turn.todos else "none "
        lines.append(f"  {o.turn.id:13} {mark} odds {mean:.2f} {o.turn.prompt[:70]!r}")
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
