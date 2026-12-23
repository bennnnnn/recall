"""Scanned-PDF OCR: render pages → vision-chat → same extract/RAG path."""

from __future__ import annotations

import io
from concurrent.futures.process import BrokenProcessPool
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pypdf import PdfWriter

from app.core.config import Settings
from app.core.sympy_slots import WorkerBusyError
from app.modules.attachments import ocr as ocr
from app.modules.attachments import pdf_render


def _blank_pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _vision_response(text: str | None) -> MagicMock:
    message = MagicMock()
    message.content = text
    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    return response


def test_render_pdf_pages_returns_jpeg():
    pages, _total = ocr.render_pdf_pages_and_count(_blank_pdf_bytes(), max_pages=2, scale=1.5)
    assert len(pages) == 1
    assert pages[0] is not None
    mime, data = pages[0]
    assert mime == "image/jpeg"
    assert data[:3] == b"\xff\xd8\xff"


def test_render_pdf_pages_and_count_includes_document_length():
    pages, total = ocr.render_pdf_pages_and_count(_blank_pdf_bytes(), max_pages=2, scale=1.5)
    assert len(pages) == 1
    assert total == 1


def test_render_pdf_pages_invalid_bytes_returns_empty():
    assert ocr.render_pdf_pages_and_count(b"not-a-pdf", max_pages=2, scale=1.5)[0] == []


def test_page_text_from_response_recognizes_blank_pages():
    assert ocr._page_text_from_response(_vision_response("[empty]")) == ""
    assert ocr._page_text_from_response(_vision_response("```text\n[empty]\n```")) == ""
    assert ocr._page_text_from_response(_vision_response("Homework: 2x + 3 = 7")) == (
        "Homework: 2x + 3 = 7"
    )


@pytest.mark.asyncio
async def test_ocr_scanned_pdf_concatenates_pages():
    settings = Settings(
        attachment_ocr_enabled=True,
        mock_llm_enabled=False,
        openrouter_api_key="test-key",
    )
    rendered = [
        ("image/jpeg", b"\xff\xd8\xffpage1"),
        ("image/jpeg", b"\xff\xd8\xffpage2"),
    ]
    responses = iter(
        [
            _vision_response("Page one text"),
            _vision_response("[empty]"),
        ]
    )

    with (
        patch.object(pdf_render, "render_pdf_pages_and_count", return_value=(rendered, 2)),
        patch(
            "app.gateways.litellm_gateway.vision_completion",
            AsyncMock(side_effect=lambda **_k: next(responses)),
        ) as vision,
    ):
        text = await ocr.ocr_scanned_pdf(settings, b"%PDF-fake")

    assert text is not None
    assert text.text == "[page 1] Page one text"
    assert text.unread_pages == ()
    assert text.pages_read == text.total_pages == 2
    assert text.via_ocr is True
    assert vision.await_count == 2


@pytest.mark.asyncio
async def test_ocr_scanned_pdf_joins_nonempty_pages():
    settings = Settings(
        attachment_ocr_enabled=True,
        mock_llm_enabled=False,
        openrouter_api_key="test-key",
    )
    rendered = [
        ("image/jpeg", b"\xff\xd8\xffa"),
        ("image/jpeg", b"\xff\xd8\xffb"),
    ]
    responses = iter([_vision_response("Heading"), _vision_response("Body paragraph")])
    with (
        patch.object(pdf_render, "render_pdf_pages_and_count", return_value=(rendered, 2)),
        patch(
            "app.gateways.litellm_gateway.vision_completion",
            AsyncMock(side_effect=lambda **_k: next(responses)),
        ),
    ):
        text = await ocr.ocr_scanned_pdf(settings, b"%PDF-fake")
    assert text is not None
    assert text.text == "[page 1] Heading\n\n[page 2] Body paragraph"
    assert text.via_ocr is True


@pytest.mark.asyncio
async def test_ocr_scanned_pdf_skips_when_disabled_or_mock():
    disabled = Settings(attachment_ocr_enabled=False, mock_llm_enabled=False)
    mocked = Settings(attachment_ocr_enabled=True, mock_llm_enabled=True)
    with patch("app.gateways.litellm_gateway.vision_completion", AsyncMock()) as vision:
        assert await ocr.ocr_scanned_pdf(disabled, b"%PDF") is None
        assert await ocr.ocr_scanned_pdf(mocked, b"%PDF") is None
    vision.assert_not_awaited()


