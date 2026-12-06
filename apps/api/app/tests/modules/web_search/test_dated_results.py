"""A search about now also reads news pages, each with the day it was published.

Live 2026-10-25: "who won the world series this year?" was answered "The Tampa Bay Rays
won" from a winners' table whose 2026 row read "Tampa Bay Rays | 0 | 1 | Milwaukee
Brewers", while the series was one game old. No page said when it was written.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, tzinfo
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.gateways.web_search_gateway import WebSearchHit, _published_at, search_web
from app.modules.web_search import search_cache
from app.modules.web_search.formatting import format_search_block
from app.modules.web_search.recency import wants_dated_results
from app.modules.web_search.search_cache import _run_search, _search_cache_key
from app.modules.web_search.source_dates import published_note


@pytest.mark.parametrize(
    ("text", "dated"),
    [
        ("who won the world series this year?", True),
        ("wait is it over already? i thought it just started", True),
        ("so what's the score in the series right now?", True),
        ("is the world series over?", True),
        ("when is game 3?", True),
        ("did the dodgers win?", True),
        ("has the election been called?", True),
        ("is the iphone 18 out", True),
        ("is the new zelda out yet", True),
        ("latest iphone", True),
        ("World Series 2026", True),
        # History, places, and words that only look like now (review of the first draft).
        ("who won the 1998 world series", False),
        ("who won the first super bowl", False),
        ("i already know python, what language next?", False),
        ("explain the current account deficit", False),
        ("restaurants open right now near me", False),
        # A places question that names its place lists places too (review, 2026-11-09).
        ("Where should we eat in Rome tonight?", False),
        ("Best Ethiopian restaurant in DC open right now?", False),
        ("best bars in Bole this weekend?", False),
        # Second review: words that only look like now, and live asks it missed.
        ("how are credit scores calculated", False),
        ("breaking bad cast", False),
        ("how to write a catchy headline", False),
        ("yesterday by the beatles chords", False),
        ("what are good new year's resolutions for this year", False),
        ("election results", True),
        ("who's in the world series", True),
        ("is the government still shut down", True),
        ("what is the capital of france?", False),
        ("how does photosynthesis work", False),
    ],
)
def test_wants_dated_results(text: str, dated: bool) -> None:
    with patch("app.modules.web_search.recency.datetime") as clock:
        clock.now.return_value = datetime(2026, 10, 25, tzinfo=UTC)
        assert wants_dated_results(text) is dated


@pytest.mark.parametrize(
    ("raw", "published"),
    [
        ("Sat, 24 Oct 2026 10:00:00 GMT", "2026-10-24T10:00:00+00:00"),
        ("2026-10-23T21:00:24Z", "2026-10-23T21:00:24+00:00"),
        ("2026-10-23", "2026-10-23"),
        ("", ""),
        ("yesterday", ""),
        (None, ""),
    ],
)
def test_published_at(raw: object, published: str) -> None:
    assert _published_at(raw) == published


def test_the_note_is_the_users_own_day() -> None:
    """A recap posted at 03:30 GMT on the 25th was written on the 24th in Los Angeles."""
    late = "2026-10-25T03:30:00+00:00"
    assert published_note(late, date(2026, 10, 24), "America/Los_Angeles") == (
        "[Published or updated Saturday, October 24, 2026 (today).] "
    )
    assert published_note(late, date(2026, 10, 25), "Africa/Nairobi") == (
        "[Published or updated Sunday, October 25, 2026 (today).] "
    )
    assert published_note("2026-10-24", date(2026, 10, 25), "UTC") == (
        "[Published or updated Saturday, October 24, 2026 (yesterday).] "
    )
    assert published_note("", date(2026, 10, 25), "UTC") == ""


def _tavily(results: list[dict[str, str]]) -> AsyncMock:
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {"results": results}
    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    return client


@pytest.mark.asyncio
async def test_a_news_search_asks_tavily_for_news_and_keeps_the_day() -> None:
    settings = Settings(tavily_api_key="test-key", web_search_fallback_enabled=False)
    client = _tavily(
        [
            {
                "title": "Rays score 4 runs in first inning of World Series Game 2",
                "url": "https://www.mlb.com/news/rays-game-2",
                "content": "Game 2 at American Family Field.",
                "published_date": "Sun, 25 Oct 2026 04:00:00 GMT",
            }
        ]
    )
    with patch("app.gateways.web_search_gateway.get_pooled_client", return_value=client):
        hits = await search_web(settings, "World Series 2026", topic="news")
    assert client.post.await_args.kwargs["json"]["topic"] == "news"
    assert hits[0].published == "2026-10-25T04:00:00+00:00"


@pytest.mark.asyncio
async def test_a_news_search_finds_nothing_without_tavily() -> None:
    """DuckDuckGo gives no dates; the turn's own search already ran it."""
    settings = Settings(mock_llm_enabled=True, tavily_api_key="", web_search_fallback_enabled=True)
    assert await search_web(settings, "World Series 2026", topic="news") == []
    assert await search_web(settings, "World Series 2026")


