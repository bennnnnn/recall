"""Question-directed excerpts. Run inside a document worker, never on the event loop."""

from __future__ import annotations

import logging
import re
from contextlib import closing

from app.modules.attachments.text_extract import (
    MAX_INDEX_EXTRACT_CHARS,
    OCR_CHECK_CHARS,
    PDF_INDEX_MAX_PAGES,
    ExtractedText,
    extract_text_details,
    scanned_pages,
)

logger = logging.getLogger(__name__)

_SECTION = re.compile(
    r"\b(chapter|unit|section|lesson|part)\s*#?\s*(\d{1,4}(?:\.\d{1,3})?)\b", re.I
)
# "page 12", "pp. 3-5"; never the P1 and P2 of a gas law.
_PAGE = re.compile(
    r"\b(?:pages?\s*#?|pp?\.)\s*(\d{1,5})"
    r"(?:(?:\s*[-\u2013\u2014]\s*|\s+(?:to|through|and)\s+)(\d{1,5}))?\b",
    re.I,
)
_WORD = re.compile(r"\w{3,}", re.UNICODE)
_STOP = frozenset(
    (
        "the and are what this that from summarize read explain about does for book pdf "
        "chapter unit page pages"
    ).split()
)
# Bound total work independently of how much fits into a model call.
_SCAN_CHARS = 900_000
_CHUNK = 1500


def asks_for_location(question: str) -> bool:
    return bool(_SECTION.search(question) or _PAGE.search(question))


def _pages_asked(question: str) -> list[range]:
    """Every page or range of pages named ("compare page 1 with page 2")."""
    return [
        range(int(m[1]), max(int(m[1]), int(m[2] or m[1])) + 1) for m in _PAGE.finditer(question)
    ]


def _rank(parts: dict[int, str], question: str) -> list[int]:
    """Physical pages first when named, else chapter headings, contents and relevant text."""
    terms = set(_WORD.findall(question[:2000].casefold())) - _STOP
    terms = set(sorted(terms)[:32])
    scores: dict[int, int] = {}
    asked = _pages_asked(question)
    section = _SECTION.search(question)
    if section:
        number = re.escape(section[2])
        # A book's chapters may be called units; its lessons and sections are parts of one.
        word = section[1].casefold()
        names = "chapter|unit" if word in {"chapter", "unit"} else word
        heading = re.compile(rf"(?m)^[ \t]*(?:{names})\s*{number}(?!\.\d)\b", re.I)
        suffix = r"(?:\.\d+)*" if "." in number else r"(?:\.\d+)+"
        sub = re.compile(rf"(?m)^[ \t]*{number}{suffix}\.?[ \t]+[^\d\s]")
        running = re.compile(rf"\b{number} (?=[A-Z])")
    for index, text in parts.items():
        score = len(terms.intersection(_WORD.findall(text.casefold())))
        if any(index in pages for pages in asked):
            score += 1000
        if section:
            if heading.search(text):
                score += 100
            if sub.search(text):
                score += 50
            if running.search(text[:100]):
                score += 5
                if re.search(r"(?i)\b(summary|review questions)\b", text):
                    score += 24
        scores[index] = score
    # Preserve a little surrounding context when the heading is on a divider page.
    for index, score in list(scores.items()):
        if score >= 24 and index + 1 in scores and not asked and section:
            scores[index + 1] += 15
    return sorted(parts, key=lambda i: -scores[i])


def select_text(parts: dict[int, str], question: str, limit: int, *, pdf: bool) -> str:
    if pdf and sum(len(text) + 25 for text in parts.values()) <= limit:
        return "\n...\n".join(f"[PDF page {n}] {parts[n]}" for n in sorted(parts))
    chosen: dict[int, str] = {}
    remaining = limit
    for index in _rank(parts, question):
        if remaining < 80:
            break
        label = f"[PDF page {index}] " if pdf else ""
        cap = remaining if len(parts) == 1 else min(remaining, 2400)
        piece = (label + parts[index])[:cap]
        chosen[index] = piece
        remaining -= len(piece) + 5
    return "\n...\n".join(chosen[i] for i in sorted(chosen))


def _spans(numbers: list[int]) -> str:
    """The pages as runs: 1 to 3, then 7."""
    runs: list[list[int]] = []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}\u2013{b}" for a, b in runs)


def focus_text(text: str, question: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    parts = {i + 1: text[j : j + _CHUNK] for i, j in enumerate(range(0, len(text), _CHUNK))}
    return select_text(parts, question, limit, pdf=False)


def _pdf(data: bytes, question: str, limit: int) -> ExtractedText:
    import pypdfium2 as pdfium

    pages: dict[int, str] = {}
    unread: list[int] = []
    short: dict[int, str] = {}
    used = 0
    looked_at: list[int] = []
    with pdfium.PdfDocument(data) as doc:
        total = len(doc)
        asked = _pages_asked(question)
        # "page 999" of a short file: the file is read, and the reply is told it has no such page.
        absent = [pages.start for pages in asked if not 1 <= pages.start <= total]
        named = sorted({n for pages in asked for n in pages[: total + 1] if 1 <= n <= total})
        chosen = named or range(1, total + 1)
        for number in chosen[:PDF_INDEX_MAX_PAGES]:
            if used >= _SCAN_CHARS:
                break
            looked_at.append(number)
            try:
                with closing(doc[number - 1]) as page, closing(page.get_textpage()) as layer:
                    raw = layer.get_text_bounded()[: _SCAN_CHARS - used]
            except (pdfium.PdfiumError, ValueError):
                unread.append(number)
                continue
            used += len(raw)
            body = re.sub(r"[ \t]+", " ", raw.replace("\r", "")).strip()
            if body:
                pages[number] = body
            if len(body) <= OCR_CHECK_CHARS:
                short[number] = body
    missing = "".join(f"It has no page {n}. " for n in absent)
    scans = scanned_pages(data, short)
    selected = select_text(pages, question, limit - 120, pdf=True)
    if not selected and asked and not scans and not unread:
        selected = f"Page {asked[0].start} has no text on it."
    # Said when part of the file was not looked at: the reply cannot speak for the rest.
    looked = "" if len(looked_at) == total else f" Only pages {_spans(looked_at)} were read."
    lead = f"{missing}Selected excerpts from a {total}-page PDF (physical pages).{looked}\n"
    return ExtractedText(
        text=lead + selected if selected else "",
        total_pages=total,
        pages_read=len(pages),
        unread_pages=tuple(sorted({*unread, *scans})),
        format_capped=True,
    )


def read_document(
    content_type: str, data: bytes, question: str, limit: int
) -> ExtractedText | None:
    """Read the text layer with real page boundaries, or use our guarded Office/text readers."""
    if content_type == "application/pdf":
        try:
            return _pdf(data, question, limit)
        except Exception as exc:
            logger.warning(
                "PDF page selection failed (%s), trying the upload parser", type(exc).__name__
            )
            # Preserve the normal reader's scanned/encrypted PDF handling.
            return extract_text_details(content_type, data, max_chars=limit)
    parsed = extract_text_details(content_type, data, max_chars=MAX_INDEX_EXTRACT_CHARS)
    if not parsed or len(parsed.text) <= limit:
        return parsed
    return ExtractedText(
        text="Selected excerpts:\n" + focus_text(parsed.text, question, limit), format_capped=True
    )
