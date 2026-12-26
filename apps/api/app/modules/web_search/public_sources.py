"""Read public sources with bounded, DNS-pinned requests and isolated document parsing."""

from __future__ import annotations

import codecs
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
from app.modules.web_search.source_quality import is_error_document

logger = logging.getLogger(__name__)

_MAX_HTML = 2_000_000
_MAX_URL = 2048
_WEB = {"text/html", "application/xhtml+xml"}
# An error comes as a web page, as JSON or as a line of text; a document is none of these.
_PLAIN = {"text/plain", "application/json"}
_ERROR = "The website returned an access or error page."
# Types that say only "a download", and a PDF's old name: the bytes tell what the file is.
_GENERIC = {
    "",
    "application/octet-stream",
    "binary/octet-stream",
    "application/download",
    "application/force-download",
    "application/x-download",
    "application/x-force-download",
    "application/x-pdf",
}
_SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "nav", "footer"}
_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "wbr",
}
_BLOCKS = frozenset(
    "address article aside blockquote br dd div dl dt figcaption h1 h2 h3 h4 h5 h6 header hr li "
    "main ol option p pre section table tr ul".split()
)
_MAX_DEPTH = 400
# "3" of 10<sup>3</sup>, but not "th" of 4<sup>th</sup> nor the "[2]" of a footnote.
_POWER = re.compile(r"\s*(?!(?:st|nd|rd|th)\b)[-+\u2212]?\w")
_CHARSET = re.compile(rb"""<meta[^>]{0,200}?charset\s*=\s*["']?([\w-]{2,40})""", re.I)
_HOST_LABEL = re.compile(r"[a-z0-9-]{1,63}", re.I)
_TOP_LABEL = re.compile(r"[a-z]{2,63}|xn--[a-z0-9-]{1,59}", re.I)
_SAID_CHARSET = re.compile(r"charset\s*=\s*[\"']?([\w-]{2,40})", re.I)


@dataclass(frozen=True)
class Reading:
    hit: WebSearchHit | None = None
    # Why there is no hit, or what the reply is told of the one there is (which pages were
    # read): never part of the page's own words, which the source chip shows.
    reason: str = ""


def _named(host: str) -> bool:
    """A name of two labels or more, the last no number. Label by label: one pattern over the
    whole host may run slowly on many ``-.`` in a row."""
    *labels, top = host.split(".")
    return (
        len(host) <= 253
        and bool(labels)
        and _TOP_LABEL.fullmatch(top) is not None
        and all(_HOST_LABEL.fullmatch(label) for label in labels)
    )


def public_host(url: str) -> str:
    """The host of an ordinary web address, else nothing: no other port, IP address or
    sign-in. Asked of the link and of each redirect; DNS validation and pinning still apply."""
    try:
        parts = urlsplit(url)
        host = safe_fetch.ascii_host(parts.hostname or "")
        if (
            parts.scheme not in {"https", "http"}
            or parts.username is not None
            or parts.port not in (None, 80, 443)
            or len(url) > _MAX_URL
            or "\\" in url
            or not _named(host)
            or any(c.isspace() or ord(c) < 32 for c in url)
        ):
            return ""
        return host
    except (UnicodeError, ValueError):
        return ""


# A page that does something when it is opened: a link to it is never followed, nor a redirect.
# (A redirect may carry a token: a file host sends its downloads to signed addresses.)
ACTS_WHEN_OPENED = (
    r"/(?:unsubscribe|logout|reset-password)(?:[/?#]|$)|"
    r"/(?:verify|confirm|activate)(?:\?|/(?=[a-z_-]*\d)[\w-]{16,})"
)
_ACTS = re.compile(ACTS_WHEN_OPENED, re.I)


def _may_open(hop: str) -> bool:
    return bool(public_host(hop)) and _ACTS.search(unquote(hop)) is None