@pytest.mark.asyncio
async def test_extract_async_uses_ocr_when_text_layer_empty(monkeypatch):
    from app.modules.attachments.content import extract_text_details_async

    monkeypatch.setattr(
        "app.modules.attachments.text_extract.extract_text_details",
        lambda *_a, **_k: None,
    )
    monkeypatch.setattr(
        "app.modules.attachments.ocr.ocr_scanned_pdf",
        AsyncMock(return_value="scanned homework"),
    )
    settings = Settings(attachment_ocr_enabled=True)
    result = await extract_text_details_async("application/pdf", b"%PDF", settings)
    assert result is not None
    assert result.text == "scanned homework"


@pytest.mark.asyncio
async def test_extract_async_skips_ocr_when_disallowed(monkeypatch):
    from app.modules.attachments.content import extract_text_details_async

    monkeypatch.setattr(
        "app.modules.attachments.text_extract.extract_text_details",
        lambda *_a, **_k: None,
    )
    ocr_mock = AsyncMock(return_value="should-not-run")
    monkeypatch.setattr("app.modules.attachments.ocr.ocr_scanned_pdf", ocr_mock)
    settings = Settings(attachment_ocr_enabled=True)
    result = await extract_text_details_async("application/pdf", b"%PDF", settings, allow_ocr=False)
    assert result is None
    ocr_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_extract_async_does_not_ocr_when_text_layer_present(monkeypatch):
    from app.modules.attachments.content import ExtractedText, extract_text_details_async

    monkeypatch.setattr(
        "app.modules.attachments.text_extract.extract_text_details",
        lambda *_a, **_k: ExtractedText(text="selectable text"),
    )
    ocr_mock = AsyncMock(return_value="should-not-run")
    monkeypatch.setattr("app.modules.attachments.ocr.ocr_scanned_pdf", ocr_mock)
    result = await extract_text_details_async(
        "application/pdf", b"%PDF", Settings(attachment_ocr_enabled=True)
    )
    assert result is not None
    assert result.text == "selectable text"
    ocr_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_extract_async_timeout_does_not_ocr(monkeypatch):
    import time

    from app.modules.attachments.content import extract_text_details_async

    def _slow(*_a: object, **_k: object) -> str | None:
        time.sleep(0.5)
        return None

    monkeypatch.setattr("app.modules.attachments.text_extract.extract_text_details", _slow)
    ocr_mock = AsyncMock(return_value="should-not-run")
    monkeypatch.setattr("app.modules.attachments.ocr.ocr_scanned_pdf", ocr_mock)
    settings = Settings(attachment_extract_timeout_seconds=0.05, attachment_ocr_enabled=True)
    result = await extract_text_details_async("application/pdf", b"%PDF", settings)
    assert result is None
    ocr_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_ocr_scanned_pdf_uses_caller_char_cap():
    settings = Settings(
        attachment_ocr_enabled=True,
        mock_llm_enabled=False,
        openrouter_api_key="test-key",
    )
    rendered = [("image/jpeg", b"\xff\xd8\xffpage1")]
    with (
        patch.object(
            pdf_render, "render_pdf_pages_and_count", return_value=(rendered, 40)
        ) as render,
        patch(
            "app.gateways.litellm_gateway.vision_completion",
            AsyncMock(return_value=_vision_response("x" * 50)),
        ),
    ):
        result = await ocr.ocr_scanned_pdf(
            settings,
            b"%PDF-fake",
            max_chars=12,
            max_pages=20,
        )

    assert render.call_args.kwargs["max_pages"] == 20
    assert result is not None
    assert result.text == "[page 1] xxx"
    assert result.char_capped is True
    assert result.page_capped is True
    assert result.via_ocr is True


