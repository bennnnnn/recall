"""A document's text, parsed: what a document worker runs (core/document_executor.py).

Sync and CPU-bound (pypdf, python-docx, the office readers). Split from ``content`` so a
worker imports only the parsers, not the database or storage stack.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from typing import Any

from app.modules.attachments.content_types import (
    _DOCX_CONTENT_TYPE,
    _OFFICE_MARKERS,
    _TEXTISH_TYPES,
    _docx_zip_bomb,
    _office_content_type,
)
from app.modules.attachments.office_text import extract_office_text

logger = logging.getLogger(__name__)

# Inline excerpt cap — keeps the user-message attachment excerpt small so it
# doesn't bloat the prompt with a full document dump.
MAX_EXTRACT_CHARS = 12_000


# Indexing cap — the background indexing path chunks the whole document for
# pgvector RAG, so it can extract far more than the inline excerpt. Capped to
# avoid runaway memory on adversarially large text payloads.
MAX_INDEX_EXTRACT_CHARS = 200_000


# Inline excerpts stay small; background indexing can read later PDF pages.
PDF_EXTRACT_MAX_PAGES = 25


PDF_INDEX_MAX_PAGES = 500


@dataclass(frozen=True)
class ExtractedText:
    text: str
    char_capped: bool = False
    page_capped: bool = False
    format_capped: bool = False
    via_ocr: bool = False
    total_pages: int = 0
    pages_read: int = 0
    unread_pages: tuple[int, ...] = ()
    # Only needed between text extraction and selective OCR. Never split on
    # "[page N]" in untrusted document content to recover page boundaries.
    pdf_pages: tuple[tuple[int, str], ...] = ()
    # A terminal render failure can be reused without billing a vision call.
    render_failed: bool = False
    # What the reply is told about the excerpt (which pages, what is missing): never the
    # document's own words, so it is no part of the text a source chip or an index keeps.
    note: str = ""


def pdf_excerpt(
    pages: dict[int, str],
    unread: set[int],
    total: int,
    limit: int,
    *,
    page_capped: bool,
    char_capped: bool = False,
    via_ocr: bool = False,
) -> ExtractedText:
    parts: list[str] = []
    size = count = 0
    for number, text in sorted(pages.items()):
        if not text:
            # A successfully transcribed blank contributes coverage but no prompt text.
            count += int(number not in unread)
            continue
        line = f"[page {number}] {text}"
        size += len(line) + (2 if parts else 0)
        parts.append(line)
        if size > limit:
            char_capped = True
            break
        if number not in unread:
            count += 1
    return ExtractedText(
        text="\n\n".join(parts)[:limit],
        char_capped=char_capped,
        page_capped=page_capped,
        via_ocr=via_ocr,
        total_pages=total,
        pages_read=count,
        unread_pages=tuple(sorted(unread)),
        pdf_pages=tuple(pages.items()) if unread and not via_ocr else (),
    )


def _needs_ocr(page: Any, text: str, drawn: bool) -> bool:
    """``drawn``: the page shows something to read (``_draws_a_page``), checked once by the
    caller for every page with little text."""
    if not text or _PAGE_NUMBER.fullmatch(text):
        # No words, or only its number: a scan, or a blank page (a typed PDF's page break)
        # that needs no OCR slot nor a turn's scan wait (review of #3191).
        return drawn
    # A short caption over a scan is not a text layer. Inspect references
    # without decoding images. Repeated margins are handled after the pass.
    if len(text) > OCR_CHECK_CHARS:
        return False
    return _drawn_image_pixels(page) >= _SCAN_PIXELS


# A page with no more text than this may be a scan with a caption or a running header.
SHORT_PAGE_CHARS = 100
# A page with more text than this is never taken for a scan.
OCR_CHECK_CHARS = 160

_PAGE_NUMBER = re.compile(r"(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?", re.I)

# A page's drawing instructions past this hold more than a rule line or a footer: text drawn as
# outlines, or an image written inline, which only OCR reads.
_DRAWN_CONTENT_BYTES = 4096


def _draws_a_page(page: Any, *, no_words: bool = False) -> bool:
    """Whether a page with no text layer shows anything to read: a scan-sized image, or
    drawing instructions longer than a blank page's."""
    # With no text layer even a low-resolution image can be the entire worksheet.
    # Retain the logo threshold for covers that already have words.
    if _drawn_image_pixels(page) >= (1 if no_words else _SCAN_PIXELS):
        return True
    contents = page.get_contents()
    if contents is None:
        return False
    if len(contents.get_data()) >= _DRAWN_CONTENT_BYTES:
        return True
    # Short outlines can paint whole letters with just a handful of operators.
    # Ignore transforms, path construction and unpainted clipping rectangles.
    paint = {b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"Do", b"sh", b"INLINE IMAGE"}
    # A short painted body can sit under a selectable "- Page N -" header.
    # On pages with words this only nominates a candidate for the repeated-margin check.
    return any(op in paint for _, op in contents.operations)


