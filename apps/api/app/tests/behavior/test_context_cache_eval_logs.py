"""``context_cache_eval logs``: what a turn was charged against its catalog price, per model."""

from __future__ import annotations

import pytest

from app.tests.behavior.context_cache_eval import read_logs, read_side_calls

_LINE = (
    "2026-12-19 12:00:00,000 INFO [app.modules.chat.turn_settle] turn_cost user_id=u "
    "model={model} input_tokens=4000 output_tokens=100 cached_input_tokens={cached} "
    "cache_write_tokens=0 est_prompt_tokens=4100 cost_usd={cost} catalog_cost_usd={catalog} "
    "cost_estimated_calls={estimated} quota_multiplier=1.0"
)


def test_the_charge_is_read_against_the_catalog_price() -> None:
    lines = [
        _LINE.format(
            model="smart-chat", cost="0.002400", catalog="0.000600", cached=0, estimated=0
        ),
        _LINE.format(
            model="smart-chat", cost="0.001200", catalog="0.000600", cached=0, estimated=0
        ),
        # A model the catalog has no price for: no ratio, never a crash.
        _LINE.format(model="free-chat", cost="0.000500", catalog="unknown", cached=0, estimated=0),
        "an unrelated line",
    ]
    by_model = read_logs(lines)
    assert by_model["smart-chat"].charged == pytest.approx([4.0, 2.0])
    assert by_model["smart-chat"].cached == 0
    assert by_model["free-chat"].charged == []
    assert by_model["free-chat"].turns == 1


def test_a_line_from_before_the_charge_was_logged_has_no_ratio() -> None:
    old = _LINE.replace(
        "cost_usd={cost} catalog_cost_usd={catalog} cost_estimated_calls={estimated}",
        "est_cost_usd=0.000600",
    )
    # No cache, so only the line's old format keeps it out of the ratio.
    by_model = read_logs([old.format(model="hy4-flash", cached=0)])
    assert by_model["hy4-flash"].charged == []
    assert by_model["hy4-flash"].input == 4000


def test_a_cached_turn_has_no_ratio_its_discount_is_no_price_drift() -> None:
    line = _LINE.format(
        model="free-chat", cost="0.000200", catalog="0.000600", cached=3000, estimated=0
    )
    by_model = read_logs([line])
    assert by_model["free-chat"].charged == []
    assert by_model["free-chat"].cached == 3000


def test_a_turn_priced_from_the_catalog_has_no_ratio() -> None:
    """A call that reported no cost (a reply stopped before its usage chunk) was priced at
    the catalog: its ratio would read exactly 1.00, no drift, whatever the endpoints charge."""
    line = _LINE.format(
        model="smart-chat", cost="0.000600", catalog="0.000600", cached=0, estimated=1
    )
    assert read_logs([line])["smart-chat"].charged == []


def test_a_turn_whose_side_call_read_a_cache_has_no_ratio() -> None:
    """#3146 review: a side call's cache discount (a Claude tool selection) is in the
    charge and not in the catalog price: that turn's ratio would read as a price drift."""
    line = _LINE.format(
        model="smart-chat", cost="0.000300", catalog="0.000600", cached=0, estimated=0
    ).replace("cache_write_tokens=0", "cache_write_tokens=0 side_cache_tokens=2000")
    by_model = read_logs([line])
    assert by_model["smart-chat"].charged == []
    assert by_model["smart-chat"].cached == 0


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


def test_the_ratio_is_the_replys_own_when_the_line_names_it() -> None:
    """#3146 review: a free-chat turn's claim check (another model) wrote its cost and
    catalog price into the turn's, so the ratio blended two models' drift. A line that
    names the reply's own charge is read by it alone, whatever its side calls did."""
    line = (
        _LINE.format(model="free-chat", cost="0.009000", catalog="0.001000", cached=0, estimated=1)
        + " side_cache_tokens=4000 reply_cost_usd=0.000800 reply_catalog_cost_usd=0.000400"
        " reply_estimated_calls=0"
    )
    assert read_logs([line])["free-chat"].charged == pytest.approx([2.0])


def test_a_reply_priced_from_the_catalog_has_no_ratio_even_with_its_own_fields() -> None:
    line = (
        _LINE.format(model="free-chat", cost="0.000400", catalog="0.000400", cached=0, estimated=1)
        + " reply_cost_usd=0.000400 reply_catalog_cost_usd=0.000400 reply_estimated_calls=1"
    )
    assert read_logs([line])["free-chat"].charged == []


def test_the_cache_share_is_the_replys_own_input() -> None:
    """#3146 review: a searched turn's reply read 18k of its 20k from the cache, and the
    claim check's 6k (another model's) read none; the turn's input holds both, so the share
    read 69%. The side calls' input is logged apart and taken out: 90%."""
    line = (
        _LINE.format(model="smart-chat", cost="0.0", catalog="0.0", cached=18_000, estimated=0)
        .replace("input_tokens=4000", "input_tokens=26000")
        .replace("cache_write_tokens=0", "cache_write_tokens=0 side_input_tokens=6000")
    )
    entry = read_logs([line])["smart-chat"]
    assert entry.input == 20_000
    assert entry.cached / entry.input == pytest.approx(0.9)


def _json_line(msg: str, *, prefix: str = "") -> str:
    """A production log line: one JSON object (``core/logging._JsonFormatter``), its fields
    after the message, as ``fly logs`` prints it behind its own prefix."""
    import json

    record = {"ts": "2026-12-20T12:00:00+00:00", "level": "INFO", "logger": "app", "msg": msg}
    return prefix + json.dumps({**record, "request_id": "r1"}, separators=(",", ":"))


def test_a_production_json_line_keeps_its_last_field() -> None:
    """Review of #3146: in a JSON line the last field ran into the closing quote and the keys
    after it ("1800\\",\\"request_id\\"…"), so cache writes always read 0 on production logs."""
    side = _json_line(
        "call_cache model=free-chat input_tokens=2000 cached_input_tokens=0 cache_write_tokens=1800"
    )
    turn = _json_line(
        "turn_cost user_id=u model=smart-chat input_tokens=4000 output_tokens=100 "
        "cached_input_tokens=0 cache_write_tokens=0 cost_usd=0.002400 "
        "catalog_cost_usd=0.000600 cost_estimated_calls=0",
        prefix="2026-12-20T12:00:00Z app[abc] iad [info]",
    )
    assert read_side_calls([side])["free-chat"].written == 1800
    by_model = read_logs([turn])
    assert by_model["smart-chat"].charged == pytest.approx([4.0])
    assert by_model["smart-chat"].turns == 1