def test_the_news_search_has_its_own_cache_entry() -> None:
    general = _search_cache_key("world series", 5, user_id="u")
    assert _search_cache_key("world series", 5, user_id="u", topic="general") == general
    assert _search_cache_key("world series", 5, user_id="u", topic="news") == f"{general}:news"


def _hit(name: str, published: str = "") -> WebSearchHit:
    return WebSearchHit(
        title=name, url=f"https://example.com/{name}", snippet=name, published=published
    )


@pytest.mark.asyncio
async def test_a_dated_search_adds_news_after_each_general_result(fake_redis):
    """The best general page stays first, and none is pushed out (review of the draft)."""
    settings = Settings(web_search_max_results=5)
    news = [_hit("game-1", "2026-10-24"), _hit("game-2", "2026-10-25"), _hit("shared"), _hit("n4")]
    general = [_hit("winners-list"), _hit("shared"), _hit("history")]
    recent_asked: list[bool] = []

    async def search(
        _settings, query, *, max_results, skip_tavily=False, topic="general", recent=False
    ):
        if topic == "general":
            recent_asked.append(recent)
        return news if topic == "news" else general

    with patch("app.modules.web_search.search_cache.web_search_gateway.search_web", search):
        merged, tried = await _run_search(
            settings, ["world series 2026"], redis=fake_redis, dated=True
        )
        plain, _ = await _run_search(settings, ["world series 2026"], redis=fake_redis)

    assert tried == ["world series 2026"]
    assert [hit.title for hit in merged] == [
        "winners-list",
        "game-1",
        "shared",
        "game-2",
        "history",
    ]
    assert [hit.title for hit in plain] == ["winners-list", "shared", "history"]
    # The general search of an ask about now keeps to the last year; a plain one does not.
    assert recent_asked == [True, False]
    # The news pages keep their moments through the cache.
    again, _ = await _run_search(settings, ["world series 2026"], redis=fake_redis, dated=True)
    assert [hit.published for hit in again if hit.published] == ["2026-10-24", "2026-10-25"]


@pytest.mark.asyncio
async def test_a_slow_news_search_never_holds_up_the_general_one(fake_redis):
    import asyncio

    settings = Settings(web_search_max_results=5)

    async def search(
        _settings, query, *, max_results, skip_tavily=False, topic="general", recent=False
    ):
        if topic == "news":
            await asyncio.sleep(30)
        return [_hit("winners-list")]

    with (
        patch("app.modules.web_search.search_cache.web_search_gateway.search_web", search),
        patch.object(search_cache, "NEWS_GRACE_SECONDS", 0.05),
    ):
        merged, _ = await asyncio.wait_for(
            _run_search(settings, ["world series 2026"], redis=fake_redis, dated=True), 2
        )
    assert [hit.title for hit in merged] == ["winners-list"]


def test_a_news_page_published_today_is_today_s() -> None:
    from app.modules.web_search.query_builders import filter_hits_to_today

    with patch("app.modules.web_search.query_builders.datetime") as clock:
        clock.now.return_value = datetime(2026, 10, 25, 12, tzinfo=UTC)
        kept = filter_hits_to_today(
            [_hit("fresh", "2026-10-25T09:00:00+00:00"), _hit("old", "2026-10-20T09:00:00+00:00")],
            "UTC",
        )
    assert [hit.title for hit in kept] == ["fresh"]


def test_the_search_block_says_when_each_page_was_published() -> None:
    hits = [
        _hit("game-2", "2026-10-25"),
        WebSearchHit(title="winners", url="https://example.com/w", snippet="2025 Dodgers"),
    ]
    with patch("app.modules.web_search.formatting.local_today", return_value=date(2026, 10, 25)):
        block = format_search_block(hits, user_timezone="America/New_York")
    assert (
        "1. game-2 (https://example.com/game-2) — [Published or updated Sunday, October 25, 2026 (today).]"
        in block
    )
    assert "2. winners (https://example.com/w) — 2025 Dodgers" in block


