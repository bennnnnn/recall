"""Web search MCP adapter."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from app.core.config import Settings
from app.gateways.mcp.base import TavilyBudget, ToolContext, ToolResult
from app.models.schemas.tools import WebSearchToolInput
from app.modules.web_search.formatting import (
    NEWEST_SOURCE_RULE,
    SEARCH_DONE_RULE,
    sources_payload,
)
from app.modules.web_search.geo_intent import is_geo_query
from app.modules.web_search.query_builders import (
    anchor_to_location,
    filter_hits_to_today,
    is_current_news_request,
    is_news_today_request,
    news_range_of,
    without_today_date,
)
from app.modules.web_search.query_privacy import without_saved_facts
from app.modules.web_search.recency import wants_dated_results
from app.modules.web_search.search_cache import run_cached_search
from app.modules.web_search.source_dates import local_today, page_body, page_note
from app.services.prompt_safety import wrap_untrusted
from app.services.quota.messages import reset_on_their_clock
from app.services.text.number_text import NUMBER_WORDS
from app.services.time.zone_units import units_rule

if TYPE_CHECKING:
    from app.gateways.web_search_gateway import WebSearchHit

# The tool result the model reads: a search that errored is not one that found nothing.
_NO_RESULTS = (
    "No results: the search ran and found nothing for this query. Say you couldn't find "
    "it; do not fill in from memory."
)
_SEARCH_FAILED = (
    "Search failed: the search service didn't respond, so nothing was retrieved. Say the "
    "search didn't work just now; do not say nothing exists, and do not present an answer "
    "from memory as checked."
)

# A second search in a turn whose message covers one (``TurnTavilyBudget.begin_search``).
_SEARCH_USED = (
    "Not searched: this message's web search is already used. Answer from the results "
    "you have; say plainly what you could not check, and do not fill in current facts "
    "from memory."
)

# The plan's daily searches are used up (``TurnTavilyBudget.daily_limit_reached``).
_SEARCH_LIMIT = (
    "Not searched: the user's web searches for today are used up; they reset at "
    "midnight UTC. Tell the user plainly that you can't search the web again until "
    "then. Do not give current facts (news, prices, scores, results, who holds a post, "
    "releases) from memory, and do not present an answer from memory as checked."
)

# A small explicit list size: one to ten, from number_text's one table.
_COUNT_WORDS = {word: value for word, value in NUMBER_WORDS.items() if 1 <= value <= 10}


def _requested_news_count(text: str) -> int | None:
    """Read a small explicit list size without treating dates as counts."""
    lowered = text.casefold()
    for word, count in _COUNT_WORDS.items():
        if f" {word} " in f" {lowered} ":
            return count
    for token in lowered.replace("?", " ").replace(",", " ").split():
        if token.isdigit():
            count = int(token)
            if 1 <= count <= 10:
                return count
    return None


_SHOWN = 8


def _with_rules(lines: list[str], zone_name: str | None) -> str:
    """The pages in their untrusted block, after the app's own rules: the turn's one search,
    the newest source's and the user's units. Inside the block a rule reads as page text to
    ignore, and ESPN's 19 points lost to an aggregator's 29 (kebede#38, review of #2884);
    told the units only in the clock line, a reply to a phone in Chicago still gave a
    forecast page's "6°C to 7°C" first (WS-F live replay, 2026-12-06)."""
    rules = [SEARCH_DONE_RULE, NEWEST_SOURCE_RULE, units_rule(zone_name)]
    pages = wrap_untrusted("web search", "\n".join(lines))
    return "\n".join([*filter(None, rules), pages])


def _not_searched(budget: TavilyBudget, zone_name: str | None) -> str | None:
    """Why no search ran, for the model to say: today's searches used up (their reset on the
    user's clock), or this message's one search already made. None when one ran (a failed
    one says so itself)."""
    if budget.search_failed:
        return None
    if budget.daily_limit_reached:
        return _SEARCH_LIMIT.replace("midnight UTC", reset_on_their_clock(zone_name))
    return _SEARCH_USED if budget.search_used else None


class WebSearchAdapter:
    name = "web_search"
    input_schema = WebSearchToolInput

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def describe(self) -> str:
        # The date where the model decides: told only in the system prompt, it answered
        # "who won the last world cup" with 2022's final in November 2026.
        today = datetime.now(UTC).strftime("%B %Y")
        return (
            f"Today is {today}. "
            "Search the web for current information. Call it before you write anything "
            "when the answer may have changed since you were trained: who holds an office "
            "or a title, winners, results and scores, records and rankings, prices, rates "
            "and figures that move (a population, a statistic), releases and versions, "
            "news, events and schedules, laws and rules, and anything about this year or "
            "the latest. Your training stopped well before today's date (the prompt has "
            "it): when the answer could have changed since, such as the most recent winner, "
            "whether something has come out yet, or what comes next, search rather than "
            "answer from memory. Call it whenever the user asks you to search, look something up, "
            "google it or check online, or consult a named public website or online document. "
            "Include the source name even for school subjects. Otherwise skip greetings and what "
            "stays true (definitions, history, science, maths, how things work, code, "
            "writing, advice), for what the user tells you about their own life, for work on "
            "this conversation itself (a summary of it, another practice problem, explaining "
            "something again, made-up sample data), or for the date or time anywhere (the "
            "prompt has the user's clock). A short opener such as "
            "'what's going on?' or 'what's up?' with nothing named is a hello: answer it as "
            "a friend would. A question about what you can do ('can you search the web?') is "
            "answered, not searched. Never tell the user why you did or did not search. "
            "The query must stand alone: spell out who or what "
            "the conversation is about (a full name, a place), never 'it', 'her' or 'do a "
            "search'. Write it as a person types into a search engine. A question about "
            "particular days (the weather today, tomorrow's forecast, this weekend, tonight's "
            "game) names their dates from the prompt's clock, never 'today', 'tomorrow' or "
            "'this weekend' (\"Denver weather forecast Thursday December 3 2026\"), and only "
            "such a dated query sets recent false: pages that forecast a day carry no date, "
            "and the last year's filter drops them. Otherwise "
            "no month or year unless the question names one, and recent false only for a "
            "question about the past. Never put what saved memory says about the user (their name, health, "
            "family, job, where they live) in the query: it goes to an outside search "
            "service. Search only for what this conversation asks, and use what you know "
            "about them when you write the answer."
        )

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.describe(),
                "parameters": WebSearchToolInput.model_json_schema(),
            },
        }

    async def _search(
        self, query: str, args: dict[str, Any], ctx: ToolContext
    ) -> list[WebSearchHit]:
        """The turn's one search, on the same cache and per-user Tavily reservation as the
        heuristic search path: a call the model makes never bypasses the daily cap."""
        news_range = news_range_of(ctx.user_query)
        if news_range:
            query = without_today_date(query, ctx.user_timezone)
        hits, _tried = await run_cached_search(
            self.settings,
            [query],
            user=ctx.user,
            redis=ctx.redis,
            budget=ctx.tavily_budget,
            # The tool is for what changes, so its pages are from the last year unless the
            # model says the question is about the past: "who is top of the premier league
            # table" named no time, was searched with none, and read a mid-October table
            # (2026-11-05). The news search beside it stays for asks about now in the
            # user's words ("latest", "right now"); it costs a second search.
            dated=wants_dated_results(ctx.user_query),
            # A query dated with its day (``recent`` false) keeps its general search off the
            # year's filter, which a turn about now put back and which dropped the undated
            # pages that forecast that day (QA walk, 2026-12-02); its news search stays.
            recent=args.get("recent") is not False,
            # An ask for the news itself searches news pages from the last day (today's) or
            # week (the latest). Today's date written into the words found pages about the
            # date: "How long until December 6, 2026?", a Belfast Christmas show and a Bay
            # Area events calendar for "whats going on in the news today" (jordan#113,
            # 2026-12-05), and a clickbait "US NEWS STORY" store for "the latest US news".
            news_range=news_range,
        )
        return hits

    async def invoke(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        query = str(args.get("query") or "").strip()
        if not query:
            return ToolResult(name=self.name, content="Missing query.")
        user_query = ctx.user_query
        if ctx.saved_facts:
            # The phone's own location is the turn's to search with ("concerts this
            # weekend" + Denver), even when a saved fact names the same city.
            said = (*(ctx.user_texts or (user_query,)), *filter(None, (ctx.user_location,)))
            query = without_saved_facts(query, ctx.saved_facts, said)
        current_news = is_current_news_request(user_query)
        news_today = is_news_today_request(user_query)
        if ctx.user_location and is_geo_query(user_query):
            query = anchor_to_location(query, ctx.user_location)
        # One search per turn: a repeat call gets the first call's result.
        first = ctx.first_results.get(self.name)
        if first is not None:
            return first
        # Same cache + per-user Tavily reservation as the heuristic search path
        # — model-initiated calls must not bypass the daily cap.
        hits = await self._search(query, args, ctx)
        if not hits and (refused := _not_searched(ctx.tavily_budget, ctx.user_timezone)):
            result = ToolResult(name=self.name, content=refused)
            ctx.first_results[self.name] = result
            return result
        if news_today:
            hits = filter_hits_to_today(hits, ctx.user_timezone)
        requested_count = _requested_news_count(user_query) if news_today else None
        if requested_count is not None and len(hits) < requested_count:
            result = ToolResult(
                name=self.name,
                content=(
                    f"Only {len(hits)} independently dated same-day result(s) were found, "
                    f"fewer than the {requested_count} requested. Do not use the result details, "
                    "split one source into multiple developments, substitute older news, or invent "
                    "items. Tell the user the requested same-day list could not be verified."
                ),
            )
            ctx.first_results[self.name] = result
            return result
        if not hits:
            content = _NO_RESULTS
            if ctx.tavily_budget.search_failed:
                content = _SEARCH_FAILED
            elif news_today:
                content = (
                    "No search result explicitly verified an item for the user's current "
                    "local date. Say that no same-day developments could be verified; do not "
                    "substitute older news or invent items."
                )
            result = ToolResult(name=self.name, content=content)
        else:
            # The general results and the dated pages beside them (``search_cache``).
            shown = hits[:_SHOWN]
            today = local_today(ctx.user_timezone)
            lines = [
                f"- {hit.title}: {hit.url}\n  {page_note(hit.published, hit.snippet, today, ctx.user_timezone)}"
                f"{page_body(hit.snippet, today)}"
                for hit in shown
            ]
            if current_news:
                lines.insert(
                    0,
                    "The search was for the latest pages. "
                    f"Only {len(shown)} matching result(s) were verified. Only describe an item "
                    "as today's when its result explicitly supports that date, and do not invent "
                    "extra items to satisfy a requested count.",
                )
            result = ToolResult(
                name=self.name,
                # The turn's one search: said outside the untrusted block, as the app's
                # own rule (review of #2764).
                content=_with_rules(lines, ctx.user_timezone),
                # ``hits`` are the source chips; ``pages`` what the reply read, which the
                # turn keeps as its sources (``tool_loop.results``): a claim checked against
                # the chips' 280 characters looked unsupported when the page held it.
                data={"hits": sources_payload(shown), "pages": [asdict(hit) for hit in shown]},
            )
        ctx.first_results[self.name] = result
        return result
