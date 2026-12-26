"""Whose pages a turn's sources are: a web search's, or the links the user gave."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.gateways.web_search_gateway import WebSearchHit
    from app.modules.chat.turn_prep.context import StreamContext


def searched(ctx: StreamContext) -> bool:
    """A web search answered the turn. A page the user linked is a source too, but it answers
    only for itself: the turn may still search, and the rest of the reply is not held to it."""
    sources = ctx.search_sources if isinstance(ctx.search_sources, list) else []
    return any(hit.provider != "direct" for hit in sources)


def add_search_hits(ctx: StreamContext, hits: list[WebSearchHit]) -> None:
    """The first search's pages become the turn's, after the links the user gave. A page that is
    both stays twice: the search may have read another part of it (its chip is shown once)."""
    if hits and not searched(ctx):
        ctx.search_sources = [*ctx.search_sources, *hits]
