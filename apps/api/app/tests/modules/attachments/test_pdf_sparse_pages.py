"""Which pages of a PDF's text layer are no text: a page number, a short caption over a scan, or a
margin repeated on every page ("- Page 3 -"). Those pages go to OCR; the rest are read as typed."""

from __future__ import annotations

import io
from typing import Any

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NullObject,
    NumberObject,
)

from app.modules.attachments import source_text, text_extract
from app.modules.web_search import public_sources

_BODY = "The mitochondria is the powerhouse of the cell, " * 6  # A typed page: over 160 chars.


def _font() -> DictionaryObject:
    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )


def _image(width: int, height: int) -> DecodedStreamObject:
    """An image XObject, referenced only: nothing decodes it."""
    obj = DecodedStreamObject()
    obj.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(width),
            NameObject("/Height"): NumberObject(height),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    obj.set_data(b"\x00")
    return obj


def _xobject(kind: str) -> DecodedStreamObject:
    """A scanned page's image (1275 x 1650, 150 dpi), a small logo, or a form XObject wrapping
    the scan."""
    if kind == "/Image":
        return _image(1275, 1650)
    if kind == "small":
        return _image(640, 480)
    if kind == "logo":
        return _image(200, 80)
    if kind == "strip":
        return _image(1275, 330)  # One of five bands a scanner stores the page as.
    form = DecodedStreamObject()
    form.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject([NumberObject(0)] * 4),
            NameObject("/Resources"): DictionaryObject(
                {
                    NameObject("/XObject"): DictionaryObject(
                        {NameObject("/Scan"): _image(1275, 1650)}
                    )
                }
            ),
        }
    )
    form.set_data(b"q 600 0 0 800 0 0 cm /Scan Do Q")
    return form


def _pdf(*pages: tuple[str, str | None]) -> bytes:
    """One page per (text, XObject kind or None). "outlines" draws no XObject but a long path:
    text exported as outlines, which only OCR reads. "broken" names an XObject that is null.
    "unused" lists a scan-sized image in the page's resources and never draws it."""
    writer = PdfWriter()
    for text, kind in pages:
        page = writer.add_blank_page(width=600, height=800)
        resources = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): _font()})}
        )
        if kind == "broken":
            resources[NameObject("/XObject")] = NullObject()
        elif kind and kind not in {"outlines", "short", "clip"}:
            count = 5 if kind == "strip" else 1
            image = "/Image" if kind == "unused" else kind
            resources[NameObject("/XObject")] = DictionaryObject(
                {NameObject(f"/Im{n}"): writer._add_object(_xobject(image)) for n in range(count)}
            )
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        drawing = "0 0 m 100 100 l 50 20 l h f\n" * 300 if kind == "outlines" else ""
        if kind == "short":
            drawing = "10 10 m 10 30 l 10 20 m 20 20 l 20 10 m 20 30 l 30 10 m 30 30 l S\n"
        elif kind == "clip":
            drawing = "0 0 600 800 re W n\n"
        elif kind and kind not in {"outlines", "unused"}:
            drawing = "".join(
                f"q 600 0 0 160 0 {160 * n} cm /Im{n} Do Q\n"
                for n in range(5 if kind == "strip" else 1)
            )
        stream.set_data(f"{drawing}BT /F1 6 Tf 10 400 Td ({text}) Tj ET".encode())
        # As its own object: pdfium reads no text from a stream written inside the page.
        page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.mark.parametrize("kind", ["/Image", "/Form"])
def test_a_short_caption_over_a_scan_is_no_text_layer(kind: str) -> None:
    result = text_extract._pdf_text(_pdf(("Figure 2: the cell", kind), (_BODY, None)), 50_000)
    assert result.unread_pages == (1,)
    assert result.pages_read == 1


def test_low_resolution_image_only_page_needs_ocr_but_blank_page_does_not() -> None:
    result = text_extract._pdf_text(_pdf(("", "small"), ("", None)), 50_000)
    assert result.unread_pages == (1,)


def test_a_short_cover_with_a_logo_is_read_as_typed() -> None:
    """Review of #3191: a typed report's cover ("Annual report 2026" and its logo) took a
    scanned-document slot and held the turn for the scan wait."""
    result = text_extract._pdf_text(_pdf(("Annual report 2026", "logo"), (_BODY, None)), 50_000)
    assert result.unread_pages == ()


