"""Measure the read's question whether a message asks to see the open practice problem worked
out (``chat.practice_open``), on ``practice_shown_corpus.json``.

A script, not a test: it calls the Decider through the gateway, so it needs an OpenRouter key
in the environment and nothing else (no database).

    python -m app.tests.behavior.practice_shown_eval --runs 2

Each ask and look-alike is read after each of the corpus's chats (the card alone; graded
right; graded wrong and worked again; graded right with an offer of "a slightly trickier
one"). It prints each line's odds and the misses at the question's yes (``decider_read``).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any

CORPUS = Path(__file__).with_name("practice_shown_corpus.json")
_CONCURRENCY = 6


async def measure(corpus: dict[str, Any], runs: int) -> dict[tuple[str, str], list[float | None]]:
    """Each (chat, line)'s odds of a yes, ``runs`` times."""
    from app.core.config import Settings
    from app.gateways.decider_gateway import decide
    from app.models import model_catalog
    from app.models.routing_lanes import ROUTING
    from app.modules.chat.decision.lesson_questions import lesson_questions
    from app.modules.chat.decision.turn_decision import (
        decision_messages,
        earlier_turns,
    )
    from app.modules.chat.practice_open import SHOWS_WORKING

    settings = Settings()
    model = model_catalog.get(ROUTING.decider).model.removeprefix("openrouter/")
    gate = asyncio.Semaphore(_CONCURRENCY)
    found: dict[tuple[str, str], list[float | None]] = defaultdict(list)
    lines = [*corpus["asks"], *corpus["lookalikes"], *corpus["either"]]

    async def one(name: str, history: list[list[str]], line: str) -> None:
        recent = [SimpleNamespace(role=role, content=text) for role, text in history]
        questions = lesson_questions(recent) or {}
        assert SHOWS_WORKING in questions
        state = decision_messages(line, earlier_turns(recent))[-1]["content"]
        async with gate:
            try:
                reply = await decide(
                    settings, model=model, state=state, questions=questions, seconds=10
                )
                answer = reply.answers[SHOWS_WORKING]
                odds = answer.get("noul") if isinstance(answer, dict) else answer.noul
            except Exception:  # a failed call is no answer
                odds = None
        found[(name, line)].append(odds)

    for _ in range(runs):
        await asyncio.gather(
            *(one(n, h, line) for n, h in corpus["chats"].items() for line in lines)
        )
    return found


def report(corpus: dict[str, Any], found: dict[tuple[str, str], list[float | None]]) -> str:
    from app.modules.chat.decision.decider_read import _SHOWN_AT

    out, misses = [], []
    for (name, line), odds in sorted(found.items()):
        if line in corpus["either"]:
            want = None
        else:
            want = line in corpus["asks"]
        shown = [round(o, 2) if o is not None else None for o in odds]
        out.append(f"{name:6} {line[:40]:42} want={want!s:5} {shown}")
        if want is not None and any(o is None or (o >= _SHOWN_AT) != want for o in odds):
            misses.append(out[-1])
    return "\n".join([*out, "misses:", *misses])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    print(report(corpus, asyncio.run(measure(corpus, args.runs))))


if __name__ == "__main__":
    main()
