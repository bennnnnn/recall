"""``context_cache_eval logs``: what a turn was charged against its catalog price, per model.

Every ``turn_cost`` line here is written by the real logger (``turn_settle._log_turn_cost``),
so the reader is tested on the lines production writes, never on a format it never logged."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.modules.chat.turn_settle import _log_turn_cost, _TurnCharge
from app.tests.behavior.context_cache_eval import read_logs, read_side_calls

_CHARGE = _TurnCharge(
    input_tokens=4000,
    output_tokens=100,
    multiplier=1.0,
    weighted_input=4000,
    weighted_output=100,
    weighted_total=4100,
    est_cost=0.0024,
    catalog_cost=0.0006,
    est_prompt_tokens=4100,
    reply_cost=0.0024,
    reply_catalog_cost=0.0006,
)


class _Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(f"2026-12-20 12:00:00,000 INFO [{record.name}] {record.getMessage()}")


def _line(model: str = "smart-chat", **changes: object) -> str:
    """The line ``_log_turn_cost`` writes for ``_CHARGE`` with ``changes``."""
    handler = _Lines()
    logger = logging.getLogger("app.modules.chat.turn_settle")
    logger.addHandler(handler)
    level = logger.level
    logger.setLevel(logging.INFO)
    try:
        ctx = SimpleNamespace(user_id="u", model=model)
        _log_turn_cost(ctx, replace(_CHARGE, **changes))  # type: ignore[arg-type]
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
    (line,) = handler.lines
    return line


def test_the_charge_is_read_against_the_catalog_price() -> None:
    lines = [
        _line(),
        _line(reply_cost=0.0012),
        # A model the catalog has no price for: no ratio, never a crash.
        _line("free-chat", reply_cost=0.0005, reply_catalog_cost=None),
        "an unrelated line",
    ]
    by_model = read_logs(lines)
    assert by_model["smart-chat"].charged == pytest.approx([4.0, 2.0])
    assert by_model["smart-chat"].cached == 0
    assert by_model["free-chat"].charged == []
    assert by_model["free-chat"].turns == 1


def test_a_line_from_before_the_charge_was_logged_has_no_ratio() -> None:
    """Main's line before #3146: ``est_cost_usd`` and no reply charge."""
    old = (
        "turn_cost user_id=u model=everyday-chat input_tokens=4000 output_tokens=100 "
        "cached_input_tokens=0 cache_write_tokens=0 est_prompt_tokens=4100 "
        "est_cost_usd=0.000600 quota_multiplier=1.0"
    )
    by_model = read_logs([old])
    assert by_model["everyday-chat"].charged == []
    assert by_model["everyday-chat"].input == 4000


def test_a_cached_turn_has_no_ratio_its_discount_is_no_price_drift() -> None:
    by_model = read_logs([_line("free-chat", reply_cost=0.0002, cached_input_tokens=3000)])
    assert by_model["free-chat"].charged == []
    assert by_model["free-chat"].cached == 3000


def test_a_turn_priced_from_the_catalog_has_no_ratio() -> None:
    """A call that reported no cost (a reply stopped before its usage chunk) was priced at
    the catalog: its ratio would read exactly 1.00, no drift, whatever the endpoints charge."""
    line = _line(reply_cost=0.0006, reply_estimated_calls=1, estimated_calls=1)
    assert read_logs([line])["smart-chat"].charged == []


def test_side_calls_read_each_models_cache_hit_rate() -> None:
    """#3146 review: a Claude read's cache showed nowhere in ``logs``; each side call's
    ``call_cache`` line is summed under its own model, misses included."""
    lines = [
        "x call_cache model=free-chat input_tokens=2000 cached_input_tokens=1500 cache_write_tokens=0",
        "x call_cache model=free-chat input_tokens=2000 cached_input_tokens=0 cache_write_tokens=1800",
        "x call_cache model=smart-chat cached_input_tokens=900 cache_write_tokens=0",  # an old line
        "x turn_cost model=smart-chat input_tokens=5000",
    ]
    side = read_side_calls(lines)
    assert set(side) == {"free-chat"}
    assert (side["free-chat"].calls, side["free-chat"].input) == (2, 4000)
    assert (side["free-chat"].cached, side["free-chat"].written) == (1500, 1800)


def test_the_ratio_is_the_replys_own_whatever_its_side_calls_did() -> None:
    """#3146 review: a free-chat turn's claim check (another model) wrote its cost and
    catalog price into the turn's, so the ratio blended two models' drift. The reply's own
    charge is read alone, whatever its side calls cost or cached."""
    line = _line(
        "free-chat",
        est_cost=0.009,
        catalog_cost=0.001,
        estimated_calls=1,
        side_cache_tokens=4000,
        reply_cost=0.0008,
        reply_catalog_cost=0.0004,
    )
    assert read_logs([line])["free-chat"].charged == pytest.approx([2.0])


def test_the_cache_share_is_the_replys_own_input() -> None:
    """#3146 review: a searched turn's reply read 18k of its 20k from the cache, and the
    claim check's 6k (another model's) read none; the turn's input holds both, so the share
    read 69%. The side calls' input is logged apart and taken out: 90%."""
    line = _line(input_tokens=26_000, cached_input_tokens=18_000, side_input_tokens=6000)
    entry = read_logs([line])["smart-chat"]
    assert entry.input == 20_000
    assert entry.cached / entry.input == pytest.approx(0.9)


def _json_line(msg: str, *, prefix: str = "") -> str:
    """A production log line: one JSON object (``core/logging._JsonFormatter``), its fields
    after the message, as ``fly logs`` prints it behind its own prefix."""
    record = {"ts": "2026-12-20T12:00:00+00:00", "level": "INFO", "logger": "app", "msg": msg}
    return prefix + json.dumps({**record, "request_id": "r1"}, separators=(",", ":"))


def test_a_production_json_line_keeps_its_last_field() -> None:
    """Review of #3146: in a JSON line the last field ran into the closing quote and the keys
    after it ("1800\\",\\"request_id\\"…"), so cache writes always read 0 on production logs."""
    side = _json_line(
        "call_cache model=free-chat input_tokens=2000 cached_input_tokens=0 cache_write_tokens=1800"
    )
    message = _line().split("] ", 1)[1]
    turn = _json_line(message, prefix="2026-12-20T12:00:00Z app[abc] iad [info]")
    assert read_side_calls([side])["free-chat"].written == 1800
    by_model = read_logs([turn])
    assert by_model["smart-chat"].charged == pytest.approx([4.0])
    assert by_model["smart-chat"].turns == 1
