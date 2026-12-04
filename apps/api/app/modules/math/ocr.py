"""Math-from-photo OCR: Mathpix transcription, Gemini when semantic.

High-confidence clean equations skip the vision LLM. Word problems, diagrams,
and low-confidence reads still go to vision-chat with the OCR text as a hint.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal

from app.core.config import Settings
from app.gateways import mathpix_gateway, mock_llm
from app.modules.math import image_extract as mie
from app.modules.math.reading import student_reading
from app.modules.math.schemas import MathImageExtract
from app.modules.math.solve.discrete import guess_variables
from app.modules.math.solve.extract_eq import (
    try_extract_equation_from_text,
    try_extract_equations_from_text,
    try_extract_inequality_from_text,
)

logger = logging.getLogger(__name__)

_VISION_CUES = (
    "integral",
    "derivative",
    "differentiate",
    "integrate",
    "limit",
    "graph",
    "shaded",
    "diagram",
    "triangle",
    "circle",
    "rectangle",
    "area",
    "perimeter",
    "mean",
    "median",
    "word problem",
)


@dataclass(frozen=True)
class MathOcrResult:
    extract: MathImageExtract | None
    display_text: str
    source: Literal["mathpix", "vision", "none"]
    confidence: float | None
    uncertain: bool


def extract_from_confirmed_reading(reading: str) -> MathImageExtract | None:
    """Parse a student-confirmed OCR line into a structured extract."""
    text = reading.strip()
    if not text or len(text) > 2000:
        return None
    pairs = try_extract_equations_from_text(text)
    if len(pairs) >= 2:
        variables = guess_variables(" ".join(f"{lhs} {rhs}" for lhs, rhs in pairs))
        first_lhs, first_rhs = pairs[0]
        return MathImageExtract(
            kind="system",
            lhs=first_lhs,
            rhs=first_rhs,
            equations=pairs[:4],
            variables=variables or ["x", "y"],
            found=True,
            source_text=text,
        )
    inequality = try_extract_inequality_from_text(text)
    if inequality is not None:
        lhs, rhs, comparator = inequality
        variables = guess_variables(f"{lhs} {rhs}")
        return MathImageExtract(
            kind="inequality",
            lhs=lhs,
            rhs=rhs,
            comparator=comparator,
            variables=variables or ["x"],
            found=True,
            source_text=text,
        )
    equation = try_extract_equation_from_text(text)
    if equation is not None:
        return MathImageExtract(
            kind="equation",
            lhs=equation.lhs,
            rhs=equation.rhs,
            variables=equation.variables,
            found=True,
            source_text=text,
        )
    return None


def _count_long_letter_runs(text: str) -> int:
    count = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i].isalpha():
            j = i + 1
            while j < n and text[j].isalpha():
                j += 1
            if j - i >= 4:
                count += 1
            i = j
        else:
            i += 1
    return count


def _contains_cue(folded: str, cue: str) -> bool:
    idx = folded.find(cue)
    while idx >= 0:
        before_ok = idx == 0 or not folded[idx - 1].isalpha()
        after = idx + len(cue)
        after_ok = after >= len(folded) or not folded[after].isalpha()
        if before_ok and after_ok:
            return True
        idx = folded.find(cue, idx + 1)
    return False


def transcription_needs_vision(text: str) -> bool:
    """True when OCR looks like prose, a diagram prompt, or calculus/geometry."""
    folded = text.casefold()
    if _count_long_letter_runs(text) >= 6:
        return True
    for cue in _VISION_CUES:
        if _contains_cue(folded, cue):
            return True
    return False


def read_mathpix_texts(source_text: str, latex_text: str) -> MathImageExtract | None:
    """The equation Mathpix's LaTeX states, unless its plain text or the LaTeX reads as
    prose, a diagram or calculus (each looked at once). Runs in the SymPy pool: the
    equation readers parse what the photo says."""
    if transcription_needs_vision(source_text):
        return None
    if latex_text != source_text and transcription_needs_vision(latex_text):
        return None
    return extract_from_confirmed_reading(latex_text)


async def _read_mathpix_off_loop(
    source_text: str, latex_text: str, settings: Settings
) -> MathImageExtract | None:
    """``read_mathpix_texts`` in the pool; a pool that gives up leaves the photo to vision."""
    from app.core.sympy_executor import run_sympy

    try:
        return await run_sympy(
            read_mathpix_texts,
            source_text,
            latex_text,
            timeout=settings.stem_solve_timeout_seconds,
        )
    except Exception as exc:
        logger.info("mathpix reading not read (%s)", type(exc).__name__)
        return None


def _empty(*, uncertain: bool = False) -> MathOcrResult:
    return MathOcrResult(
        extract=None,
        display_text="",
        source="none",
        confidence=None,
        uncertain=uncertain,
    )


def _from_extract(
    extract: MathImageExtract,
    *,
    source: Literal["mathpix", "vision"],
    display_text: str | None = None,
    confidence: float | None = None,
    uncertain: bool = False,
) -> MathOcrResult:
    # The turn shows the whole transcription, not an equation rebuilt from the
    # parse: a rebuilt one drops whatever the parse did not keep.
    shown = (
        display_text
        or student_reading(extract.source_text or "")
        or mie.camera_math_display_text(extract)
        or ""
    )
    return MathOcrResult(
        extract=extract,
        display_text=shown,
        source=source,
        confidence=confidence,
        uncertain=uncertain or not shown,
    )


@dataclass(frozen=True)
class _MathpixRead:
    """Mathpix's reading of a photo: its LaTeX for the parser, its plain text, its confidence."""

    text: str = ""
    source_text: str = ""
    confidence: float | None = None