def test_a_short_caption_over_a_scan_stored_as_strips_is_no_text_layer() -> None:
    result = text_extract._pdf_text(_pdf(("Figure 2: the cell", "strip"), (_BODY, None)), 50_000)
    assert result.unread_pages == (1,)


@pytest.mark.parametrize("text", ["", "Slide 2"])
def test_an_image_the_page_lists_but_never_draws_needs_no_ocr(text: str) -> None:
    """Review of #3191: LibreOffice lists every image of the file in each page's resources, so a
    blank page or a short slide took an OCR page for a picture it never shows."""
    result = text_extract._pdf_text(_pdf((text, "unused"), (_BODY, None)), 50_000)
    assert result.unread_pages == ()


def test_a_short_page_with_no_picture_is_read_as_typed() -> None:
    result = text_extract._pdf_text(_pdf(("Chapter 2", None), (_BODY, None)), 50_000)
    assert result.unread_pages == ()


def test_a_long_page_over_a_picture_is_read_as_typed() -> None:
    result = text_extract._pdf_text(_pdf((_BODY, "/Image")), 50_000)
    assert result.unread_pages == ()


def test_a_page_number_margin_on_three_scans_marks_them_unread() -> None:
    result = text_extract._pdf_text(
        _pdf(
            ("- Page 1 -", "/Image"),
            ("- Page 2 -", "/Image"),
            ("- Page 3 -", "/Image"),
            (_BODY, None),
        ),
        50_000,
    )
    assert result.unread_pages == (1, 2, 3)


@pytest.mark.parametrize("kind", ["outlines", "short"])
def test_a_page_number_margin_over_drawn_pages_marks_them_unread(kind: str) -> None:
    """No scan image: each page's body is text drawn as outlines, which only OCR reads, under a
    "- Page N -" margin the text layer holds. Repeated on three pages, it is not their text."""
    data = _pdf(("- Page 1 -", kind), ("- Page 2 -", kind), ("- Page 3 -", kind), (_BODY, None))
    assert text_extract._pdf_text(data, 50_000).unread_pages == (1, 2, 3)
    # The reader a question naming a chapter or a page uses.
    read = source_text.read_document("application/pdf", data, "chapter 1", 4000)
    assert read is not None and read.unread_pages == (1, 2, 3)
    # Their margins were read, so it is the margin rule that says so.
    assert "- Page 1 -" in read.text and read.pages_read == 1


def test_only_some_drawn_pages_are_opened_and_the_rest_judged_by_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review of #3246: a 300-slide deck was opened page by page, past the time a file has."""
    opened: list[str] = []
    is_scan = text_extract._is_scan

    def counted(page: Any, text: str) -> tuple[bool, bool]:
        opened.append(text)
        return is_scan(page, text)

    monkeypatch.setattr(text_extract, "_is_scan", counted)
    slides = _pdf(*[(f"Slide about topic {n} and its parts", "outlines") for n in range(1, 61)])
    read = source_text.read_document("application/pdf", slides, "explain part 2", 12_000)
    assert read is not None and "[PDF page 60]" in read.text and len(opened) == 25
    scans = _pdf(*[("", "/Image")] * 60, (_BODY, None))
    opened.clear()
    read = source_text.read_document("application/pdf", scans, "explain part 2", 12_000)
    assert read is not None and read.unread_pages == tuple(range(1, 61)) and len(opened) == 25


@pytest.mark.parametrize("words", ["explain page 2", "explain pages 2 and 3"])
def test_a_link_to_scans_with_captions_is_no_source(words: str) -> None:
    """Review of #3246: the captions were taken for the pages, and the turn did not search."""
    scan = ("Figure 2: the cell", "/Image")
    data = _pdf((_BODY, None), scan, scan, (_BODY, None))
    url = "https://example.org/a.pdf"
    linked = public_sources.parse_source(url, "application/pdf", data, words, 4000)
    assert linked.hit is None and "No readable text" in linked.reason
    # Beside a page that was read, the caption is only a note's matter.
    both = public_sources.parse_source(url, "application/pdf", data, "page 1 with page 2", 4000)
    assert both.hit and "mitochondria" in both.hit.snippet and "OCR" in both.reason


