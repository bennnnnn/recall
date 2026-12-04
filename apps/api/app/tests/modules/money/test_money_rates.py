"""Today's average from one search and one read, used only when every check passes."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from app.core.config import Settings
from app.gateways.web_search_gateway import WebSearchHit
from app.modules.money import rates
from app.modules.money.catalog import RateLookup, product
from app.modules.money.rates import RateReading, checked, current_average
from app.tests.modules.money.money_support import HITS, TODAY


def _mortgage_lookup() -> RateLookup:
    lookup = product("mortgage").lookup
    assert lookup is not None
    return lookup


_LOOKUP = _mortgage_lookup()
assert _LOOKUP is not None


def _reading(**fields: Any) -> RateReading:
    base: dict[str, Any] = {
        "found": True,
        "rate_percent": 6.27,
        "as_of": "2026-10-16",
        "source_url": "https://www.freddiemac.com/pmms",
    }
    base.update(fields)
    return RateReading(**base)


def test_checked_keeps_a_reading_that_passes() -> None:
    rate = checked(_reading(), HITS, _LOOKUP, 30, "the United States", TODAY)
    assert rate is not None
    assert (rate.value, rate.as_of, rate.source_url) == (6.27, date(2026, 10, 16), HITS[0].url)
    assert rate.source_title == HITS[0].title and rate.name == "30-year fixed mortgage rate"


@pytest.mark.parametrize(
    "reading",
    [
        _reading(source_url="https://elsewhere.example/rates"),  # not a page the search returned
        _reading(rate_percent=0.4),  # below what a mortgage costs
        _reading(rate_percent=31.0),  # above it
        _reading(as_of="2026-08-01"),  # older than the row allows
        _reading(as_of="2027-01-01"),  # in the future
        _reading(as_of="last week"),  # not a date
        _reading(as_of=None),
        _reading(rate_percent=None),
        _reading(found=False),
        None,  # the read gave nothing usable
    ],
)
def test_checked_drops_a_reading_that_fails(reading: RateReading | None) -> None:
    assert checked(reading, HITS, _LOOKUP, 30, "the United States", TODAY) is None


def _card_lookup() -> RateLookup:
    lookup = product("card").lookup
    assert lookup is not None
    return lookup


_CARD = _card_lookup()
# The page a 15.79% average came from (500-turn chat test, 2026-12-03, daniel#1, aisha#113,
# leo#65): a 2017 press release, read as "as of Nov 26, 2026".
_PRESS = WebSearchHit(
    title=(
        "CreditCards.com Weekly Credit Card Rate Report: Average card APR remains at 15.79 "
        "percent for second week"
    ),
    url=(
        "https://www.prnewswire.com/news-releases/creditcardscom-weekly-credit-card-rate-report-"
        "average-card-apr-remains-at-1579-percent-for-second-week-300459417.html"
    ),
    snippet="NEW YORK, Nov. 26 /PRNewswire/ -- The average credit card APR remains at 15.79%.",
)
_CARD_DAY = date(2026, 11, 30)


def _card_reading(as_of: str, url: str = _PRESS.url) -> RateReading:
    return RateReading(found=True, rate_percent=15.79, as_of=as_of, source_url=url)


@pytest.mark.parametrize(
    "hit",
    [
        _PRESS,  # no year: the read put this year on it
        replace(_PRESS, published="2017-11-26"),
        replace(_PRESS, snippet="Rates as of November 26, 2017: 15.79%."),
        # Published (or updated) this week, but the text gives another year (review of #2749).
        replace(_PRESS, published="2026-11-25", snippet="Rates as of November 26, 2017: 15.79%."),
    ],
)
def test_a_date_the_page_never_gives_is_no_average(hit: WebSearchHit) -> None:
    reading = _card_reading("2026-11-26", hit.url)
    assert checked(reading, [hit], _CARD, None, "the United States", _CARD_DAY) is None


@pytest.mark.parametrize(
    "hit",
    [
        replace(_PRESS, snippet="As of November 26, 2026, the average APR is 15.79%."),
        replace(_PRESS, snippet="Week of 26 Nov 2026: 15.79%."),
        replace(_PRESS, snippet="Updated 11/26/2026."),
        replace(_PRESS, url="https://example.com/rates/2026/11/26/card-apr"),
        replace(_PRESS, published="2026-11-24T10:00:00+00:00"),
        # A monthly figure: its month and year.
        replace(_PRESS, snippet="The average card APR in November 2026 was 15.79%."),
        # A quarterly one: its quarter (review of #2749).
        replace(_PRESS, snippet="Q4 2026: the average card APR was 15.79%."),
        replace(_PRESS, snippet="4Q2026 average APR 15.79%."),
        # An address's slug and a timestamp (review of #2749).
        replace(_PRESS, url="https://example.com/credit-card-rates-november-26-2026"),
        replace(_PRESS, snippet="Updated 2026-11-26T10:00:00Z."),
        replace(_PRESS, snippet="As of the 26th of November 2026, 15.79%."),
        replace(_PRESS, snippet="In the fourth quarter of 2026 the average APR was 15.79%."),
    ],
)
def test_a_date_the_page_gives_keeps_the_average(hit: WebSearchHit) -> None:
    reading = _card_reading("2026-11-26", hit.url)
    rate = checked(reading, [hit], _CARD, None, "the United States", _CARD_DAY)
    assert rate is not None and rate.as_of == date(2026, 11, 26)


@pytest.mark.parametrize(
    ("snippet", "country", "as_of", "kept"),
    [
        # Review of #2749: a page's numbers in its country's order, and AP style's "Sept.".
        ("Rates as of 26/11/2026.", "the United Kingdom", "2026-11-26", True),
        ("Stand: 26.11.2026.", "the euro area", "2026-11-26", True),
        ("Updated 11/05/2026.", "the United Kingdom", "2026-11-05", False),  # 11 May
        ("Updated 11/05/2026.", "the United States", "2026-11-05", True),
        ("Updated Sept. 24, 2026.", "the United States", "2026-09-24", True),
        ("Average for Sept 2026.", "the United States", "2026-09-24", True),
    ],
)
def test_a_page_s_date_is_read_as_its_country_writes_it(
    snippet: str, country: str, as_of: str, kept: bool
) -> None:
    hit = replace(_PRESS, snippet=snippet)
    day = date.fromisoformat(as_of)
    rate = checked(_card_reading(as_of, hit.url), [hit], _CARD, None, country, day)
    assert (rate is not None) is kept


def test_a_malformed_reading_never_validates() -> None:
    with pytest.raises(ValueError):
        RateReading.model_validate({"found": "maybe", "rate_percent": "six"})


def test_the_term_picks_the_nearest_published_bucket() -> None:
    assert (_LOOKUP.term_bucket(20), _LOOKUP.term_bucket(25), _LOOKUP.term_bucket(None)) == (
        15,
        30,
        30,
    )
    car = product("car").lookup
    assert car is not None and car.term_bucket(66) == 72


async def test_current_average_searches_reads_and_caches(monkeypatch, fake_redis) -> None:
    queries: list[list[str]] = []

    async def search(settings: Settings, found: list[str], **_: Any) -> tuple[list, list]:
        queries.append(found)
        return HITS, []

    async def read(**_: Any) -> RateReading:
        return _reading()

    monkeypatch.setattr(rates, "run_cached_search", search)
    monkeypatch.setattr(rates.litellm_gateway, "complete_structured", read)
    settings = Settings()
    first = await current_average(
        product("mortgage"), 30, "the United States", settings, fake_redis, today=TODAY
    )
    again = await current_average(
        product("mortgage"), 28, "the United States", settings, fake_redis, today=TODAY
    )
    assert first is not None and again == first
    assert queries == [["average 30-year fixed mortgage rate this week the United States"]]


async def test_current_average_is_none_when_the_search_fails(monkeypatch) -> None:
    async def broken(*_: Any, **__: Any) -> tuple[list, list]:
        raise RuntimeError("no providers")

    monkeypatch.setattr(rates, "run_cached_search", broken)
    assert (
        await current_average(product("card"), None, "Kenya", Settings(), None, today=TODAY) is None
    )


async def test_a_product_with_no_lookup_has_no_average() -> None:
    assert await current_average(product("loan"), 5, "the United States", Settings(), None) is None


async def test_a_used_car_has_its_own_average(monkeypatch, fake_redis) -> None:
    """Live (2026-10-25): a used car got the new-car average. Each kind searches and caches
    apart, and names itself in the reply's words. Used-car averages are published for all
    terms at once, so that lookup names no term."""
    queries: list[list[str]] = []

    async def search(settings: Settings, found: list[str], **_: Any) -> tuple[list, list]:
        queries.append(found)
        return HITS, []

    async def read(**_: Any) -> RateReading:
        return _reading(rate_percent=11.2)

    monkeypatch.setattr(rates, "run_cached_search", search)
    monkeypatch.setattr(rates.litellm_gateway, "complete_structured", read)
    car, country = product("car"), "the United States"
    used = await current_average(
        car, 60, country, Settings(), fake_redis, today=TODAY, variant="used"
    )
    new = await current_average(car, 60, country, Settings(), fake_redis, today=TODAY)
    again = await current_average(
        car, 60, country, Settings(), fake_redis, today=TODAY, variant="used"
    )
    assert used is not None and used.name == "used car loan rate"
    assert new is not None and new.name == "60-month new car loan rate"
    assert again == used
    assert queries == [
        ["average used car loan rate this week the United States"],
        ["average 60-month new car loan rate this week the United States"],
    ]


def test_each_kind_checks_its_own_plausible_range() -> None:
    car = product("car")
    new, used = car.rate_lookup(), car.rate_lookup("used")
    assert new is not None and new is car.lookup
    assert used is not None and used is not new
    high = _reading(rate_percent=27.0)
    assert checked(high, HITS, used, None, "the United States", TODAY) is not None
    assert checked(high, HITS, new, 60, "the United States", TODAY) is None
    assert car.rate_lookup("unknown") is car.lookup


async def test_a_mixed_average_says_what_it_averages_from_the_cache_too(
    monkeypatch, fake_redis
) -> None:
    """The savings average judges no rate (``RateLookup.spread``), read or cached."""

    async def search(settings: Settings, found: list[str], **_: Any) -> tuple[list, list]:
        return HITS, []

    async def read(**_: Any) -> RateReading:
        return _reading(rate_percent=0.37)

    monkeypatch.setattr(rates, "run_cached_search", search)
    monkeypatch.setattr(rates.litellm_gateway, "complete_structured", read)
    savings = product("savings")
    found = [
        await current_average(
            savings, None, "the United States", Settings(), fake_redis, today=TODAY
        )
        for _ in range(2)
    ]
    assert all(rate is not None and "high-yield" in rate.spread for rate in found)

    async def mortgage_rate(**_: Any) -> RateReading:
        return _reading()

    monkeypatch.setattr(rates.litellm_gateway, "complete_structured", mortgage_rate)
    mortgage = await current_average(
        product("mortgage"), 30, "the United States", Settings(), fake_redis, today=TODAY
    )
    assert mortgage is not None and mortgage.spread == ""


async def test_current_average_searches_on_the_budget_it_is_given(monkeypatch, fake_redis) -> None:
    budget = object()
    given: list[object] = []

    async def search(settings: Settings, found: list[str], **kwargs: Any) -> tuple[list, list]:
        given.append(kwargs.get("budget"))
        return HITS, []

    async def read(**_: Any) -> RateReading:
        return _reading()

    monkeypatch.setattr(rates, "run_cached_search", search)
    monkeypatch.setattr(rates.litellm_gateway, "complete_structured", read)
    await current_average(
        product("mortgage"),
        30,
        "the United States",
        Settings(),
        fake_redis,
        today=TODAY,
        budget=budget,  # type: ignore[arg-type]
    )
    assert given == [budget]


@pytest.mark.asyncio
@pytest.mark.parametrize("cached", ["not json", "{}", "[1]", '{"value": "x"}', "null"])
async def test_an_unreadable_cached_rate_is_a_miss(fake_redis, cached: str) -> None:
    await fake_redis.set("money:average:v2:test", cached)
    assert await rates._cached(fake_redis, "money:average:v2:test") is None