# A page scan at 100 dpi is about 850 x 1100 pixels; a logo or an icon beside a typed cover or
# divider page is far smaller, and that page needs no OCR slot (review of #3191). Summed: some
# scanners store a page as strips of image.
_SCAN_PIXELS = 500_000


def _drawn_image_pixels(page: Any) -> int:
    """The pixels of the images the page draws. A page's resources may list images it never
    draws. Count invoked resources and images embedded directly in the stream."""
    return _image_pixels(page.get("/Resources"), page.get_contents(), page.pdf)


def _image_pixels(resources: Any, contents: Any, pdf: Any, depth: int = 0) -> int:
    """The pixels of the images ``contents`` draws from these resources, directly or inside a
    form XObject it draws (a few levels deep). References only: no image is decoded."""
    if contents is None or depth > 2:
        return 0
    total = 0
    drawn = set()
    for operands, op in contents.operations:
        if op == b"Do" and operands:
            drawn.add(operands[0])
        elif op == b"INLINE IMAGE":
            # BI ... EI has no XObject. Both abbreviated and full keys are legal.
            settings = operands["settings"]
            width = int(settings.get("/W", settings.get("/Width", 0)))
            height = int(settings.get("/H", settings.get("/Height", 0)))
            total += max(0, width) * max(0, height)
    objects = resources.get_object().get("/XObject") if resources else None
    if not objects:
        return total
    objects = objects.get_object()
    for name in drawn:
        ref = objects.get(name)
        if ref is None:
            continue
        obj = ref.get_object()
        kind = obj.get("/Subtype")
        if kind == "/Image":
            try:
                total += int(obj["/Width"]) * int(obj["/Height"])
            except (KeyError, TypeError, ValueError):
                continue
        elif kind == "/Form":
            from pypdf.generic import ContentStream

            form = ContentStream(obj, pdf)
            total += _image_pixels(obj.get("/Resources"), form, pdf, depth + 1)
    return total


def _is_scan(page: Any, text: str) -> tuple[bool, bool]:
    """Whether a page needs OCR, and whether it draws anything. Only a page with little text
    may be a scan: a long one is never inspected."""
    drawn = len(text) <= SHORT_PAGE_CHARS and _draws_a_page(
        page, no_words=not text or bool(_PAGE_NUMBER.fullmatch(text))
    )
    return _needs_ocr(page, text, drawn), drawn


def scanned_pages(data: bytes, texts: dict[int, str], inspected: list[int]) -> set[int]:
    """Which of these pages with little text, by number, are scans and not blank or dividers.
    Only the ``inspected`` ones are opened; any other is judged by one with the same words."""
    from pypdf import PdfReader

    if not inspected:
        return set()
    reader = PdfReader(io.BytesIO(data))
    found: set[int] = set()
    margins: dict[str, list[int]] = {}
    for number in inspected:
        text = texts[number]
        try:
            scan, drawn = _is_scan(reader.pages[number - 1], text)
            if scan:
                found.add(number)
            elif text and drawn:
                margins.setdefault(_margin(text), []).append(number)
        except Exception:
            logger.warning("Could not inspect PDF page %s", number, exc_info=True)
            found.add(number)
    found |= _only_margins(margins)
    alike = {_margin(texts[number]) for number in found}
    rest = texts.keys() - set(inspected)
    return found | {number for number in rest if _margin(texts[number]) in alike}


def _margin(text: str) -> str:
    return re.sub(r"\d+", "#", text)


def _only_margins(margins: dict[str, list[int]]) -> set[int]:
    """Pages whose only text is a "- Page 3 -" three or more of them repeat: the body is drawn."""
    return {
        number
        for header, numbers in margins.items()
        if "#" in header and len(numbers) >= 3 and re.search(r"\bpage\s*#", header, re.I)
        for number in numbers
    }