def test_a_scan_far_from_the_pages_picked_is_no_gap() -> None:
    """Review of #3246: a full-page picture 200 pages on held the turn for its OCR."""
    chapter = "Chapter 3 Forces " + _BODY * 3
    pages = [chapter] * 8 + [_BODY] * 26
    typed = [(text, None) for text in pages]
    data = _pdf(*typed[:5], ("", "/Image"), *typed[5:], ("", "/Image"))
    read = source_text.read_document("application/pdf", data, "summarize chapter 3", 3000)
    # The scan inside the chapter is one; the picture at the end of the file is not.
    assert read is not None and "[PDF page 7]" in read.text and read.unread_pages == (6,)


def test_one_scanned_page_asked_for_does_not_make_the_file_a_scan() -> None:
    data = _pdf((_BODY, None), ("", "/Image"), (_BODY, None))
    read = source_text.read_document("application/pdf", data, "explain page 2", 4000)
    assert read is not None and read.unread_pages == (2,)
    assert "3-page PDF" in read.note and "No text was found on page 2" in read.note
    assert "Do not claim facts" in read.note and read.text == ""
    # As a link's file it holds nothing to answer from.
    linked = public_sources.parse_source(
        "https://example.org/a.pdf", "application/pdf", data, "explain page 2", 4000
    )
    assert linked.hit is None and "No readable text" in linked.reason


def test_blank_pages_of_a_typed_pdf_need_no_ocr() -> None:
    """Review of #3191: a typed PDF's page break (no text, or only its footer, or a margin on
    every blank page) took a scanned-document slot and held the turn for the scan wait."""
    result = text_extract._pdf_text(
        _pdf(
            ("", None),
            ("4", None),
            ("- Page 3 -", None),
            ("- Page 4 -", None),
            ("- Page 5 -", None),
            (_BODY, None),
        ),
        50_000,
    )
    assert result.unread_pages == ()
    assert result.pages_read == 6


@pytest.mark.parametrize("kind", ["/Image", "outlines", "strip", "short"])
def test_a_page_with_no_text_that_draws_one_is_read_by_ocr(kind: str) -> None:
    result = text_extract._pdf_text(_pdf(("", kind), ("7", kind), (_BODY, None)), 50_000)
    assert result.unread_pages == (1, 2)


def test_a_page_whose_pictures_cannot_be_inspected_keeps_its_text() -> None:
    """Review of #3191: a malformed XObject entry dropped the page's text with it."""
    result = text_extract._pdf_text(_pdf(("Figure 2: the cell", "broken"), (_BODY, None)), 50_000)
    assert result.unread_pages == (1,)
    assert "Figure 2: the cell" in result.text


def test_a_margin_on_two_pages_or_without_page_is_kept() -> None:
    twice = text_extract._pdf_text(_pdf(("- Page 1 -", None), ("- Page 2 -", None)), 50_000)
    assert twice.unread_pages == ()
    titled = text_extract._pdf_text(
        _pdf(("Unit 1 notes", None), ("Unit 2 notes", None), ("Unit 3 notes", None)), 50_000
    )
    assert titled.unread_pages == ()


def test_an_unpainted_clip_is_still_a_blank_page() -> None:
    assert text_extract._pdf_text(_pdf(("", "clip")), 50_000).unread_pages == ()


@pytest.mark.parametrize("side, missing", [(800, (1,)), (24, ())])
def test_caption_over_an_inline_image_counts_its_dimensions(
    side: int, missing: tuple[int, ...]
) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): _font()})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 10 Tf 10 400 Td (Lab notes) Tj ET\n"
        + f"q 600 0 0 800 0 0 cm BI /W {side} /H {side} /BPC 1 /CS /G /F /AHx ID ".encode()
        + b"aa" * (side * side // 8)
        + b"> EI Q\n"
    )
    page[NameObject("/Contents")] = stream
    buf = io.BytesIO()
    writer.write(buf)
    result = text_extract._pdf_text(buf.getvalue(), 50_000)
    assert "Lab notes" in result.text
    assert result.unread_pages == missing
    assert result.pages_read == 1 - len(missing)