@pytest.mark.asyncio
async def test_extract_async_ocr_index_uses_index_caps(monkeypatch):
    from app.modules.attachments.content import (
        MAX_EXTRACT_CHARS,
        MAX_INDEX_EXTRACT_CHARS,
        extract_text_details_async,
    )

    monkeypatch.setattr(
        "app.modules.attachments.text_extract.extract_text_details",
        lambda *_a, **_k: None,
    )
    captured: dict = {}

    async def _ocr(_settings, _data, *, max_chars=None, max_pages=None, attempt=None):
        captured["max_chars"] = max_chars
        captured["max_pages"] = max_pages
        from app.modules.attachments.content import ExtractedText

        return ExtractedText(text="scanned", via_ocr=True)

    monkeypatch.setattr("app.modules.attachments.ocr.ocr_scanned_pdf", _ocr)
    settings = Settings(attachment_ocr_enabled=True, attachment_ocr_index_max_pages=20)
    result = await extract_text_details_async(
        "application/pdf",
        b"%PDF",
        settings,
        max_chars=MAX_INDEX_EXTRACT_CHARS,
        ocr_max_pages=settings.attachment_ocr_index_max_pages,
    )
    assert result is not None
    assert result.text == "scanned"
    assert captured["max_chars"] == MAX_INDEX_EXTRACT_CHARS
    assert captured["max_pages"] == 20
    assert captured["max_chars"] != MAX_EXTRACT_CHARS


def _with_scan(writer: PdfWriter, page: object) -> None:
    """Draw a page-sized image on a page, as a scanner does (800 x 700 grey pixels, real data:
    a page with no text and nothing drawn is blank and goes to no OCR)."""
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
    )

    image = DecodedStreamObject()
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(800),
            NameObject("/Height"): NumberObject(700),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    image.set_data(b"\xff" * 800 * 700)
    ref = writer._add_object(image.flate_encode())
    resources = page.get("/Resources")  # type: ignore[attr-defined]
    resources = resources.get_object() if resources else DictionaryObject()
    resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Scan"): ref})
    page[NameObject("/Resources")] = resources  # type: ignore[index]
    contents = page.get_contents()  # type: ignore[attr-defined]
    stream = DecodedStreamObject()
    stream.set_data(
        (contents.get_data() if contents is not None else b"")
        + b"\nq 200 0 0 200 0 0 cm /Scan Do Q"
    )
    page[NameObject("/Contents")] = stream  # type: ignore[index]


def _mixed_pdf(caption: str = "3") -> bytes:
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    for label in ("Workbook cover", "", caption, "Last typed page"):
        page = writer.add_blank_page(width=200, height=200)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 10 50 Td ({label}) Tj ET".encode())
        page[NameObject("/Contents")] = stream
        if label in ("", caption):
            _with_scan(writer, page)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


# Review of #3191: a completion with no transcript (no content, or only spaces) is a failed read.
@pytest.mark.parametrize(
    "failure", [TimeoutError(), None, _vision_response(None), _vision_response("  ")]
)
async def test_mixed_pdf_keeps_positions_retries_only_failed_pages(failure):
    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    data = _mixed_pdf()
    inline = await extract_text_details_async("application/pdf", data, settings, allow_ocr=False)
    assert inline is not None and inline.unread_pages == (2, 3)
    assert inline.pages_read == 2
    read = AsyncMock(side_effect=[_vision_response("middle"), failure, _vision_response("more")])
    with patch.object(ocr.litellm_gateway, "vision_completion", read):
        result = await extract_text_details_async("application/pdf", data, settings)
    assert result is not None and result.pages_read == result.total_pages == 4
    assert (
        result.text
        == "[page 1] Workbook cover\n\n[page 2] middle\n\n[page 3] more\n\n[page 4] Last typed page"
    )
    assert read.await_count == 3
    assert read.await_args_list[1] == read.await_args_list[2]


async def test_global_ocr_deadline_preserves_finished_pages():
    import asyncio

    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True,
        mock_llm_enabled=False,
        openrouter_api_key="test",
        attachment_ocr_timeout_seconds=0.1,
    )
    first = True

    async def delayed(**_kwargs):
        nonlocal first
        if first:
            first = False
            return _vision_response("middle")
        await asyncio.sleep(10)

    with (
        patch.object(ocr.litellm_gateway, "vision_completion", delayed),
        patch.object(
            ocr,
            "render_selected",
            return_value=({2: ("image/jpeg", b"x"), 3: ("image/jpeg", b"y")}, False),
        ),
    ):
        result = await extract_text_details_async("application/pdf", _mixed_pdf(), settings)
    assert result is not None and result.unread_pages == (3,)
    assert "[page 2] middle" in result.text and "[page 4] Last" in result.text


