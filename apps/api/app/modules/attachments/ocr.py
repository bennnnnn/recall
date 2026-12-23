"""Selective vision OCR for the unread pages of a PDF."""

from __future__ import annotations

import asyncio
import base64
import logging
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from app.core.aio import gather_or_cancel
from app.core.config import Settings
from app.core.document_executor import run_document
from app.core.sympy_slots import WorkerBusyError
from app.gateways import litellm_gateway, mock_llm
from app.gateways.model_output import unwrap_model_fence
from app.models.model_catalog import vision_alias
from app.modules.attachments.pdf_render import render_in_worker, render_selected

# Re-exported: callers and tests render through this module.
from app.modules.attachments.pdf_render import (
    render_pdf_pages_and_count as render_pdf_pages_and_count,
)
from app.modules.attachments.text_extract import MAX_EXTRACT_CHARS, ExtractedText, pdf_excerpt

if TYPE_CHECKING:
    from app.modules.attachments.ocr_allowance import OcrAttempt

logger = logging.getLogger(__name__)

_OCR_PROMPT = (
    "Transcribe all readable text from this PDF page. "
    "Preserve headings, lists, and paragraph breaks. "
    "If the page is blank or has no text, reply with exactly [empty]. "
    "Do not describe the layout — transcribe only."
)

_OCR_CONCURRENCY = 2


def _page_text_from_response(response: Any) -> str | None:
    try:
        raw = (response.choices[0].message.content or "").strip()
    except (AttributeError, LookupError, TypeError):
        return None
    raw = unwrap_model_fence(raw, "text")
    lowered = raw.lower()
    if lowered in {"[empty]", "empty", "(empty)"}:
        return ""
    return raw or None


def _cut_short(response: Any) -> bool:
    """The model stopped at its token budget: the page's text is only its beginning."""
    try:
        return bool(response.choices[0].finish_reason == "length")
    except (AttributeError, LookupError, TypeError):
        return False


async def _ocr_one_page(
    settings: Settings,
    mime: str,
    image: bytes,
) -> tuple[str | None, bool]:
    """The page's text, and whether the model was cut off before the page's end."""
    encoded = base64.standard_b64encode(image).decode("ascii")
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": _OCR_PROMPT},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{encoded}"},
                },
            ],
        }
    ]
    response = await litellm_gateway.vision_completion(
        settings=settings,
        model_alias=vision_alias(),
        messages=messages,
        max_tokens=2048,
        timeout_seconds=settings.attachment_ocr_page_timeout_seconds,
    )
    if response is None:
        # The gateway reports timeouts and provider outages as None. A real
        # [empty] transcript is distinct and must not trigger another paid call.
        raise RuntimeError("PDF transcription unavailable")
    return _page_text_from_response(response), _cut_short(response)


class OcrUnavailableError(Exception):
    """A scan's pages were rendered and sent, and none came back (the vision model down or
    slow), or no document worker was free to render them: nothing was read, and a later try may
    read it. Not a scan with no text. ``layer``: the text layer read beside them, for a last
    try to index on its own."""

    def __init__(self, message: str, layer: ExtractedText | None = None) -> None:
        super().__init__(message)
        self.layer = layer


