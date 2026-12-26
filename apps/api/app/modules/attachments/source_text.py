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

# A place in a file, by its number: "chapter 3", "pp. 3-5"; never the P1 and P2 of a gas law.
_PLACE = re.compile(
    r"\b(?P<word>chapter|unit|section|lesson|part|page|pp?\.)(?P<many>s?)\s*#?\s*"
    r"(?P<number>\d{1,5}(?:\.\d{1,3})?)(?!\w)",
    re.I,
)
# What may follow it: another number of the list, or the end of a range.
_NEXT = re.compile(
    r"\s*(?:(?P<range>[-\u2013\u2014]|\b(?:to|through)\b)|,\s*and\b|,|&|\b(?:and|or|vs)\b\.?)\s*"
    r"(?P<number>\d{1,5}(?:\.\d{1,3})?)(?!\w)",
    re.I,
)
# What a number counts is a plural, at most one word on ("5 questions", "5 bullet points"),
# never the words after a list ("page 3 and 54 of it", "side by side", "briefly").
_NOUN = re.compile(
    r"\s+(?:(?!(?:of|in|from|for|on|at|to|and|or|with|by|as|into|please|only)\b)[^\W\d_]+\s+)?"
    r"(?!(?:as|is|was|vs|this|its|has|does|thus|perhaps|always|besides)\b)[^\W\d_]{2,}(?<!s)s\b",
    re.I,
)
_PAGES = frozenset({"page", "p.", "pp."})
_MAX_SECTIONS = 6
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
# The most of one page before other pages are looked at, and the least of a page asked for.
_PIECE = 2400
_LEAST = 300
_NOT_HERE = "Do not claim facts from parts that are not here."
_GAP = "\n...\n"
_CUT = " [the rest of this page was left out]"
# Opening a drawn page to see if it is a scan is slow: 300 slides ran past the time a file has.
_MAX_INSPECTED = 25


def asks_for_location(question: str) -> bool:
    return _PLACE.search(question) is not None


def _places(question: str) -> list[tuple[str, str, str]]:
    """Every place named, as its word and the first and last of its numbers: "chapters 1, 3-5"
    is 1 to 1, then 3 to 5."""
    found: list[tuple[str, str, str]] = []
    for place in _PLACE.finditer(question):
        word = place["word"].casefold()
        several = bool(place["many"]) or word == "pp."
        first = last = place["number"]
        at = place.end()
        while (more := _NEXT.match(question, at)) is not None:
            reaches = more["range"] and (more["range"].isalpha() or not re.search(r"\s", more[0]))
            counts = _NOUN.match(question, more.end()) and not _NEXT.match(question, more.end())
            if counts and not several and not reaches:
                break  # "chapter 3 and 5 questions": the 5 counts the questions.
            if more["range"]:
                last = more["number"]
            else:
                found.append((word, first, last))
                first = last = more["number"]
            at = more.end()
        found.append((word, first, last))
    return found


def _span(first: str, last: str) -> range:
    """The whole numbers from one to the other, whichever is written first."""
    ends = sorted((int(first.split(".")[0]), int(last.split(".")[0])))
    return range(ends[0], ends[1] + 1)


def _pages_asked(question: str) -> list[range]:
    """Every page or range of pages named ("compare page 1 with page 2")."""
    return [_span(first, last) for word, first, last in _places(question) if word in _PAGES]


def _sections_asked(question: str) -> list[tuple[str, str]]:
    """Every chapter named, as its word and its number ("compare chapter 1 with chapter 3",
    "chapters 1-3"), the first few."""
    sections: dict[tuple[str, str], None] = {}
    for word, first, last in _places(question):
        if word in _PAGES:
            continue
        # Section 1.2 to 1.4 names only its ends: how many lie between is not known.
        whole = "." not in first + last
        between = map(str, _span(first, last)[:_MAX_SECTIONS]) if whole else (first, last)
        sections.update(dict.fromkeys((word, number) for number in between))
    return list(sections)[:_MAX_SECTIONS]