async def _mathpix_ocr(
    settings: Settings, *, content_type: str, data: bytes
) -> mathpix_gateway.MathpixOcrResult | None:
    """Mathpix's OCR of the photo on its own timeout; None when it times out or has none."""
    mathpix: mathpix_gateway.MathpixOcrResult | None = None
    try:
        async with asyncio.timeout(settings.mathpix_timeout_seconds):
            mathpix = await mathpix_gateway.ocr_image(
                settings, content_type=content_type, data=data
            )
    except TimeoutError:
        logger.warning("mathpix ocr timed out")
    return mathpix


async def _certified_mathpix(read: _MathpixRead, settings: Settings) -> MathOcrResult | None:
    """Mathpix's reading when it parses with confidence enough to skip vision; None leaves
    the photo to vision."""
    parsed = await _read_mathpix_off_loop(read.source_text, read.text, settings)
    high_conf = read.confidence is None or read.confidence >= settings.mathpix_confidence_min
    if parsed is None or not parsed.found or not high_conf:
        return None
    if len(read.source_text) > 2000:
        return _empty(uncertain=True)
    parsed = parsed.model_copy(update={"source_text": read.source_text})
    return _from_extract(
        parsed,
        source="mathpix",
        display_text=student_reading(read.source_text)
        or mie.camera_math_display_text(parsed)
        or read.text,
        confidence=read.confidence,
    )


def _from_vision(vision: MathImageExtract, read: _MathpixRead, settings: Settings) -> MathOcrResult:
    """The vision reading, holding its visible source and Mathpix's when they differ."""
    source_text = (vision.source_text or read.source_text or read.text).strip()
    if not source_text:
        # A structured extract without the visible source cannot prove it
        # retained every printed condition. Decline rather than certify a
        # potentially partial reading.
        return _empty(uncertain=True)
    alternate_source_text = vision.alternate_source_text
    if read.source_text and read.source_text.strip() != source_text:
        if len(read.source_text) > 2000:
            return _empty(uncertain=True)
        alternate_source_text = read.source_text.strip()
    if vision.source_text != source_text or vision.alternate_source_text != alternate_source_text:
        vision = vision.model_copy(
            update={
                "source_text": source_text,
                "alternate_source_text": alternate_source_text,
            }
        )
    uncertain = bool(
        read.text
        and read.confidence is not None
        and read.confidence < settings.mathpix_confidence_min
    )
    return _from_extract(
        vision,
        source="vision",
        confidence=read.confidence,
        uncertain=uncertain,
    )


async def extract_math_from_image(
    settings: Settings,
    *,
    content_type: str,
    data: bytes,
) -> MathOcrResult:
    """Mathpix first when keyed; Gemini for semantic/ambiguous pages, each step on its own
    timeout."""
    if not data:
        return _empty()
    if mock_llm.should_mock_llm(settings):
        extract = MathImageExtract(
            lhs="2*x+3",
            rhs="7",
            variables=["x"],
            found=True,
            source_text="2*x+3=7",
        )
        return _from_extract(extract, source="vision")

    mathpix = await _mathpix_ocr(settings, content_type=content_type, data=data)
    read = _MathpixRead()
    if mathpix is not None:
        read = _MathpixRead(
            text=(mathpix.latex or mathpix.text).strip(),
            # Mathpix's styled LaTeX is best for the equation parser, while its
            # plain text is the complete OCR reading and can contain prose or a
            # domain that the equation-only LaTeX omits. Preserve both roles.
            source_text=(mathpix.text or mathpix.latex).strip(),
            confidence=mathpix.confidence,
        )
        certified = await _certified_mathpix(read, settings)
        if certified is not None:
            return certified

    vision = await mie.vision_extract_equation(
        settings,
        content_type=content_type,
        data=data,
        ocr_hint=read.source_text or read.text or None,
        timeout_seconds=settings.math_image_extract_timeout_seconds,
    )
    if vision is not None and vision.found:
        return _from_vision(vision, read, settings)
    if read.text:
        uncertain = read.confidence is None or read.confidence < settings.mathpix_confidence_min
        return MathOcrResult(
            extract=None,
            display_text=student_reading(read.source_text or read.text) or read.text,
            source="mathpix",
            confidence=read.confidence,
            uncertain=uncertain,
        )
    return _empty(uncertain=True)
