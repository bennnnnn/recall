"""Which pages of a PDF's text layer are no text: a page number, a short caption over a scan, or a
margin repeated on every page ("- Page 3 -"). Those pages go to OCR; the rest are read as typed."""

from __future__ import annotations

import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from app.modules.attachments import text_extract

_BODY = "The mitochondria is the powerhouse of the cell, " * 6  # A typed page: over 160 chars.


def _font() -> DictionaryObject:
    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )


def _xobject(kind: str) -> DecodedStreamObject:
    """An image or form XObject, referenced only: nothing decodes it."""
    obj = DecodedStreamObject()
    obj.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject(kind),
            NameObject("/Width"): NumberObject(1),
            NameObject("/Height"): NumberObject(1),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/BBox"): ArrayObject([NumberObject(0)] * 4),
        }
    )
    obj.set_data(b"\x00")
    return obj


def _pdf(*pages: tuple[str, str | None]) -> bytes:
    """One page per (text, XObject subtype or None)."""
    writer = PdfWriter()
    for text, kind in pages:
        page = writer.add_blank_page(width=600, height=800)
        resources = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): _font()})}
        )
        if kind:
            ref = writer._add_object(_xobject(kind))
            resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Im1"): ref})
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 6 Tf 10 400 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = stream
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.mark.parametrize("kind", ["/Image", "/Form"])
def test_a_short_caption_over_a_scan_is_no_text_layer(kind: str) -> None:
    result = text_extract._pdf_text(_pdf(("Figure 2: the cell", kind), (_BODY, None)), 50_000)
    assert result.unread_pages == (1,)
    assert result.pages_read == 1


def test_a_short_page_with_no_picture_is_read_as_typed() -> None:
    result = text_extract._pdf_text(_pdf(("Chapter 2", None), (_BODY, None)), 50_000)
    assert result.unread_pages == ()


def test_a_long_page_over_a_picture_is_read_as_typed() -> None:
    result = text_extract._pdf_text(_pdf((_BODY, "/Image")), 50_000)
    assert result.unread_pages == ()


def test_a_page_number_margin_on_three_pages_marks_them_unread() -> None:
    result = text_extract._pdf_text(
        _pdf(("- Page 1 -", None), ("- Page 2 -", None), ("- Page 3 -", None), (_BODY, None)),
        50_000,
    )
    assert result.unread_pages == (1, 2, 3)


def test_a_margin_on_two_pages_or_without_page_is_kept() -> None:
    twice = text_extract._pdf_text(_pdf(("- Page 1 -", None), ("- Page 2 -", None)), 50_000)
    assert twice.unread_pages == ()
    titled = text_extract._pdf_text(
        _pdf(("Unit 1 notes", None), ("Unit 2 notes", None), ("Unit 3 notes", None)), 50_000
    )
    assert titled.unread_pages == ()