def _rank(parts: dict[int, str], question: str, *, pdf: bool) -> list[int]:
    """Physical pages first when named, else chapter headings, contents and relevant text;
    with several chapters named, the best page of each in turn, so one never fills the excerpt.
    Only a PDF's parts are pages: part 10 of a Word file is not its page 10."""
    terms = set(_WORD.findall(question[:2000].casefold())) - _STOP
    terms = set(sorted(terms)[:32])
    asked = _pages_asked(question) if pdf else []
    base = {
        index: len(terms.intersection(_WORD.findall(text.casefold())))
        + (1000 if any(index in pages for pages in asked) else 0)
        for index, text in parts.items()
    }
    ranked = [
        _ranked_for(section, parts, base, spread=not asked) for section in _sections_asked(question)
    ] or [sorted(parts, key=lambda i: -base[i])]
    return list(dict.fromkeys(index for turn in zip(*ranked, strict=True) for index in turn))


def _ranked_for(
    section: tuple[str, str], parts: dict[int, str], base: dict[int, int], *, spread: bool
) -> list[int]:
    """The pages by how much they look like this chapter's, over what they say anyway."""
    word, written = section
    number = re.escape(written)
    # A book's chapters may be called units; its lessons and sections are parts of one.
    names = "chapter|unit" if word in {"chapter", "unit"} else word
    heading = re.compile(rf"(?m)^[ \t]*(?:{names})\s*{number}(?!\.\d)\b", re.I)
    suffix = r"(?:\.\d+)*" if "." in written else r"(?:\.\d+)+"
    sub = re.compile(rf"(?m)^[ \t]*{number}{suffix}\.?[ \t]+[^\d\s]")
    running = re.compile(rf"\b{number} (?=[A-Z])")
    scores = dict(base)
    for index, text in parts.items():
        if heading.search(text):
            scores[index] += 100
        if sub.search(text):
            scores[index] += 50
        if running.search(text[:100]):
            scores[index] += 5
            if re.search(r"(?i)\b(summary|review questions)\b", text):
                scores[index] += 24
    # Preserve a little surrounding context when the heading is on a divider page.
    for index, score in list(scores.items()):
        if score >= 24 and index + 1 in scores and spread:
            scores[index + 1] += 15
    return sorted(parts, key=lambda i: -scores[i])


