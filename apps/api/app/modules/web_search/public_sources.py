"""Read public sources with bounded, DNS-pinned requests and isolated document parsing."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

import httpx

from app.core.attachment_limits import MAX_ATTACHMENT_SIZE
from app.core.document_executor import run_document
from app.gateways import safe_fetch
from app.gateways.web_search_gateway import WebSearchHit
from app.modules.attachments import content_types, source_text
from app.modules.web_search.source_quality import is_error_page

logger = logging.getLogger(__name__)

_MAX_HTML = 2_000_000
_MAX_URL = 2048
_WEB = {"text/html", "application/xhtml+xml"}
_GENERIC = {"", "application/octet-stream", "binary/octet-stream"}
_SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "nav", "footer"}
_HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}", re.I)


@dataclass(frozen=True)
class Reading:
    hit: WebSearchHit | None = None
    reason: str = ""


def public_host(url: str) -> str:
    """First-pass syntax check. DNS validation and pinning still apply on every hop."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").encode("idna").decode("ascii")
        if (
            parts.scheme not in {"https", "http"}
            or parts.username is not None
            or parts.port not in (None, 80, 443)
            or len(url) > _MAX_URL
            or "\\" in url
            or not _HOST.fullmatch(host)
            or any(c.isspace() or ord(c) < 32 for c in url)
        ):
            return ""
        return host
    except (UnicodeError, ValueError):
        return ""


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title: list[str] = []
        self.words: list[str] = []
        self.in_title = False
        self.skip: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self.skip.append(tag)
        elif tag == "title":
            self.in_title = True
        elif tag in {"p", "br", "li", "tr", "h1", "h2", "h3", "div", "section"}:
            self.words.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.skip and tag == self.skip[-1]:
            self.skip.pop()
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if not self.skip and data.strip():
            (self.title if self.in_title else self.words).append(" ".join(data.split()))


def _html(data: bytes, question: str, limit: int) -> tuple[str, str]:
    parser = _Page()
    parser.feed(data[:_MAX_HTML].decode("utf-8", errors="replace"))
    parser.close()
    body = "\n".join(line.strip() for line in " ".join(parser.words).splitlines() if line.strip())
    return " ".join(parser.title)[:160], source_text.focus_text(body, question, limit)


def parse_source(url: str, mime: str, data: bytes, question: str, limit: int) -> Reading:
    """In a document worker. No embedded URLs, scripts or external resources are loaded."""
    mime = content_types.normalize_content_type(mime)
    path = unquote(urlsplit(url).path)
    title = path.rstrip("/").rsplit("/", 1)[-1][:160] or public_host(url)
    if mime in _GENERIC:
        mime = content_types.detect_document_type(data)
    if mime in {"application/xml", "application/ld+json", "application/javascript"} or (
        mime.startswith("text/") and mime not in _WEB
    ):
        mime = "text/plain"
    if mime in _WEB:
        if b"\x00" in data or data.startswith((b"%PDF", b"PK\x03\x04")):
            return Reading(reason="The response is not a readable web page.")
        name, body = _html(data, question, limit)
        title = name or title
    elif mime in content_types.EXTRACTABLE_CONTENT_TYPES and content_types.bytes_match_claimed(
        mime, data
    ):
        parsed = source_text.read_document(mime, data, question, limit)
        body = parsed.text if parsed else ""
        if parsed and parsed.unread_pages and body:
            body = "Some pages may need OCR. Only use the readable excerpts.\n" + body
    else:
        return Reading(
            reason="Unsupported format or mismatched file contents. Ask for a supported upload."
        )
    if not body.strip():
        return Reading(
            reason="No readable text. Ask for a file upload for scans or a copy of the page."
        )
    hit = WebSearchHit(title=title, url=url, snippet=body, provider="direct")
    if mime in _WEB and is_error_page(hit):
        return Reading(reason="The website returned an access or error page.")
    return Reading(hit)


async def read_source(url: str, question: str, limit: int) -> Reading:
    if not public_host(url):
        return Reading(reason="This is not a supported public web address.")
    try:
        async with safe_fetch.fetch_client(httpx.Timeout(6)) as client:
            response = await safe_fetch.fetch_safely(
                client,
                url,
                deadline_seconds=9,
                headers={"User-Agent": "RaylemReader/1.0", "Accept-Encoding": "identity"},
                max_body_bytes=MAX_ATTACHMENT_SIZE + 1,
            )
            response.raise_for_status()
        if len(response.content) > MAX_ATTACHMENT_SIZE or response.status_code == 206:
            return Reading(
                reason="File too large or only partly downloaded. Ask for a smaller excerpt."
            )
        return await run_document(
            parse_source,
            url,
            response.headers.get("content-type", ""),
            response.content,
            question,
            limit,
            timeout=8,
        )
    except httpx.HTTPStatusError as exc:
        return Reading(reason=f"Server returned HTTP {exc.response.status_code}.")
    except (TimeoutError, httpx.TimeoutException):
        return Reading(reason="The public source timed out.")
    except (ValueError, httpx.HTTPError):
        return Reading(reason="Address blocked or unavailable.")
    except Exception as exc:
        # Never log URLs, queries or document payloads.
        logger.warning("Public source read failed (%s)", type(exc).__name__)
        return Reading(reason="The page or file could not be parsed.")
