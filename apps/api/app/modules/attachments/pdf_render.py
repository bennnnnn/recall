"""A PDF's pages as images, for vision OCR: what a document worker runs.

Sync and CPU-bound (pypdfium2, Pillow). Split from ``ocr`` so a worker imports only the
renderers, not the model client.
"""

from __future__ import annotations

import io
import logging
import math
from typing import Any

logger = logging.getLogger(__name__)

_JPEG_QUALITY = 70


# Matches Settings.attachment_ocr_max_page_pixels for direct callers.
DEFAULT_MAX_PAGE_PIXELS = 4_000_000


def render_pdf_pages_and_count(
    data: bytes,
    *,
    max_pages: int,
    scale: float,
    max_pixels: int = DEFAULT_MAX_PAGE_PIXELS,
) -> tuple[list[tuple[str, bytes] | None], int]:
    """Render pages and the document's page count (0 if unknown). Never raises. Only for a PDF
    pypdf could not read (one it reads has a text layer, and ``render_selected``): its embedded
    images, read by pypdf too, are no fallback."""
    try:
        return _render_with_pdfium(data, max_pages=max_pages, scale=scale, max_pixels=max_pixels)
    except Exception:
        logger.warning("PDF page render failed", exc_info=True)
        return [], 0


def _page_scale(width_pt: float, height_pt: float, scale: float, max_pixels: int) -> float:
    """``scale``, reduced so the rendered page stays within ``max_pixels``.

    The page size comes from the (untrusted) PDF, so a tiny file can declare
    a page that renders to gigabytes at a fixed scale.
    """
    area = width_pt * height_pt
    if max_pixels <= 0 or area <= 0:
        return scale
    if area * scale * scale <= max_pixels:
        return scale
    return math.sqrt(max_pixels / area)


def _render_with_pdfium(
    data: bytes,
    *,
    max_pages: int,
    scale: float,
    max_pixels: int = DEFAULT_MAX_PAGE_PIXELS,
) -> tuple[list[tuple[str, bytes] | None], int]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        total = len(pdf)
        page_count = min(total, max_pages)
        out: list[tuple[str, bytes] | None] = [None] * page_count
        for index in range(page_count):
            try:
                page = pdf[index]
                try:
                    out[index] = _jpeg(page, scale, max_pixels)
                finally:
                    page.close()
            except Exception:
                # Keep a hole so the following scans retain their actual page numbers.
                logger.warning("PDF render failed for page %s", index + 1, exc_info=True)
    finally:
        pdf.close()
    return out, total


def _embedded_images(
    data: bytes, numbers: tuple[int, ...], max_pixels: int
) -> dict[int, tuple[str, bytes]]:
    """Read a single embedded scan per page, keeping its one-based position.

    pypdf can return TIFF and JP2. Re-encode every scan under the same pixel
    ceiling as a rendered page. Never offer a single strip as the entire page.
    """
    from PIL import Image
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    out: dict[int, tuple[str, bytes]] = {}
    for number in numbers:
        try:
            page = reader.pages[number - 1]
            if len(page.images) != 1:
                continue
            with Image.open(io.BytesIO(page.images[0].data)) as image:
                ratio = min(1.0, math.sqrt(max_pixels / (image.width * image.height)))
                image.thumbnail(
                    (max(1, int(image.width * ratio)), max(1, int(image.height * ratio)))
                )
                if image.width * image.height > max_pixels:
                    continue
                buf = io.BytesIO()
                image.convert("RGB").save(buf, format="JPEG", quality=_JPEG_QUALITY)
                out[number] = ("image/jpeg", buf.getvalue())
        except Exception:
            logger.warning("No embedded image read on PDF page %s", number, exc_info=True)
    return out


def render_in_worker(
    data: bytes, max_pages: int, scale: float, max_pixels: int
) -> tuple[list[tuple[str, bytes] | None], int]:
    """``render_pdf_pages_and_count`` with positional arguments, as a pool job takes them."""
    return render_pdf_pages_and_count(data, max_pages=max_pages, scale=scale, max_pixels=max_pixels)


def render_selected(
    data: bytes,
    numbers: tuple[int, ...],
    scale: float,
    max_pixels: int,
) -> tuple[dict[int, tuple[str, bytes]], bool]:
    """Render just the requested one-based pages, keeping holes on failures. A PDF pdfium
    cannot open (pypdf read it: these pages come from its text layer) sends each page's
    embedded image instead. The flag marks images that omit the page's text layer."""
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
    except Exception:
        logger.warning("PDF render failed; sending embedded page images", exc_info=True)
        return _embedded_images(data, numbers, max_pixels), True
    out = {}
    try:
        for number in numbers:
            try:
                page = pdf[number - 1]
                try:
                    out[number] = _jpeg(page, scale, max_pixels)
                finally:
                    page.close()
            except Exception:
                logger.warning("PDF render failed for page %s", number, exc_info=True)
    finally:
        pdf.close()
    return out, False


def _jpeg(page: Any, scale: float, max_pixels: int) -> tuple[str, bytes]:
    width, height = page.get_size()
    bitmap = page.render(scale=_page_scale(width, height, scale, max_pixels))
    try:
        image = bitmap.to_pil().convert("RGB")
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=_JPEG_QUALITY)
        return "image/jpeg", buf.getvalue()
    finally:
        bitmap.close()