async def ocr_scanned_pdf(
    settings: Settings,
    data: bytes,
    *,
    max_chars: int | None = None,
    max_pages: int | None = None,
    layer: ExtractedText | None = None,
    attempt: OcrAttempt | None = None,
) -> ExtractedText | None:
    """Keep completed pages. A render that failed before vision started is propagated, unless
    a text layer was read: that layer is kept, its other pages left unread, and no retry renders
    the same hostile page again. A busy worker pool, and pages sent of which none came back,
    raise :class:`OcrUnavailableError` with the layer, so the job retries (review of #3191: an
    outage recorded a scan unreadable, or a mixed PDF partial, for good)."""
    if not data or not settings.attachment_ocr_enabled:
        return None
    if mock_llm.should_mock_llm(settings):
        return None
    chars = MAX_EXTRACT_CHARS if max_chars is None else max_chars
    pages_limit = settings.attachment_ocr_max_pages if max_pages is None else max_pages
    timeout = settings.attachment_ocr_timeout_seconds
    if pages_limit > settings.attachment_ocr_max_pages:
        timeout = max(timeout, settings.attachment_ocr_index_timeout_seconds)

    results: dict[int, str] = {}
    # Pages whose transcript stopped at the token budget: their text is kept, but they are
    # not counted as read, so coverage stays partial.
    cut_short: set[int] = set()
    rendered = False
    embedded = False
    total = layer.total_pages if layer else 0
    try:
        async with asyncio.timeout(timeout):
            if layer:
                images, embedded = await run_document(
                    render_selected,
                    data,
                    layer.unread_pages[:pages_limit],
                    settings.attachment_ocr_render_scale,
                    settings.attachment_ocr_max_page_pixels,
                    timeout=timeout,
                )
            else:
                pages, total = await run_document(
                    render_in_worker,
                    data,
                    pages_limit,
                    settings.attachment_ocr_render_scale,
                    settings.attachment_ocr_max_page_pixels,
                    timeout=timeout,
                )
                images = {n: image for n, image in enumerate(pages, 1) if image is not None}
            if not images:
                # Not one page rendered: the layer as read, kept for a retry as a failed render is.
                return replace(layer, render_failed=True) if layer else None
            rendered = True
            await _transcribe(settings, images, results, cut_short, pages_limit, attempt)
    except WorkerBusyError as exc:
        # No page was tried: the pool was full (only the render asks for a worker). It is not a
        # waiting worker's fault.
        raise OcrUnavailableError("No document worker free to render the scan", layer) from exc
    except (TimeoutError, BrokenProcessPool):
        if not rendered:
            if not (layer and layer.text):
                raise
            # No vision call ran: the layer as read, not an OCR result (its slot goes back).
            logger.warning("Scanned-PDF render failed; keeping the text layer")
            return replace(layer, render_failed=True)
        logger.warning("Scanned-PDF OCR timed out")
    except Exception:
        logger.warning("Scanned-PDF OCR failed", exc_info=True)
        if not rendered:
            return layer

    if rendered and not results:
        # Every page sent came back failed (an [empty] page is a result): nothing was read.
        raise OcrUnavailableError("No page of the scan was transcribed", layer)
    if layer:
        if embedded:
            # OCR saw the scan alone. Keep separately drawn captions even for a blank scan.
            for number, caption in layer.pdf_pages:
                if number in results and caption:
                    results[number] = (caption + "\n" + results[number]).strip()
        return pdf_excerpt(
            dict(layer.pdf_pages) | results,
            (set(layer.unread_pages) - results.keys()) | cut_short,
            total,
            chars,
            char_capped=layer.char_capped,
            page_capped=layer.page_capped or len(layer.unread_pages) > pages_limit,
            via_ocr=True,
        )
    return pdf_excerpt(
        results,
        (set(range(1, min(total, pages_limit) + 1)) - results.keys()) | cut_short,
        total,
        chars,
        page_capped=total > pages_limit,
        via_ocr=True,
    )


async def _transcribe(
    settings: Settings,
    images: dict[int, tuple[str, bytes]],
    results: dict[int, str],
    cut_short: set[int],
    budget: int,
    attempt: OcrAttempt | None,
) -> None:
    """Publish each page as it finishes. Retry exceptions once within the same call cap."""
    sem = asyncio.Semaphore(_OCR_CONCURRENCY)
    failed: list[int] = []

    async def read(number: int) -> None:
        async with sem:
            try:
                async with asyncio.timeout(settings.attachment_ocr_page_timeout_seconds):
                    if attempt is not None:
                        attempt.vision_started = True
                    text, short = await _ocr_one_page(settings, *images[number])
                # A retry's whole page clears its first try's cut-off one.
                if short:
                    cut_short.add(number)
                else:
                    cut_short.discard(number)
                if text == "":
                    results[number] = ""  # Explicit blank, distinct from a missing response.
                elif text and (clean := text.replace("\x00", "").strip()):
                    results[number] = clean
                else:
                    # A completion with no transcript read nothing: the retry may.
                    failed.append(number)
            except Exception:
                failed.append(number)
                logger.warning("OCR failed for page %s", number, exc_info=True)

    await gather_or_cancel(*(read(number) for number in images))
    if failed and len(images) < budget:
        await gather_or_cancel(*(read(number) for number in failed[: budget - len(images)]))