def _pdf_text(data: bytes, limit: int) -> ExtractedText:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    cap = PDF_INDEX_MAX_PAGES if limit > MAX_EXTRACT_CHARS else PDF_EXTRACT_MAX_PAGES
    total = len(reader.pages)
    pages: dict[int, str] = {}
    unread: set[int] = set()
    margins: dict[str, list[int]] = {}
    has_text = False
    size = 0
    for number, page in enumerate(reader.pages[:cap], 1):
        try:
            raw = page.extract_text()
            text = raw.replace("\x00", "").strip()
        except Exception:
            logger.warning("Could not read PDF page %s", number, exc_info=True)
            unread.add(number)
            continue
        try:
            scan, drawn = _is_scan(page, text)
            if (not text and "\x00" in raw) or scan:
                unread.add(number)
        except Exception:
            # Its resources are malformed: OCR may read it, and the text read stays (review
            # of #3191: it was dropped with them).
            logger.warning("Could not inspect PDF page %s", number, exc_info=True)
            unread.add(number)
            drawn = True
        if not text and number not in unread:
            pages[number] = ""
        if text:
            if len(text) <= SHORT_PAGE_CHARS and drawn:
                margins.setdefault(_margin(text), []).append(number)
            pages[number] = text[:limit]
            size += len(text) + len(f"[page {number}] ") + (2 if has_text else 0)
            has_text = True
            if size > limit:
                break
    unread |= _only_margins(margins)
    return pdf_excerpt(pages, unread, total, limit, page_capped=total > cap)


def _docx_blocks(document: Any) -> list[str]:
    from docx.text.paragraph import Paragraph

    blocks: list[str] = []
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            if text := item.text.strip():
                blocks.append(text)
            continue
        rows: list[str] = []
        for row in item.rows:
            cells = [cell.text.strip().replace("|", "\\|") for cell in row.cells]
            if any(cells):
                if not rows:
                    columns = len(cells)
                rows.append("| " + " | ".join(cells) + " |")
        if rows:
            rows.insert(1, "| " + " | ".join("---" for _ in range(columns)) + " |")
            blocks.append("\n".join(rows))
    return blocks


def extract_text_details(
    content_type: str,
    data: bytes,
    *,
    max_chars: int = MAX_EXTRACT_CHARS,
) -> ExtractedText | None:
    """Sync, CPU-bound parsing with truncation flags for honest disclosure.

    Call via ``extract_text_details_async`` on any code path that isn't already
    off the event loop.
    """
    if content_type in _TEXTISH_TYPES:
        text = data.decode("utf-8", errors="replace").strip()
        if not text:
            return None
        return ExtractedText(text=text[:max_chars], char_capped=len(text) > max_chars)

    if content_type == "application/pdf":
        try:
            return _pdf_text(data, max_chars)
        except Exception:
            logger.warning(
                "PDF text extraction failed; the file has no text for search", exc_info=True
            )
            return None

    if content_type == _DOCX_CONTENT_TYPE:
        try:
            if _docx_zip_bomb(data):
                return None
            from docx import Document

            document = Document(io.BytesIO(data))
            parts = _docx_blocks(document)
            joined = "\n".join(parts).strip()
            if not joined:
                return None
            return ExtractedText(text=joined[:max_chars], char_capped=len(joined) > max_chars)
        except Exception:
            logger.warning(
                "DOCX text extraction failed; the file has no text for search", exc_info=True
            )
            return None

    if content_type in _OFFICE_MARKERS.values() and content_type != _DOCX_CONTENT_TYPE:
        if _office_content_type(data) != content_type:
            return None
        office_text = extract_office_text(content_type, data, max_chars=max_chars + 1)
        if office_text:
            body, format_capped = office_text
            return ExtractedText(
                text=body[:max_chars],
                char_capped=len(body) > max_chars,
                format_capped=format_capped,
            )

    # Legacy .doc (application/msword) and anything else: no parser. Handled
    # explicitly (not silently) by format_attachment_lines via
    # EXTRACTABLE_CONTENT_TYPES.
    return None


def extract_in_worker(content_type: str, data: bytes, max_chars: int) -> ExtractedText | None:
    """``extract_text_details`` with positional arguments, as a pool job takes them."""
    return extract_text_details(content_type, data, max_chars=max_chars)