def _picked(parts: dict[int, str], question: str, limit: int, *, pdf: bool) -> dict[int, str]:
    """The pages that fit, best first. A page too long to send whole says where it was cut."""
    ranked = _rank(parts, question, pdf=pdf)
    whole = {i: (f"[PDF page {i}] " if pdf else "") + parts[i] for i in ranked}
    if pdf and sum(len(text) + 10 for text in whole.values()) <= limit:
        return whole
    cap = _PIECE
    asked = _pages_asked(question) if pdf else []
    if asked and all(any(i in pages for pages in asked) for i in parts):
        # Every page here was asked for, so each has its share before one has more.
        cap = min(cap, max(_LEAST, limit // len(parts) - 5))
    elif sections := _sections_asked(question):
        # The best page of each chapter named is ranked first: every chapter has its share, and
        # so has the contents page, the best for them all.
        cap = min(cap, max(_LEAST, limit // (len(sections) + (len(sections) > 1)) - 5))
    sizes: dict[int, int] = {}
    left = limit
    for index in ranked:
        if left < 80:
            break
        sizes[index] = min(len(whole[index]), cap, left)
        left -= sizes[index] + 5
    # What the shorter pages left goes to the ones that were cut.
    while (cut := [i for i in sizes if sizes[i] < len(whole[i])]) and left >= len(cut):
        more = left // len(cut)
        for index in cut:
            extra = min(more, len(whole[index]) - sizes[index])
            sizes[index] += extra
            left -= extra
    return {
        i: _clipped(whole[i], size - len(_CUT)) + _CUT
        if pdf and size < len(whole[i])
        else _clipped(whole[i], size)
        for i, size in sizes.items()
    }


def select_text(parts: dict[int, str], question: str, limit: int, *, pdf: bool) -> str:
    return _joined(_picked(parts, question, limit, pdf=pdf), parts, pdf=pdf)


def _joined(picked: dict[int, str], parts: dict[int, str], *, pdf: bool) -> str:
    """In the file's order, with a gap only where something was left out."""
    text = ""
    before = None
    for index in sorted(picked):
        if before is not None:
            follows = index == before + 1 and picked[before].endswith(parts[before])
            text += ("\n" if pdf else "") if follows else _GAP
        text += picked[index]
        before = index
    return text


def _clipped(text: str, size: int) -> str:
    """At most this much, ending between words, or between the fields of a line of data with
    no space in it: half of "847" is another number."""
    if len(text) <= size:
        return text
    for marks in (" \n", ",;\t|"):
        at = max(text.rfind(mark, 0, size + 1) for mark in marks)
        if at > 0:
            return text[:at]
    return text[:size]


def _chunks(text: str) -> dict[int, str]:
    """The text in order, cut between words; put together again it is the same text."""
    parts: dict[int, str] = {}
    at = 0
    while at < len(text):
        piece = _clipped(text[at : at + _CHUNK + 1], _CHUNK)
        parts[len(parts) + 1] = piece
        at += len(piece)
    return parts


def _outside(pages: range, total: int) -> str:
    """The pages named that the file does not have ("page 65", "pages 61\u201365"), or nothing."""
    if pages.start < 1:
        return f"page {pages.start}"
    first, last = max(pages.start, total + 1), pages[-1]
    if first > last:
        return ""
    return f"page {first}" if first == last else f"pages {first}\u2013{last}"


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
    return select_text(_chunks(text), question, limit, pdf=False)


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
        absent = [gone for pages in asked if (gone := _outside(pages, total))]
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
    missing = "".join(f"It has no {gone}. " for gone in absent)
    picked = _picked(pages, question, limit - 120, pdf=True)
    if len(picked) < len(pages):
        # A scan far from the pages picked is no gap in what the reply is given.
        short = {n: body for n, body in short.items() if min(picked) <= n <= max(picked)}
    blank = [n for n, body in short.items() if not body]
    inspected = [n for n in picked if n in short][:_MAX_INSPECTED] + blank[:_MAX_INSPECTED]
    scans = scanned_pages(data, short, inspected)
    # Said when part of the file was not looked at: the reply cannot speak for the rest.
    looked = "" if len(looked_at) == total else f" Only pages {_spans(looked_at)} were read."
    if no_room := [n for n in named if n in pages and n not in picked]:
        looked += f" There was no room for pages {_spans(no_room)}: say so."
    if named and not picked:
        # Only these pages were looked at: they say nothing of the rest of the file.
        looked += f" No text was found on page{'s' if len(named) > 1 else ''} {_spans(named)}."
    unseen = {*unread, *scans}
    note = (
        f"{missing}Selected excerpts from a {total}-page PDF (physical pages).{looked} {_NOT_HERE}"
    )
    return ExtractedText(
        text=_joined(picked, pages, pdf=True),
        note=note if picked or named else "",
        total_pages=total,
        # A caption over a scan is text on a page that was not read.
        pages_read=len(pages.keys() - unseen),
        unread_pages=tuple(sorted(unseen)),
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
    searched = f" (its first {MAX_INDEX_EXTRACT_CHARS} characters)" if parsed.char_capped else ""
    note = f"Selected excerpts from a longer file{searched}, with no page numbers. {_NOT_HERE}"
    text = focus_text(parsed.text, question, limit - len(note))
    return ExtractedText(text=text, note=note, format_capped=True)