@pytest.mark.asyncio
async def test_a_query_naming_its_day_keeps_its_news_but_no_year_filter(fake_redis):
    """A turn about now still adds its news; a query dated with its own day ("weather in
    Paris Wednesday December 2 2026", ``recent`` false) keeps its general search off the
    year's filter, which dropped the undated pages that forecast the day (QA walk,
    2026-12-02)."""
    settings = Settings(web_search_max_results=5)
    asked: list[tuple[str, bool]] = []

    async def search(
        _settings, query, *, max_results, skip_tavily=False, topic="general", recent=False
    ):
        asked.append((topic, recent))
        return [_hit(f"{topic}-page")]

    with patch("app.modules.web_search.search_cache.web_search_gateway.search_web", search):
        await _run_search(
            settings, ["weather in Paris"], redis=fake_redis, dated=True, recent=False
        )

    assert sorted(asked) == [("general", False), ("news", False)]


# An ask for the news itself (round 2, 2026-12-05): "whats going on in the news today, anything
# big" was searched with today's date in its words and read "How long until December 6,
# 2026?", a Belfast Christmas show and a Bay Area events calendar (jordan#113); "What is the
# latest US news?" read a clickbait "US NEWS STORY" store beside them (#115).


@pytest.mark.asyncio
async def test_a_search_for_the_news_asks_tavily_for_that_range_s_news_pages() -> None:
    settings = Settings(tavily_api_key="test-key", web_search_fallback_enabled=False)
    client = _tavily(
        [
            {
                "title": "Trump says pilot of F-16 jet downed near Strait of Hormuz in good shape",
                "url": "https://www.aljazeera.com/news/f16",
                "content": "The jet crashed off the coast of Oman.",
                "published_date": "Sat, 05 Dec 2026 21:10:00 GMT",
            }
        ]
    )
    with patch("app.gateways.web_search_gateway.get_pooled_client", return_value=client):
        hits = await search_web(settings, "top news today", news_range="day")
    sent = client.post.await_args.kwargs["json"]
    assert (sent["topic"], sent["time_range"]) == ("news", "day")
    assert hits[0].published == "2026-12-05T21:10:00+00:00"


class _Ddgs:
    """DuckDuckGo's client, answering a news search with one dated item."""

    calls: list[tuple[str, object]] = []

    def __init__(self, **_kw: object) -> None: ...

    def __enter__(self) -> _Ddgs:
        return self

    def __exit__(self, *_exc: object) -> None: ...

    def news(self, query: str, *, timelimit: object = None, **_kw: object) -> list[dict]:
        self.calls.append(("news", timelimit))
        return [
            {
                "title": "ddg-news",
                "url": "https://n.example",
                "body": "b",
                "date": "2026-12-06T07:00:00+00:00",
            }
        ]

    def text(self, query: str, *, timelimit: object = None, **_kw: object) -> list[dict]:
        self.calls.append(("text", timelimit))
        return []


@pytest.mark.asyncio
async def test_a_search_for_the_news_falls_back_to_duckduckgo_s_news_of_that_range() -> None:
    """Unlike the news pages beside a general search, it is the turn's own search: without
    Tavily, DuckDuckGo answers it from the same range, and its news items keep the day they
    were published (review of #2885)."""
    settings = Settings(mock_llm_enabled=False, tavily_api_key="", web_search_fallback_enabled=True)
    _Ddgs.calls = []
    with patch.dict("sys.modules", {"ddgs": MagicMock(DDGS=_Ddgs)}):
        hits = await search_web(settings, "top news", news_range="day", skip_tavily=True)
    assert _Ddgs.calls == [("news", "d")]
    assert [(hit.title, hit.published) for hit in hits] == [
        ("ddg-news", "2026-12-06T07:00:00+00:00")
    ]


@pytest.mark.asyncio
async def test_a_search_for_the_news_is_the_turn_s_one_search(fake_redis) -> None:
    settings = Settings(web_search_max_results=5)
    asked: list[dict[str, object]] = []

    async def search(_settings, query, *, max_results, skip_tavily=False, **kind):
        asked.append(kind)
        return [_hit("news-page", "2026-12-05T21:10:00+00:00")]

    with patch("app.modules.web_search.search_cache.web_search_gateway.search_web", search):
        merged, _ = await _run_search(
            settings, ["latest US news"], redis=fake_redis, dated=True, news_range="week"
        )
    assert asked == [{"news_range": "week"}]
    assert [hit.title for hit in merged] == ["news-page"]
    assert _search_cache_key("q", 5, user_id="u", news_range="week") != _search_cache_key(
        "q", 5, user_id="u", recent=True
    )


def test_today_s_news_is_the_last_day_s_on_any_clock() -> None:
    """At 1:30 on a Sunday in Chicago, Saturday evening's stories are today's news."""
    from app.modules.web_search.query_builders import filter_hits_to_today

    evening = _hit("saturday-evening", "2026-12-06T03:10:00+00:00")  # 21:10 Saturday, Chicago
    old = _hit("thursday", "2026-12-03T15:00:00+00:00")
    with patch("app.modules.web_search.query_builders.datetime") as clock:
        clock.now.return_value = datetime(2026, 12, 6, 7, 32, tzinfo=UTC)  # 01:32 Sunday
        kept = filter_hits_to_today([evening, old], "America/Chicago")
    assert [hit.title for hit in kept] == ["saturday-evening"]