# Stand for a space and an empty line of a page's code until the lines of its words are trimmed.
_KEPT_SPACE = "\ue000"
_KEPT_LINE = "\ue001"


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title: list[str] = []
        self.words: list[str] = []
        self.in_title = False
        # Every open tag, so a skipped one never closed ends with the element around it.
        self.open: list[str] = []
        self.skipping = 0
        # A <sup> opened, its first words not yet read.
        self.raised = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _VOID and (tag in _SKIP or len(self.open) < _MAX_DEPTH):
            self.open.append(tag)
            self.skipping += tag in _SKIP
        self.raised = self.raised or tag == "sup"
        if tag == "title":
            self.in_title = True
        else:
            self._space(tag)

    def _space(self, tag: str) -> None:
        if tag in _BLOCKS:
            self.words.append("\n")
        elif tag in {"td", "th", "img"}:
            self.words.append(" ")

    def handle_endtag(self, tag: str) -> None:
        self._space(tag)
        self.raised = self.raised and tag != "sup"
        if tag in self.open:
            while (closed := self.open.pop()) != tag:
                self.skipping -= closed in _SKIP
            self.skipping -= closed in _SKIP
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            if self.raised and data.strip():
                self.raised = False
                if _POWER.match(data):
                    data = f"^{data.strip()}"  # 10<sup>3</sup> is no 103.
            if "pre" in self.open:  # Code: its lines and their indents are what it says.
                code = data.replace("\r\n", "\n").expandtabs(4).replace(" ", _KEPT_SPACE)
                self.words.append(re.sub(r"\n(?=\n)", "\n" + _KEPT_LINE, code))
                return
            # As written: "0<span>.05</span>" is one number.
            (self.title if self.in_title else self.words).append(re.sub(r"\s+", " ", data))


def _decoded(data: bytes, mime: str) -> str:
    """The page in the encoding its header or its own ``<meta>`` declares, else UTF-8."""
    said = _SAID_CHARSET.search(mime)
    found = _CHARSET.search(data[:4096])
    for name in (said[1] if said else "", found[1].decode("ascii", "ignore") if found else ""):
        try:
            # A real UTF-16 page is full of NUL bytes, and was refused: the label is wrong.
            if name and not codecs.lookup(name).name.startswith(("utf-16", "utf-32")):
                return data.decode(name, errors="replace")
        except (LookupError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


def _as_utf8(data: bytes, mime: str) -> bytes:
    """A text file in the encoding its header declares, as UTF-8. One that is not in it stays
    as it came, and is refused if it is no UTF-8 either."""
    said = _SAID_CHARSET.search(mime)
    try:
        return data.decode(said[1]).encode() if said else data
    except (LookupError, UnicodeError):
        return data


def _html(text: str) -> tuple[str, str]:
    """The page's title and all its text."""
    parser = _Page()
    parser.feed(text)
    parser.close()
    body = "\n".join(line.strip() for line in "".join(parser.words).splitlines() if line.strip())
    return "".join(parser.title).strip()[:160], body.replace(_KEPT_SPACE, " ").replace(
        _KEPT_LINE, ""
    )


def parse_source(url: str, mime: str, data: bytes, question: str, limit: int) -> Reading:
    """In a document worker. No embedded URLs, scripts or external resources are loaded."""
    declared = mime
    mime = content_types.normalize_content_type(mime)
    path = unquote(urlsplit(url).path)
    note = ""
    title = path.rstrip("/").rsplit("/", 1)[-1][:160] or public_host(url)
    if mime in _GENERIC:
        mime = content_types.detect_document_type(data)
    if mime in {"application/xml", "application/ld+json", "application/javascript"} or (
        mime.startswith("text/") and mime not in _WEB
    ):
        mime = "text/plain"
    if mime in _PLAIN:
        data = _as_utf8(data, declared)
    if mime in _WEB:
        if b"\x00" in data or data.startswith((b"%PDF", b"PK\x03\x04")):
            return Reading(reason="The response is not a readable web page.")
        name, whole = _html(_decoded(data[:_MAX_HTML], declared))
        if is_error_document(name, whole):
            return Reading(reason=_ERROR)
        title = name or title
        body = source_text.focus_text(whole, question, limit)
    elif mime in content_types.EXTRACTABLE_CONTENT_TYPES and content_types.bytes_match_claimed(
        mime, data
    ):
        # The file itself is judged, before an excerpt cuts it and a note is put above it.
        if mime in _PLAIN and is_error_document("", data.decode("utf-8", errors="replace")):
            return Reading(reason=_ERROR)
        parsed = source_text.read_document(mime, data, question, limit)
        body = parsed.text if parsed else ""
        if parsed and parsed.unread_pages and not parsed.pages_read:
            body = ""  # Only scans: what the reader says about them is no source.
        note = parsed.note if parsed else ""
        if parsed and parsed.unread_pages:
            note = f"Some pages may need OCR. Only use the readable excerpts. {note}"
    else:
        return Reading(
            reason="Unsupported format or mismatched file contents. Ask for a supported upload."
        )
    if not body.strip():
        return Reading(
            reason="No readable text. Ask for a file upload for scans or a copy of the page."
        )
    return Reading(WebSearchHit(title=title, url=url, snippet=body, provider="direct"), note)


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
                allows=_may_open,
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