async def test_selective_ocr_does_not_spend_beyond_the_page_budget():
    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    read = AsyncMock(return_value=_vision_response("middle"))
    with patch.object(ocr.litellm_gateway, "vision_completion", read):
        result = await extract_text_details_async(
            "application/pdf", _mixed_pdf(), settings, ocr_max_pages=1
        )
    assert result is not None and result.page_capped and result.unread_pages == (3,)
    assert result.pages_read == 3 and "Last typed page" in result.text
    assert read.await_count == 1


async def test_a_mixed_pdf_whose_scanned_pages_all_fail_is_an_outage_not_a_result():
    """Its text layer read, its scanned pages sent and none back: kept as OCR, the job ended
    "partial" with its slot spent and never read them (review of #3191). Its retry reads them."""
    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    from app.modules.attachments.text_extract import extract_text_details

    data = _mixed_pdf()
    layer = extract_text_details("application/pdf", data)
    assert layer is not None and layer.text and layer.unread_pages == (2, 3)
    read = AsyncMock(return_value=None)
    with (
        patch.object(ocr.litellm_gateway, "vision_completion", read),
        pytest.raises(ocr.OcrUnavailableError) as raised,
    ):
        await ocr.ocr_scanned_pdf(settings, data, layer=layer)
    assert raised.value.layer is layer


async def test_a_retry_that_reads_a_cut_off_page_whole_counts_it_read():
    """A page cut off at the token budget with no text is tried again; a whole transcript
    on that try is a read page, not a partial one (review of #3191)."""
    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    empty_cut = _vision_response(None)
    empty_cut.choices[0].finish_reason = "length"
    whole = _vision_response("A whole page")
    whole.choices[0].finish_reason = "stop"
    other = _vision_response("Another page")
    other.choices[0].finish_reason = "stop"
    read = AsyncMock(side_effect=[empty_cut, other, whole])
    with (
        patch.object(ocr.litellm_gateway, "vision_completion", read),
        patch.object(
            pdf_render,
            "render_pdf_pages_and_count",
            return_value=([("image/jpeg", b"a"), ("image/jpeg", b"b")], 2),
        ),
    ):
        result = await ocr.ocr_scanned_pdf(settings, b"%PDF scan")
    assert result is not None and read.await_count == 3
    assert result.pages_read == result.total_pages == 2 and not result.unread_pages


async def test_a_scan_that_renders_no_page_gives_its_ocr_slot_back():
    """No page rendered, so no vision call: ``None``, which the index frees the slot on."""
    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    read = AsyncMock()
    with (
        patch.object(ocr.litellm_gateway, "vision_completion", read),
        patch.object(pdf_render, "render_pdf_pages_and_count", return_value=([], 0)),
    ):
        assert await ocr.ocr_scanned_pdf(settings, b"%PDF damaged") is None
    read.assert_not_awaited()


def test_a_pdf_pdfium_cannot_open_sends_its_pages_embedded_scans():
    """pypdf read it (a text layer named the pages), pdfium did not: before, the embedded
    images were tried; the selected pages' render had no such fallback (review of #3191). A
    page stored as two strips stays unread: one strip is not the page."""
    from pypdf.generic import NameObject

    from app.modules.attachments import pdf_render

    writer = PdfWriter()
    for _ in range(3):
        _with_scan(writer, writer.add_blank_page(width=200, height=200))
    # The third page's second strip: the same picture again, as its own object.
    second = PdfWriter()
    _with_scan(second, second.add_blank_page(width=200, height=200))
    strip = second.pages[0]["/Resources"]["/XObject"]["/Scan"].get_object()
    xobjects = writer.pages[2]["/Resources"]["/XObject"]
    xobjects[NameObject("/Strip")] = writer._add_object(strip)
    buffer = io.BytesIO()
    writer.write(buffer)
    with patch("pypdfium2.PdfDocument", side_effect=RuntimeError("cannot open")):
        rendered, _ = pdf_render.render_selected(buffer.getvalue(), (2, 3), 1.5, 10000)
    assert list(rendered) == [2]
    from PIL import Image

    with Image.open(io.BytesIO(rendered[2][1])) as image:
        assert image.format == "JPEG"
        assert image.width * image.height <= 10000


