"""How much a chat's prompt costs, and how much of it a provider can serve from its cache.

Two commands:

``sim`` replays chats through the history window and the compaction rule, turn by turn,
and prints what each policy sends: input tokens per turn, how many messages go verbatim,
and the share of every prompt that repeats the previous turn's prompt from its start (the
part a prefix cache can serve). No model, database or network: the fixed prompt parts are
measured sizes, the history is the real code's (``context_window``), and a fold's summary
is a new text of the measured size.

    uv run python -m app.tests.behavior.context_cache_eval sim

``logs`` reads ``turn_cost`` lines (the API log) and prints, per model, the tokens sent,
the share the provider read from its cache and wrote to it, the app's estimate against
the provider's count, and what the reply's calls were charged against the catalog's price
for them (each at its own model's rate) on turns with no cache reads or writes
(FLY_APP: ``scripts/fly-app-name.sh``).

    fly logs -a "$FLY_APP" | uv run python -m app.tests.behavior.context_cache_eval logs
    uv run python -m app.tests.behavior.context_cache_eval logs tmp/api.log
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.modules.chat.context_window import (
    UNSUMMARIZED_GAP_MAX_MESSAGES,
    FoldRule,
    estimate_tokens,
    fits_whole,
    messages_within_token_budget,
    select_recent_window,
    trim_message_for_summary,
)

_HERE = Path(__file__).parent

# Measured on 2026-11-30 (characters / 4) for an ordinary question, the battery's "what is
# the capital of France" on the real turn path, before the turn's read swaps in ordinary chat's
# rules: the rules every turn shares, this kind of turn's rules, and the context after the
# history (the clock, to-dos, the notes beside the message). The prompt trim of 2026-11-30 cut
# them from 1,996 / 4,679 / 1,637 the same morning.
STABLE_TOKENS = 1_416
TURN_RULES_TOKENS = 3_512
CONTEXT_TOKENS = 1_249
# Each kind of turn's rules (characters / 4, the same day): a chat that moves between kinds
# sends another rules message on each switch.
RULES_BY_KIND = {
    "everyday": 1_610,
    "steps": 1_866,
    "code": 3_416,
    "maths": 3_227,
    "physics": 2_894,
    "draft": 3_719,
}
# Where ``prompt_builder`` puts the turn's rules: before the history. After it, a turn of
# another kind would still reuse the cached history, but the rules would be sent uncached on
# every turn: on the real chat's own sequence of rules (37 switches in 80 turns) that read
# 47% from the cache against 51%, and 48% against 82% on a chat of one kind (2026-11-30).
RULES_AFTER_HISTORY = False
# Each fold adds its facts and topic lines; ``SUMMARY_MAX_CHARS`` (6000) holds it to ~1.5k.
SUMMARY_FOLD_TOKENS = 120
SUMMARY_MAX_TOKENS = 1_500
INPUT_PRICE_PER_M = 0.15


@dataclass(frozen=True)
class Policy:
    """One way to choose a turn's history.

    ``anchored`` False is the window as it was: the newest ``count`` rows the budget keeps,
    then the unsummarized gap before them, folding as soon as three rows wait. True starts
    the history at the summary's edge while it fits, and folds back to ``target`` rows only
    when it passes ``trigger``, so the history's start holds still between folds.
    """

    name: str
    budget: int
    count: int
    anchored: bool = False
    trigger_tokens: int = 0
    trigger_count: int = 0
    target_tokens: int = 0
    target_count: int = 0


def shipped_policy(settings: Settings | None = None) -> Policy:
    """The history policy the settings ship (``core/settings/chat.py``)."""
    s = settings or Settings()
    return Policy(
        f"shipped: anchored {s.context_token_budget // 1000}k "
        f"(fold {s.history_fold_trigger_tokens // 1000}k→{s.history_fold_target_tokens // 1000}k)",
        budget=s.context_token_budget,
        count=s.history_max_messages,
        anchored=True,
        trigger_tokens=s.history_fold_trigger_tokens,
        trigger_count=s.history_fold_trigger_messages,
        target_tokens=s.history_fold_target_tokens,
        target_count=s.history_fold_target_messages,
    )


POLICIES = (
    Policy("before: 20 msgs / 16k, slides", budget=16_000, count=20),
    Policy("60 msgs / 16k, slides", budget=16_000, count=60),
    Policy(
        "anchored 16k (fold 12k→6k)",
        budget=16_000,
        count=60,
        anchored=True,
        trigger_tokens=12_000,
        trigger_count=48,
        target_tokens=6_000,
        target_count=20,
    ),
    shipped_policy(),
    Policy(
        "anchored 48k (fold 36k→16k)",
        budget=48_000,
        count=100,
        anchored=True,
        trigger_tokens=36_000,
        trigger_count=80,
        target_tokens=16_000,
        target_count=30,
    ),
)


@dataclass
class _Row:
    id: int
    role: str
    content: str

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.content)


@dataclass
class _Chat:
    rows: list[_Row] = field(default_factory=list)
    summarized: int = 0
    summary_version: int = 0
    summary_tokens: int = 0

    def fold_to(self, summarized: int) -> None:
        if summarized <= self.summarized:
            return
        self.summarized = summarized
        self.summary_version += 1
        self.summary_tokens = min(SUMMARY_MAX_TOKENS, self.summary_tokens + SUMMARY_FOLD_TOKENS)


def _tokens(rows: Iterable[_Row]) -> int:
    return sum(row.tokens for row in rows)


def _sliding_history(chat: _Chat, budget: int, count: int) -> list[tuple[str, int]]:
    """The window as ``prompt_window.load_prompt_window`` builds it: the kept tail verbatim,
    the newest unsummarized rows before it trimmed, all within the budget."""
    loaded = chat.rows[-count:]
    keep = select_recent_window(loaded, budget, count)
    recent = loaded[-keep:] if keep else []
    start = len(chat.rows) - len(recent)
    left = max(0, budget - _tokens(recent))
    waiting = chat.rows[min(chat.summarized, start) : start][-UNSUMMARIZED_GAP_MAX_MESSAGES:]
    gap = messages_within_token_budget(waiting, left, max_messages=UNSUMMARIZED_GAP_MAX_MESSAGES)
    return [
        *((f"gap{row.id}", estimate_tokens(trim_message_for_summary(row.content))) for row in gap),
        *((f"row{row.id}", row.tokens) for row in recent),
    ]


def _history(chat: _Chat, policy: Policy) -> list[tuple[str, int]]:
    """``load_anchored_history`` when the policy anchors, else the sliding window."""
    if policy.anchored:
        unsummarized = chat.rows[chat.summarized :]
        if fits_whole(unsummarized, policy.budget, policy.count):
            return [(f"row{row.id}", row.tokens) for row in unsummarized]
    return _sliding_history(chat, policy.budget, policy.count)


def _compact(chat: _Chat, policy: Policy) -> None:
    """The post-turn fold, finished before the next turn (the job's best case): the real
    ``FoldRule`` for an anchored policy; the rule it replaced otherwise (fold whatever the
    window left out once three such messages wait)."""
    total = len(chat.rows)
    if policy.anchored:
        rule = FoldRule(
            trigger_tokens=policy.trigger_tokens,
            trigger_count=policy.trigger_count,
            target_tokens=policy.target_tokens,
            target_count=policy.target_count,
        )
        chat.fold_to(chat.summarized + rule.to_fold(chat.rows[chat.summarized :]))
        return
    keep = select_recent_window(chat.rows[-policy.count :], policy.budget, policy.count)
    if total - keep - chat.summarized >= 3:
        chat.fold_to(total - keep)


def _prompt(
    chat: _Chat, policy: Policy, turn: int, kind: str | None = None, *, rules_after: bool
) -> list[tuple[str, int]]:
    """The prompt as segments: a provider's cache serves the run that repeats the last
    prompt's from the start. A fold changes the summary; the context carries the clock, new
    on every turn, and goes just before the turn's own line, as ``prompt_builder`` puts it,
    so the next turn reuses none of that line. ``kind``: the turn's kind of rules (one kind
    for the whole chat when None); ``rules_after``: the rules after the history, the summary
    alone before it."""
    rules = RULES_BY_KIND[kind] if kind else TURN_RULES_TOKENS
    history = _history(chat, policy)
    if rules_after:
        return [
            ("stable", STABLE_TOKENS),
            (f"summary{chat.summary_version}", chat.summary_tokens),
            *history[:-1],
            (f"rules-{kind}-{turn}", rules),
            (f"context{turn}", CONTEXT_TOKENS),
            *history[-1:],
        ]
    return [
        ("stable", STABLE_TOKENS),
        (f"rules-{kind}+summary{chat.summary_version}", rules + chat.summary_tokens),
        *history[:-1],
        (f"context{turn}", CONTEXT_TOKENS),
        *history[-1:],
    ]


def _common_prefix(a: list[tuple[str, int]], b: list[tuple[str, int]]) -> int:
    shared = 0
    for left, right in zip(a, b, strict=False):
        if left != right:
            break
        shared += left[1]
    return shared


@dataclass
class Result:
    policy: str
    turns: int
    total_input: int
    max_input: int
    cacheable: int
    verbatim_median: float
    verbatim_tokens_median: float

    def cost(self, cached_price_share: float) -> float:
        paid = (self.total_input - self.cacheable) + self.cacheable * cached_price_share
        return paid / 1_000_000 * INPUT_PRICE_PER_M


def simulate(
    turns: list[tuple[str, str]],
    policy: Policy,
    kinds: list[str] | None = None,
    *,
    rules_after: bool = RULES_AFTER_HISTORY,
) -> Result:
    chat = _Chat()
    previous: list[tuple[str, int]] = []
    totals: list[int] = []
    cacheable = 0
    verbatim: list[int] = []
    verbatim_tokens: list[int] = []
    for index, (user, reply) in enumerate(turns):
        chat.rows.append(_Row(len(chat.rows), "user", user))
        kind = kinds[index % len(kinds)] if kinds else None
        prompt = _prompt(chat, policy, index, kind, rules_after=rules_after)
        history = [seg for seg in prompt if seg[0].startswith(("row", "gap"))]
        verbatim.append(sum(1 for seg in history if seg[0].startswith("row")))
        verbatim_tokens.append(sum(seg[1] for seg in history))
        totals.append(sum(seg[1] for seg in prompt))
        cacheable += _common_prefix(previous, prompt)
        previous = prompt
        chat.rows.append(_Row(len(chat.rows), "assistant", reply))
        _compact(chat, policy)
    return Result(
        policy=policy.name,
        turns=len(turns),
        total_input=sum(totals),
        max_input=max(totals),
        cacheable=cacheable,
        verbatim_median=statistics.median(verbatim),
        verbatim_tokens_median=statistics.median(verbatim_tokens),
    )


def replay_turns(repeat: int = 1) -> list[tuple[str, str]]:
    """The owner's 80-message chat (``replays/friend_getting_married.json``)."""
    data = json.loads((_HERE / "replays" / "friend_getting_married.json").read_text())
    turns = [(turn["user"], turn["before"]) for turn in data["turns"]]
    return turns * repeat