@pytest.mark.parametrize(
    ("message", "news_range"),
    [
        ("ok cool. whats going on in the news today, anything big", "day"),
        ("What is the latest US news?", "week"),
        ("what are the bulls playing tonight and what time", None),
        ("What is the top breaking news?", "day"),
        # Release notes and event calendars come from the general search (review of #2885).
        ("What's new in the latest iPhone?", None),
        ("Any updates on the latest Python release?", None),
        ("What's happening in Chicago today?", None),
        ("news about the 2008 financial crisis", None),
    ],
)
@pytest.mark.asyncio
async def test_the_tool_searches_news_asks_for_news_pages_with_the_read_s_words(
    fake_redis, message: str, news_range: str | None
) -> None:
    from app.modules.web_search.tool import WebSearchAdapter
    from app.tests.tool_context import tool_context

    cached = AsyncMock(return_value=([], ["q"]))
    ctx = tool_context(redis=fake_redis, user_query=message, user_timezone="America/Chicago")
    with patch("app.modules.web_search.tool.run_cached_search", cached):
        await WebSearchAdapter(Settings()).invoke({"query": "top news"}, ctx)
    call = cached.await_args
    assert call is not None
    assert call.args[1] == ["top news"]
    assert call.kwargs["news_range"] == news_range


@pytest.mark.parametrize(
    ("query", "searched"),
    [
        ("top breaking news Sunday December 6 2026", "top breaking news"),
        ("biggest news today Sunday December 6 2026", "biggest news today"),
        ("latest US news December 06, 2026", "latest US news"),
        ("news 2026-12-06", "news"),
        ("news December 16 2026", "news December 16 2026"),
        ("Sunday", "Sunday"),
        ("Sunday Night Football latest news", "Sunday Night Football latest news"),
        ("top news December 6th, 2026", "top news"),
        ("news on Dec 6", "news"),
        ("December 6 news", "December 6 news"),
    ],
)
def test_a_ranged_news_search_drops_today_s_date(query: str, searched: str) -> None:
    """The read dates "What is the top breaking news?" with today, and the words found
    "December 6" topic pages and a date-named clickbait store (WS-F live replay,
    2026-12-06); the provider's day range already keeps the news to today's. Only a closing
    date goes, never a weekday or a date inside a name (review of #2885)."""
    from app.modules.web_search import query_builders

    class _Sunday(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> _Sunday:
            return cls(2026, 12, 6, 1, 32, tzinfo=tz)

    with patch.object(query_builders, "datetime", _Sunday):
        assert query_builders.without_today_date(query, "America/Chicago") == searched


@pytest.mark.asyncio
async def test_the_tool_searches_a_read_dated_news_query_without_its_date(fake_redis) -> None:
    """The read closes "What is the latest US news?" with today's date; the ranged news
    search drops it (review of #2885)."""
    from app.modules.web_search import query_builders
    from app.modules.web_search.tool import WebSearchAdapter
    from app.tests.tool_context import tool_context

    class _Sunday(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> _Sunday:
            return cls(2026, 12, 6, 1, 32, tzinfo=tz)

    cached = AsyncMock(return_value=([], ["q"]))
    ctx = tool_context(
        redis=fake_redis, user_query="What is the latest US news?", user_timezone="America/Chicago"
    )
    with (
        patch.object(query_builders, "datetime", _Sunday),
        patch("app.modules.web_search.tool.run_cached_search", cached),
    ):
        await WebSearchAdapter(Settings()).invoke(
            {"query": "latest US news Sunday December 6 2026"}, ctx
        )
    assert cached.await_args is not None
    assert cached.await_args.args[1] == ["latest US news"]


@pytest.mark.parametrize(
    ("raw", "published"),
    [
        ("2026-12-06T07:00:00+00:00", "2026-12-06T07:00:00+00:00"),
        ("2026-12-06T01:00:00-06:00", "2026-12-06T07:00:00+00:00"),
        ("2026-12-06T07:00:00", "2026-12-06"),
        ("yesterday", ""),
        (None, ""),
    ],
)
def test_a_duckduckgo_news_date_is_kept_in_utc(raw: object, published: str) -> None:
    from app.gateways.web_search_gateway import _ddg_item_to_hit

    hit = _ddg_item_to_hit({"title": "T", "url": "https://n.example", "body": "b", "date": raw})
    assert hit is not None and hit.published == published