async def test_embedded_scan_preserves_separately_drawn_caption():
    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    data = _mixed_pdf("Lab record")
    # Render here so the forced pdfium failure also applies inside the worker boundary.
    with patch("pypdfium2.PdfDocument", side_effect=RuntimeError("cannot open")):
        rendered = pdf_render.render_selected(data, (2, 3), 1.5, 10000)
    with (
        patch.object(ocr, "run_document", AsyncMock(return_value=rendered)),
        patch.object(
            ocr.litellm_gateway,
            "vision_completion",
            AsyncMock(return_value=_vision_response("scan text")),
        ),
    ):
        result = await extract_text_details_async("application/pdf", data, settings)
    assert result is not None
    assert "[page 3] Lab record\nscan text" in result.text


async def test_a_mixed_pdf_none_of_whose_scanned_pages_render_is_kept_for_a_retry():
    """Every selected page failed to render: the layer comes back marked a failed render, which
    a retry of a later step reuses instead of rendering the same pages again (review of #3191)."""
    from app.modules.attachments.text_extract import extract_text_details

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    data = _mixed_pdf()
    layer = extract_text_details("application/pdf", data)
    assert layer is not None
    with patch.object(ocr, "render_selected", return_value=({}, False)):
        result = await ocr.ocr_scanned_pdf(settings, data, layer=layer)
    assert result is not None and result.render_failed and not result.via_ocr
    assert result.unread_pages == layer.unread_pages


async def test_a_busy_render_pool_carries_the_text_layer_for_a_last_try():
    from app.modules.attachments.text_extract import extract_text_details

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    data = _mixed_pdf()
    layer = extract_text_details("application/pdf", data)
    with (
        patch.object(ocr, "run_document", AsyncMock(side_effect=WorkerBusyError("busy"))),
        pytest.raises(ocr.OcrUnavailableError) as raised,
    ):
        await ocr.ocr_scanned_pdf(settings, data, layer=layer)
    assert raised.value.layer is layer


async def test_inline_scan_discloses_the_holes_and_requests_index_wait():
    from uuid import UUID, uuid4

    from app.modules.attachments.content import format_attachment_lines

    attachment = uuid4()
    pending: list[UUID] = []
    lines, _ = await format_attachment_lines(
        MagicMock(),
        attachment_id=str(attachment),
        content_type="application/pdf",
        data=_mixed_pdf(),
        settings=Settings(attachment_rag_enabled=True, attachment_ocr_enabled=True),
        size_bytes=1000,
        storage_key="scan",
        pending_scans=pending,
    )
    assert pending == [attachment]
    # Saved with the message, so later turns read it beside excerpts that may hold those pages.
    assert "Pages 2, 3 are missing from this excerpt" in lines[1]
    assert "are being read" not in lines[1]
    assert "could not be read" not in lines[1]
    assert "Workbook cover" in lines[1]


async def test_unread_pages_nobody_reads_are_told_as_missing():
    from uuid import UUID, uuid4

    from app.modules.attachments.content import format_attachment_lines

    pending: list[UUID] = []
    lines, _ = await format_attachment_lines(
        MagicMock(),
        attachment_id=str(uuid4()),
        content_type="application/pdf",
        data=_mixed_pdf(),
        settings=Settings(attachment_rag_enabled=True, attachment_ocr_enabled=False),
        size_bytes=1000,
        storage_key="scan",
        pending_scans=pending,
    )
    assert pending == []
    assert "Pages 2, 3 could not be read fully" in lines[1]


async def test_blank_scans_are_counted_without_inventing_text():
    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    read = AsyncMock(return_value=_vision_response("[empty]"))
    with patch.object(ocr.litellm_gateway, "vision_completion", read):
        result = await extract_text_details_async("application/pdf", _mixed_pdf(), settings)
    assert result is not None and result.pages_read == result.total_pages == 4
    assert result.unread_pages == ()
    assert result.text == "[page 1] Workbook cover\n\n[page 4] Last typed page"
    assert read.await_count == 2