def coding_turns(count: int = 150, seed: int = 7) -> list[tuple[str, str]]:
    """A long build-a-page chat: short asks, replies of a few hundred tokens, and one in
    eight a whole page of code (~3-6k tokens)."""
    rng = random.Random(seed)  # noqa: S311 - a repeatable synthetic chat, not a secret

    def text(tokens: int) -> str:
        return " ".join("abcd" for _ in range(max(1, int(tokens / 1.35))))

    turns = []
    for _ in range(count):
        ask = text(int(rng.lognormvariate(3.6, 0.6)))
        heavy = rng.random() < 0.125
        size = rng.randint(3_000, 6_000) if heavy else int(rng.lognormvariate(5.8, 0.5))
        turns.append((ask, text(size)))
    return turns


def _print_table(title: str, results: list[Result]) -> None:
    print(f"\n## {title} ({results[0].turns} turns)\n")
    print(
        "| policy | input/turn (avg) | max | verbatim msgs (median) | history tokens "
        "(median) | cacheable | chat cost, no cache | cached at 25% | cached at 10% |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for r in results:
        print(
            f"| {r.policy} | {r.total_input // r.turns:,} | {r.max_input:,} | "
            f"{r.verbatim_median:.0f} | {r.verbatim_tokens_median:,.0f} | "
            f"{r.cacheable / r.total_input:.0%} | ${r.cost(1.0):.3f} | ${r.cost(0.25):.3f} | "
            f"${r.cost(0.10):.3f} |"
        )


def mixed_kinds(count: int, seed: int = 11, stay: float = 0.6) -> list[str]:
    """A chat that moves between kinds of turn: each turn keeps the last one's kind with
    probability ``stay``, else takes any kind."""
    rng = random.Random(seed)  # noqa: S311 - a repeatable synthetic chat, not a secret
    kinds = list(RULES_BY_KIND)
    out = [kinds[0]]
    while len(out) < count:
        out.append(out[-1] if rng.random() < stay else rng.choice(kinds))
    return out


def run_layouts() -> list[Result]:
    """The shipped history policy with the turn's rules before the history and after it, on
    a chat of one kind and on the same chat moving between kinds."""
    policy = shipped_policy()
    turns = replay_turns()
    out = []
    for label, kinds in (("one kind", None), ("mixed kinds", mixed_kinds(len(turns)))):
        for after in (False, True):
            name = f"{label}, rules {'after' if after else 'before'} the history"
            out.append(simulate(turns, replace(policy, name=name), kinds, rules_after=after))
    return out


def run_sim(policies: Iterable[Policy] = POLICIES) -> dict[str, list[Result]]:
    scenarios: dict[str, Callable[[], list[tuple[str, str]]]] = {
        "Real chat (friend getting married)": replay_turns,
        "Real chat, three times as long": lambda: replay_turns(3),
        "Coding chat with long replies": coding_turns,
    }
    out: dict[str, list[Result]] = {}
    for title, make in scenarios.items():
        turns = make()
        out[title] = [simulate(turns, policy) for policy in policies]
    return out


# ``turn_cost user_id=… model=… input_tokens=… …`` (``modules/chat/turn_settle``).
_FIELD = re.compile(r"(\w+)=(\S+)")


def _fields_after(line: str, event: str) -> dict[str, str] | None:
    """The ``name=value`` fields an ``event`` line logged, or None when it is not one. A
    production line is one JSON object (``core/logging._JsonFormatter``), maybe after the
    log drain's prefix: its fields are read from its ``msg``, so a value never runs into the
    closing quote and the keys after it."""
    start = line.find("{")
    if start != -1:
        try:
            record = json.loads(line[start:])
        except ValueError:
            record = None
        if isinstance(record, dict) and isinstance(record.get("msg"), str):
            line = record["msg"]
    marker = f"{event} "
    if marker not in line:
        return None
    return dict(_FIELD.findall(line.split(marker, 1)[1]))


@dataclass
class _ModelLog:
    turns: int = 0
    input: int = 0
    cached: int = 0
    written: int = 0
    ratios: list[float] = field(default_factory=list)
    # What the provider charged over the catalog's price for the same tokens, on turns that
    # read nothing from the cache and wrote nothing to it.
    charged: list[float] = field(default_factory=list)


@dataclass
class _SideLog:
    """One model's whole-response calls beside the reply (``call_cache`` lines)."""

    calls: int = 0
    input: int = 0
    cached: int = 0
    written: int = 0


def read_side_calls(lines: Iterable[str]) -> dict[str, _SideLog]:
    """Each model's side calls (reads, tool selection, lesson cards) from ``call_cache``."""
    by_model: dict[str, _SideLog] = defaultdict(_SideLog)
    for line in lines:
        fields = _fields_after(line, "call_cache")
        if fields is None or "input_tokens" not in fields:  # before input was logged
            continue
        entry = by_model[fields.get("model", "?")]
        entry.calls += 1
        for name, value in fields.items():
            if not value.isdigit():
                continue
            if name == "input_tokens":
                entry.input += int(value)
            elif name == "cached_input_tokens":
                entry.cached += int(value)
            elif name == "cache_write_tokens":
                entry.written += int(value)
    return dict(by_model)


def read_logs(lines: Iterable[str]) -> dict[str, _ModelLog]:
    by_model: dict[str, _ModelLog] = defaultdict(_ModelLog)
    for line in lines:
        found = _fields_after(line, "turn_cost")
        if found is None:
            continue
        fields = found

        def number(name: str, fields: dict[str, Any] = fields) -> int:
            value = fields.get(name, "0")
            return int(value) if value.isdigit() else 0

        entry = by_model[fields.get("model", "?")]
        entry.turns += 1
        # The reply's own input: the side calls' (``side_input_tokens``) is another model's,
        # and neither its cache reads nor the prompt estimate are counted against it.
        reply_input = max(0, number("input_tokens") - number("side_input_tokens"))
        entry.input += reply_input
        entry.cached += number("cached_input_tokens")
        entry.written += number("cache_write_tokens")
        estimated = number("est_prompt_tokens")
        if estimated and reply_input:
            entry.ratios.append(estimated / reply_input)
        # The reply's own charge and catalog price, one model's (``reply_cost_usd``); a line
        # from before they were logged holds the whole turn's, side calls' included, and
        # counts only when no side call touched a cache.
        own = "reply_cost_usd" in fields
        prefix = "reply_" if own else ""
        charged = _dollars(fields.get(f"{prefix}cost_usd"))
        catalog = _dollars(fields.get(f"{prefix}catalog_cost_usd"))
        # Only a turn whose reply used no cache: the charge prices cache reads and writes,
        # the catalog cost raw tokens, so a cached turn's ratio would read as a price drift.
        # And only one whose every call reported its cost: a catalog-priced call reads 1.00.
        cache_used = number("cached_input_tokens") or number("cache_write_tokens")
        if not own:
            cache_used = cache_used or number("side_cache_tokens")
        catalog_priced = fields.get("reply_estimated_calls" if own else "cost_estimated_calls")
        if charged is not None and catalog and not cache_used and catalog_priced == "0":
            entry.charged.append(charged / catalog)
    return dict(by_model)


def _dollars(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:  # "unknown": the catalog has no price
        return None


def _share(part: int, whole: int) -> str:
    return f"{part / whole:.0%}" if whole else "n/a"


def _print_logs(by_model: dict[str, _ModelLog]) -> None:
    if not by_model:
        print("No turn_cost lines found.")
        return
    print(
        "| model | turns | input/turn | read from cache | written to cache | "
        "estimate / provider (median) | charged / catalog (median) |"
    )
    print("|---|---|---|---|---|---|---|")
    for model, e in sorted(by_model.items(), key=lambda item: -item[1].input):
        ratio = f"{statistics.median(e.ratios):.2f}" if e.ratios else "n/a"
        charged = f"{statistics.median(e.charged):.2f}" if e.charged else "n/a"
        print(
            f"| {model} | {e.turns} | {e.input // max(1, e.turns):,} | "
            f"{_share(e.cached, e.input)} | {_share(e.written, e.input)} | {ratio} | {charged} |"
        )


def _print_side_calls(by_model: dict[str, _SideLog]) -> None:
    if not by_model:
        return
    print("\nSide calls (call_cache lines):\n")
    print("| model | calls | input/call | read from cache | written to cache |")
    print("|---|---|---|---|---|")
    for model, e in sorted(by_model.items(), key=lambda item: -item[1].input):
        print(
            f"| {model} | {e.calls} | {e.input // max(1, e.calls):,} | "
            f"{_share(e.cached, e.input)} | {_share(e.written, e.input)} |"
        )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sim", help="replay chats through each history policy")
    logs = sub.add_parser("logs", help="read turn_cost and call_cache lines from a log (or stdin)")
    logs.add_argument("path", nargs="?", help="log file; stdin when omitted")
    args = parser.parse_args(argv)
    if args.command == "sim":
        for title, results in run_sim().items():
            _print_table(title, results)
        _print_table("Real chat, the turn's rules before or after the history", run_layouts())
        return
    stream = open(args.path, encoding="utf-8") if args.path else sys.stdin
    with stream:
        lines = stream.readlines()
    _print_logs(read_logs(lines))
    _print_side_calls(read_side_calls(lines))


if __name__ == "__main__":
    main()
