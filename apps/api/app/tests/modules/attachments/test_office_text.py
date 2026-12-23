import io
from unittest.mock import MagicMock, patch

from app.modules.attachments.content import MAX_INDEX_EXTRACT_CHARS, extract_text_details
from app.modules.attachments.content_types import bytes_match_claimed

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def test_spreadsheet_values_coordinates_and_formulas():
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Budget"
    sheet.append(["Name", "Cost"])
    sheet.append(["Train", 42])
    sheet["D2"] = "=B2*2"
    output = io.BytesIO()
    book.save(output)
    data = output.getvalue()
    assert bytes_match_claimed(XLSX, data)
    assert not bytes_match_claimed(PPTX, data)
    details = extract_text_details(XLSX, data)
    assert details is not None
    assert "Budget" in details.text
    assert "B2: 42" in details.text
    assert "D2: =B2*2 (formula, not evaluated)" in details.text


def test_slide_text_table_and_notes():
    from pptx import Presentation
    from pptx.util import Inches

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Quarterly review"
    table = slide.shapes.add_table(1, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    table.cell(0, 0).text = "Revenue"
    table.cell(0, 1).text = "42"
    slide.notes_slide.notes_text_frame.text = "Discuss retention"
    output = io.BytesIO()
    deck.save(output)
    data = output.getvalue()
    assert bytes_match_claimed(PPTX, data)
    details = extract_text_details(PPTX, data)
    assert details is not None
    assert "[slide 1]" in details.text
    assert "Quarterly review" in details.text
    assert "Revenue | 42" in details.text
    assert "Discuss retention" in details.text


def test_pdf_index_reaches_page_40_without_bloating_inline_excerpt():
    reader = MagicMock()
    reader.pages = [
        MagicMock(extract_text=MagicMock(return_value=f"Content {i}")) for i in range(1, 41)
    ]
    with patch("pypdf.PdfReader", return_value=reader):
        inline = extract_text_details("application/pdf", b"mock")
        indexed = extract_text_details(
            "application/pdf", b"mock", max_chars=MAX_INDEX_EXTRACT_CHARS
        )
    assert inline is not None and indexed is not None
    assert inline.page_capped
    assert "[page 40]" not in inline.text
    assert "[page 40] Content 40" in indexed.text
    assert not indexed.page_capped


def test_exact_fit_at_a_row_boundary_marks_only_an_incomplete_excerpt() -> None:
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["first row"])
    buf = io.BytesIO()
    book.save(buf)
    first = extract_text_details(XLSX, buf.getvalue())
    assert first is not None
    limit = len(first.text)
    exact = extract_text_details(XLSX, buf.getvalue(), max_chars=limit)
    assert exact is not None and not exact.char_capped
    book.active.append(["This row must still be indexed"])
    buf = io.BytesIO()
    book.save(buf)
    excerpt = extract_text_details(XLSX, buf.getvalue(), max_chars=limit)
    assert excerpt is not None and excerpt.text == first.text and excerpt.char_capped


def test_sparse_spreadsheet_limits_are_partial_without_hitting_the_character_cap():
    from openpyxl import Workbook

    from app.core.config import Settings
    from app.modules.attachments.rag import _index_coverage_payload

    for cell in ("A10001", "IW1"):
        book = Workbook()
        book.active["A1"] = "first"
        book.active[cell] = "unseen"
        buffer = io.BytesIO()
        book.save(buffer)
        details = extract_text_details(XLSX, buffer.getvalue(), max_chars=MAX_INDEX_EXTRACT_CHARS)
        assert details is not None and not details.char_capped and "unseen" not in details.text
        assert _index_coverage_payload(details, Settings())["state"] == "partial"


def test_slide_limit_is_partial_even_on_a_short_deck_of_blank_slides():
    from pptx import Presentation

    from app.core.config import Settings
    from app.modules.attachments.rag import _index_coverage_payload

    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[6])
    output = io.BytesIO()
    deck.save(output)
    slide = MagicMock(has_notes_slide=False, shapes=[])
    with patch("pptx.Presentation", return_value=MagicMock(slides=[slide] * 501)):
        details = extract_text_details(PPTX, output.getvalue(), max_chars=MAX_INDEX_EXTRACT_CHARS)
    assert details is not None and not details.char_capped and "slides after 500" in details.text
    assert _index_coverage_payload(details, Settings())["state"] == "partial"