def _scanned_pdf() -> bytes:
    """Two pages with no text layer: a scan."""
    writer = PdfWriter()
    for _ in range(2):
        _with_scan(writer, writer.add_blank_page(width=200, height=200))
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.mark.parametrize(
    "data, failure, raised",
    [
        # The pool was full: no page was tried, and a retry may find a worker.
        (_mixed_pdf, WorkerBusyError, "AttachmentIndexError"),
        # A scan whose render runs out its time or kills its worker does so on every try
        # (review of #3191): not retried, as a parse past its budget is not.
        (_scanned_pdf, TimeoutError, "AttachmentUnreadableError"),
        (_scanned_pdf, BrokenProcessPool, "AttachmentUnreadableError"),
    ],
)
async def test_a_render_that_never_started_ocr_refunds_its_slot(data, failure, raised):
    from datetime import date
    from uuid import uuid4

    from app.modules.attachments import ocr_allowance, rag

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    day = date(2026, 10, 16)
    owner, attachment = uuid4(), uuid4()
    with (
        patch.object(rag, "get_storage_gateway"),
        patch.object(
            rag.attachment_content_service,
            "read_attachment_bytes",
            AsyncMock(return_value=data()),
        ),
        patch.object(ocr_allowance, "reserve_ocr", AsyncMock(return_value=day)),
        patch.object(ocr_allowance, "refund_ocr", AsyncMock()) as refund,
        patch.object(ocr_allowance, "remember_ocr_text", AsyncMock()) as remember,
        patch.object(ocr, "run_document", AsyncMock(side_effect=failure())),
        patch.object(ocr.litellm_gateway, "vision_completion", AsyncMock()) as vision,
        pytest.raises(getattr(rag, raised)),
    ):
        await rag._extract_for_index(settings, attachment, owner, "key", "application/pdf")
    refund.assert_awaited_once_with(owner, attachment, day)
    vision.assert_not_called()
    remember.assert_not_called()


async def test_a_scan_the_vision_model_reads_no_page_of_is_retried_with_its_slot_back():
    """Review of #3191: with the vision model down, every page failed, the scan was recorded
    unreadable for good and its slot stayed spent. The job retries it instead."""
    from datetime import date
    from uuid import uuid4

    from app.modules.attachments import ocr_allowance, rag

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    day = date(2026, 10, 16)
    owner, attachment = uuid4(), uuid4()
    rendered = {1: ("image/png", b"page-1"), 2: ("image/png", b"page-2")}
    with (
        patch.object(rag, "get_storage_gateway"),
        patch.object(
            rag.attachment_content_service,
            "read_attachment_bytes",
            AsyncMock(return_value=_scanned_pdf()),
        ),
        patch.object(ocr_allowance, "reserve_ocr", AsyncMock(return_value=day)),
        patch.object(ocr_allowance, "refund_ocr", AsyncMock()) as refund,
        patch.object(ocr, "run_document", AsyncMock(return_value=(rendered, False))),
        patch.object(ocr.litellm_gateway, "vision_completion", AsyncMock(return_value=None)),
        pytest.raises(rag.AttachmentIndexError),
    ):
        await rag._extract_for_index(settings, attachment, owner, "key", "application/pdf")
    refund.assert_awaited_once_with(owner, attachment, day)


async def test_a_scan_of_blank_pages_is_read_and_not_retried():
    """Pages the model answers [empty] were read: blank, not an outage."""
    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    rendered = {1: ("image/png", b"page-1"), 2: ("image/png", b"page-2")}
    with (
        patch.object(ocr, "run_document", AsyncMock(return_value=(rendered, False))),
        patch.object(
            ocr.litellm_gateway,
            "vision_completion",
            AsyncMock(return_value=_vision_response("[empty]")),
        ),
    ):
        result = await extract_text_details_async(
            "application/pdf", _scanned_pdf(), settings, raise_on_timeout=True
        )
    assert result is not None and result.text == "" and result.pages_read == 2


@pytest.mark.parametrize("failure", [TimeoutError, BrokenProcessPool])
async def test_a_render_failure_keeps_a_read_text_layer_and_does_not_retry(failure):
    """A hostile image page whose render times out or kills the worker: retried, it fails the
    same way six times and the text layer is never stored. The layer is kept, partly read."""
    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    with (
        patch.object(ocr, "run_document", AsyncMock(side_effect=failure())),
        patch.object(ocr.litellm_gateway, "vision_completion", AsyncMock()) as vision,
    ):
        result = await extract_text_details_async(
            "application/pdf", _mixed_pdf(), settings, raise_on_timeout=True
        )
    vision.assert_not_called()
    assert result is not None and result.unread_pages == (2, 3)
    assert "[page 1] Workbook cover" in result.text and "[page 4] Last typed page" in result.text
    # No vision call ran: the layer as read, so its scanned-document slot goes back
    # The terminal failure is still remembered across indexing retries.
    assert result.render_failed
    assert result.via_ocr is False


