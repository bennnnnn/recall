"""A search result whose page is a data payload is content; one that holds only an error is
not (``web_search.data_rows``)."""

from __future__ import annotations

import pytest

from app.gateways.web_search_gateway import WebSearchHit
from app.modules.web_search.data_rows import holds_data, readable
from app.modules.web_search.search_cache import _merged
from app.modules.web_search.source_quality import is_error_page

# Tavily's live row for "Denver weather today" (2026-12-02), as it comes.
_WEATHER_ROW = (
    '{"location": {"name": "Denver", "region": "Colorado", "country": "United States of '
    'America", "localtime": "2026-12-02 09:33"}, "current": {"last_updated": "2026-12-02 '
    '09:15", "temp_c": 4.4, "temp_f": 39.9, "humidity": 45, "wind_dir": "SSE", '
    '"chance_of_rain": 10, "condition": "Overcast"}}'
)


def _hit(snippet: str, url: str = "https://www.weatherapi.com/") -> WebSearchHit:
    return WebSearchHit(title="Weather in Denver", url=url, snippet=snippet)


def test_a_live_data_row_is_content_read_as_lines() -> None:
    assert not is_error_page(_hit(_WEATHER_ROW))
    assert readable(_WEATHER_ROW).split("\n") == [
        "location: name Denver, region Colorado, country United States of America, "
        "localtime 2026-12-02 09:33",
        "current: last_updated 2026-12-02 09:15, temp_c 4.4, temp_f 39.9, humidity 45, "
        "wind_dir SSE, chance_of_rain 10, condition Overcast",
    ]


def test_the_merged_results_keep_the_live_row_as_lines() -> None:
    page = _hit("Partly cloudy, high 54F.", url="https://example.com/denver")
    merged = _merged([("Denver weather today", [_hit(_WEATHER_ROW), page])], 5)
    assert [hit.url for hit in merged] == ["https://www.weatherapi.com/", page.url]
    assert merged[0].snippet.startswith("location: name Denver")


@pytest.mark.parametrize(
    "snippet",
    [
        "{'error': {'code': 2007, 'message': 'API key has reached maximum calls'}}",
        '{"message":"Unauthorized"}',
        '{"detail":"Not found."}',
        '{"type": "about:blank", "title": "Not Found", "status": 404}',
        '{"cod": 401, "message": "Invalid API key"}',
        '{"timestamp": "2026-12-02T09:00:00Z", "status": 404, "error": "Not Found", "path": "/x"}',
        '{"success": false, "message": "Quota exceeded"}',
        '{"ok": false, "error": "rate_limited", "retry": 30}',
        '{"errors": [{"message": "bad query"}], "data": null}',
        '{"statusCode": 404, "message": "Not found"}',
        '[{"message": "rate limited"}]',
        '{"message": "Not Found", "documentation_url": "https://docs.github.com/rest"}',
        '{"message": "Server Error", "exception": "Error", "file": "a.php", "line": 3}',
        '{"message": "boom", "stack": "Error: boom"}',
        '{"status": "error", "reason": "Invalid key"}',
        '{"status": 429, "retry_after": 30}',
        '{"Message": "An error has occurred.", "ExceptionMessage": "Boom"}',
        # Python's printing of an error page.
        "{'error': 'quota', 'detail': 'over'}",
        # Nested past any data row: no recursion without end.
        "[" * 500 + "1" + "]" * 500,
        "[]",
        # Cut off by the snippet's length: no payload to read.
        '{"location": {"name": "Den',
    ],
)
def test_a_payload_with_no_data_is_no_source(snippet: str) -> None:
    assert not holds_data(snippet)
    assert is_error_page(_hit(snippet))
    assert readable(snippet) == snippet


def test_a_forecast_row_keeps_its_days_values_and_a_python_printed_row_reads_too() -> None:
    forecast = (
        '{"location": {"name": "Denver"}, "forecast": {"forecastday": [{"date": "2026-12-02",'
        ' "day": {"maxtemp_c": 7.1, "mintemp_c": -2.0, "condition": "Sunny"}}]}}'
    )
    assert "maxtemp_c 7.1" in readable(forecast) and "condition Sunny" in readable(forecast)
    printed = _WEATHER_ROW.replace('"', "'")
    assert not is_error_page(_hit(printed))
    assert readable(printed) == readable(_WEATHER_ROW)


def test_a_data_row_titled_as_an_error_is_still_no_source() -> None:
    hit = WebSearchHit(title="403 Forbidden", url="https://example.com/x", snippet=_WEATHER_ROW)
    assert is_error_page(hit)


def test_prose_is_left_as_it_is() -> None:
    assert readable("Sunny, 18°C, light wind.") == "Sunny, 18°C, light wind."