async def test_a_page_cut_off_at_the_token_budget_keeps_its_text_but_stays_unread():
    from app.modules.attachments.content import extract_text_details_async

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    short = _vision_response("The first half of a dense page")
    short.choices[0].finish_reason = "length"
    whole = _vision_response("A whole page")
    whole.choices[0].finish_reason = "stop"
    read = AsyncMock(side_effect=[short, whole])
    with patch.object(ocr.litellm_gateway, "vision_completion", read):
        result = await extract_text_details_async("application/pdf", _mixed_pdf(), settings)
    assert result is not None
    assert "The first half of a dense page" in result.text
    assert result.pages_read == 3 and result.total_pages == 4
    assert len(result.unread_pages) == 1


def test_render_selected_keeps_page_numbers_and_closes_failed_page():
    from PIL import Image

    from app.modules.attachments import pdf_render

    pages = [MagicMock() for _ in range(3)]
    for page, colour in zip(pages, ("red", "green", "blue"), strict=True):
        page.get_size.return_value = (10, 10)
        page.render.return_value.to_pil.return_value = Image.new("RGB", (10, 10), colour)
    pages[1].render.side_effect = ValueError("broken")
    with patch("pypdfium2.PdfDocument") as document:
        document.return_value.__getitem__.side_effect = pages.__getitem__
        rendered, _ = pdf_render.render_selected(b"pdf", (1, 2, 3), 1.5, 1000000)
    assert set(rendered) == {1, 3}
    assert rendered[1][0] == rendered[3][0] == "image/jpeg"
    assert rendered[1][1] != rendered[3][1]
    for page in pages:
        page.close.assert_called_once_with()
    document.return_value.close.assert_called_once_with()


@pytest.mark.parametrize("stage", ["parse", "render", "vision"])
async def test_cancelled_index_refunds_only_before_first_vision_call(stage):
    import asyncio
    from datetime import date
    from uuid import uuid4

    from app.modules.attachments import content, ocr_allowance, rag

    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    owner, attachment, day = uuid4(), uuid4(), date(2026, 10, 16)
    started = asyncio.Event()

    async def stall(*args, **kwargs):
        started.set()
        await asyncio.Future()

    work = {
        "parse": (content, "run_document"),
        "render": (ocr, "run_document"),
        "vision": (ocr.litellm_gateway, "vision_completion"),
    }
    with (
        patch.object(rag, "get_storage_gateway"),
        patch.object(content, "read_attachment_bytes", AsyncMock(return_value=_mixed_pdf())),
        patch.object(ocr_allowance, "reserve_ocr", AsyncMock(return_value=day)),
        patch.object(ocr_allowance, "refund_ocr", AsyncMock()) as refund,
        patch.object(*work[stage], stall),
    ):
        task = asyncio.create_task(
            rag._extract_for_index(settings, attachment, owner, "key", "application/pdf")
        )
        try:
            await asyncio.wait_for(started.wait(), 5)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    if stage == "vision":
        refund.assert_not_awaited()
    else:
        refund.assert_awaited_once_with(owner, attachment, day)


async def test_fallback_render_preserves_page_numbers_across_a_damaged_page():
    settings = Settings(
        attachment_ocr_enabled=True, mock_llm_enabled=False, openrouter_api_key="test"
    )
    from pypdfium2 import PdfDocument

    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=72, height=72)
    pdf = io.BytesIO()
    writer.write(pdf)
    get_page = PdfDocument.get_page

    def read_page(document, index):
        if index == 1:
            raise RuntimeError("page damaged")
        return get_page(document, index)

    # Keep PDFium in this process so the page failure applies during rendering.
    async def render_here(render, *args, **_options):
        return render(*args)

    vision = AsyncMock(return_value=_vision_response("text"))
    with (
        patch.object(PdfDocument, "get_page", read_page),
        patch.object(ocr, "run_document", render_here),
        patch.object(ocr.litellm_gateway, "vision_completion", vision),
    ):
        result = await ocr.ocr_scanned_pdf(settings, pdf.getvalue(), max_pages=3)
    assert vision.await_count == 2
    assert result is not None and result.text == "[page 1] text\n\n[page 3] text"
    assert result.unread_pages == (2,) and result.pages_read == 2 and result.total_pages == 3
