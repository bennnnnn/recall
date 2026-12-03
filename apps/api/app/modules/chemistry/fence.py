"""Post-stream chemistry fences.

A verified chemistry turn replaces model answer, scene, and structure
fences with the solver's copies before any math rewrite. SMILES
enrichment runs after that, on whatever ```smiles fences remain, and
must not raise into the stream.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from functools import partial

from app.modules.chemistry.block import VerifiedChemistry
from app.modules.chemistry.caption_names import caption_name, checked_name
from app.modules.chemistry.notation import typeset, typeset_json
from app.modules.chemistry.part_card import in_its_part
from app.modules.chemistry.schemas.scene import dump_scene
from app.modules.chemistry.smiles import (
    MAX_SMILES_LENGTH,
    MoleculeProperties,
    drawing_smiles,
    generate_3d_coordinates,
    validate_smiles,
)
from app.modules.chemistry.tex import chemistry_tex
from app.services.stem.answer_check import correction_line, stated_verdict
from app.services.stem.answer_fence import (
    ANSWER_FENCE_LANGS,
    answer_fence_value,
    land_answer_card,
    normalize_owned_fences,
    verified_answer_fence,
)
from app.services.stem.asked_value import asked_verdict
from app.services.stem.structure_captions import UNDRAWN, uncaptioned_fence
from app.services.text.md_fence_scan import (
    close_unclosed_fences,
    iter_closed_fences,
    map_closed_fences,
    strip_closed_fences,
)

logger = logging.getLogger(__name__)

_SMILES_PREFIX = re.compile(r"^smiles\s*:\s*", re.IGNORECASE)
# Limit how many fences we process to bound the work.
_MAX_SMILES_FENCES = 20
# 3D embed is expensive; validate all fences first, then attach 3D to a few.
_MAX_3D_FENCES = 2


def _candidate_lines(body: str) -> list[str]:
    return [
        line.strip()
        for line in body.split("\n")
        if line.strip() and not line.strip().startswith("#")
    ]


def _extract_smiles_from_fence(body: str) -> tuple[str | None, str]:
    """Pick a SMILES line from the bottom (mobile's parseChemistryFence).

    Returns ``(smiles, caption)``. Caption is every other non-comment line.
    If nothing validates, the last line is still returned so the caller can
    fail-closed.
    """
    lines = _candidate_lines(body)
    if not lines:
        return None, ""
    for idx in range(len(lines) - 1, -1, -1):
        raw = _SMILES_PREFIX.sub("", lines[idx], count=1).strip()
        if not raw or len(raw) > MAX_SMILES_LENGTH:
            continue
        try:
            props = validate_smiles(raw)
        except Exception as exc:
            # Not the line, nor the traceback: a validation error quotes its input.
            logger.info(
                "chemistry fence line validation failed: %s chars=%d", type(exc).__name__, len(raw)
            )
            continue
        if props.valid:
            caption = "\n".join(lines[:idx] + lines[idx + 1 :]).strip()
            return raw, caption
    last = _SMILES_PREFIX.sub("", lines[-1], count=1).strip()
    if not last:
        return None, ""
    # One past the phone's limit is returned too, so it fails closed: left as written, a
    # 600-character fence reached the phone, which refuses it.
    caption = "\n".join(lines[:-1]).strip()
    return last, caption


def _smiles_fence(smiles: str, caption: str = "") -> str:
    """One ```smiles fence: an optional caption line, then the SMILES the phone draws."""
    drawn = drawing_smiles(smiles)
    body = f"{caption}\n{drawn}" if caption else drawn
    return f"```smiles\n{body}\n```"


def _read_fence(body: str) -> tuple[MoleculeProperties | None, str]:
    """The validated molecule in a fence body and its caption; None when it cannot be read."""
    smiles, caption = _extract_smiles_from_fence(body)
    if smiles is None:
        return None, caption
    try:
        props = validate_smiles(smiles)
    except Exception as exc:
        # Its size and the error's class: the SMILES is what the user or model wrote, and a
        # traceback quotes it.
        logger.info(
            "chemistry fence validation failed: %s chars=%d", type(exc).__name__, len(smiles)
        )
        return None, caption
    if not props.valid:
        logger.info("replacing invalid SMILES fence chars=%d", len(smiles))
        return None, caption
    return props, caption


def _canonicalize_smiles_fence(body: str, named: Mapping[str, str] | None = None) -> str:
    """Validate and rewrite a fence body. Never generate 3D."""
    if _extract_smiles_from_fence(body)[0] is None:
        return f"```smiles\n{body}```\n"  # nothing to validate: leave the fence as written
    props, written = _read_fence(body)
    if props is None:
        return UNDRAWN
    # The caption is the structure's own formula and mass, and the written name only when the
    # app's data gives that name this structure: a model's "Caffeine" over ethanol's SMILES
    # was drawn, captioned, as caffeine, with a 3D ethanol under it (audit CHEM-04, 2026-11-13).
    parts = [checked_name(written, props.smiles, named)]
    if props.formula and props.molecular_weight > 0:
        parts += [typeset(props.formula), f"{props.molecular_weight:.2f} g/mol"]
    caption = " · ".join(part for part in parts if part) if parts[1:] else ""
    return _smiles_fence(props.smiles, caption) + "\n"


def written_names(text: str) -> list[str]:
    """The names a reply's valid structures are captioned with, as written. In the pool."""
    names: list[str] = []
    for lang in ("smiles", "chemistry"):
        for _start, _end, body in iter_closed_fences(text, lang):
            props, written = _read_fence(body)
            name = caption_name(written) if props is not None else None
            if name is not None:
                names.append(name)
    return names[:_MAX_SMILES_FENCES]


def _attach_molecule3d(body: str) -> tuple[str, bool]:
    """Return (```smiles fence + optional molecule3d, whether 3D was attached)."""
    props, caption = _read_fence(body)
    if props is None:
        return f"```smiles\n{body}```\n", False
    smiles_fence = _smiles_fence(props.smiles, caption)
    try:
        coords = generate_3d_coordinates(props.smiles)
        if coords.sdf:
            title = props.formula or caption or "Molecule"
            mol3d_fence = f"\n```molecule3d\n{coords.sdf.rstrip()}\n{title}\n```\n"
            return smiles_fence + mol3d_fence, True
    except Exception as exc:
        logger.info("3D SDF generation failed: %s chars=%d", type(exc).__name__, len(props.smiles))
    return smiles_fence + "\n", False


def enrich_chemistry_fences(content: str, named: Mapping[str, str] | None = None) -> str:
    """Validate and enrich all ```smiles / ```chemistry fences.

    Closed fences only (bare-backtick closer). An invalid SMILES goes with no line of its
    own (chat's ``owed_picture`` says, in the reply's language, that it was not drawn).
    Every closed fence is validated first; 3D SDF is attached only for the first
    ``_MAX_3D_FENCES`` valid molecules so one slow embed cannot skip stripping later invalid
    fences.
    """
    canonicalize = partial(_canonicalize_smiles_fence, named=named)
    # A fence past the cap is not checked, so its caption goes (``structure_captions``).
    content = map_closed_fences(
        content,
        "smiles",
        canonicalize,
        max_count=_MAX_SMILES_FENCES,
        leftover=partial(uncaptioned_fence, "smiles"),
    )
    content = map_closed_fences(
        content,
        "chemistry",
        canonicalize,
        max_count=_MAX_SMILES_FENCES,
        leftover=partial(uncaptioned_fence, "chemistry"),
    )
    mol3d_left = _MAX_3D_FENCES

    def _attach(body: str) -> str:
        nonlocal mol3d_left
        if mol3d_left <= 0:
            return f"```smiles\n{body.rstrip()}\n```\n"
        rewritten, used_3d = _attach_molecule3d(body)
        if used_3d:
            mol3d_left -= 1
        return rewritten

    return map_closed_fences(
        content,
        "smiles",
        _attach,
        max_count=_MAX_SMILES_FENCES,
    )


def enrich_chemistry_fences_worker(content: str, named: Mapping[str, str] | None = None) -> str:
    """Picklable entry for the process pool (positional args only)."""
    return enrich_chemistry_fences(content, named)


# Header line of a server ```answer fence whose body is chemistry text, not LaTeX
# (after ``verified: true`` when the card is marked).
CHEMISTRY_ANSWER_NOTATION = "notation: chemistry"

# Fences the solver owns on a verified chemistry turn. A model copy is removed
# and replaced from ChemistryResult so algebra finalization never rewrites it.
_OWNED_FENCE_LANGS = (
    "answer",
    "result",
    "final",
    "chem_scene",
    "smiles",
    "chemistry",
    "molecule",
    "molecule3d",
    "mol3d",
    "3dmol",
)


def _answer_body(answer: str, *, verbatim: bool) -> str:
    """One quantity's value is maths, as every subject's card is (``n(\\mathrm{H₂O}) =
    2.0\\,\\mathrm{mol}``, ``tex``); anything else (an equation, a name, a list) is
    chemistry text under ``notation: chemistry``, which no renderer reads as algebra."""
    value = answer.strip()
    tex = None if verbatim or "\n" in value else chemistry_tex(value)
    if tex is not None:
        return tex
    body = value if verbatim else typeset(value)
    return f"{CHEMISTRY_ANSWER_NOTATION}\n{body}"


def format_chemistry_answer_fence(
    answer: str, *, verbatim: bool = False, marked: bool = False
) -> str:
    """Answer fence the math renderer must not typeset as algebra.

    The answer is ASCII from the solver; the reader sees it typeset (H₂O, Fe²⁺, →) unless
    it carries SMILES or atom labels. ``marked`` adds the server's ``verified: true``
    line; a direct reply gets it when it is sent, the post-stream pass writes it here.
    """
    body = _answer_body(answer, verbatim=verbatim)
    return verified_answer_fence(body) if marked else f"```answer\n{body}\n```"


def _solver_fences(verified: VerifiedChemistry, *, marked: bool = False) -> list[str]:
    result = verified.result
    fences: list[str] = []
    answer = result.answer.strip()
    if answer:
        fences.append(
            format_chemistry_answer_fence(answer, verbatim=result.verbatim, marked=marked)
        )
    for drawn in (result.scene, *result.more_scenes):
        if drawn is None:
            continue
        scene = dump_scene(drawn)
        payload = json.dumps(scene if result.verbatim else typeset_json(scene), ensure_ascii=False)
        fences.append(f"```chem_scene\n{payload}\n```")
    smiles = (result.structure_smiles or "").strip()
    if smiles:
        fences.append(_smiles_fence(smiles))
    return fences


def solver_cards(verified: object) -> tuple[str, ...]:
    """The fences chemistry writes for the block: its answer card, scenes and structure."""
    return tuple(_solver_fences(verified)) if isinstance(verified, VerifiedChemistry) else ()


def _strip_owned_fences(content: str) -> str:
    cleaned = normalize_owned_fences(content, ANSWER_FENCE_LANGS)
    for language in _OWNED_FENCE_LANGS:
        cleaned = strip_closed_fences(cleaned, language)
    return cleaned.strip()


_BARE_ANSWER = re.compile(
    r"^(?:(?:the|its)\s+)?[A-Za-zΔ\[\]+\-°/%' ]{0,40}?(?:=|is|equals)\s*[-+]?\d.*$",
    re.IGNORECASE,
)
_EXPLAINS = re.compile(r"\b(?:because|since|therefore|which|so)\b", re.IGNORECASE)


def _bare_answer_line(line: str) -> bool:
    """A one-line number, whether it repeats the verified answer or replaces it."""
    text = line.strip().strip("*_`")
    if not text or len(text) > 80 or _EXPLAINS.search(text):
        return False
    return _BARE_ANSWER.match(text) is not None


def _without_one_line_answer(prose: str) -> str:
    """Drop a photo line that is only a number. Keep a longer explanation and the fence."""
    text = prose.strip()
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) == 1 and _bare_answer_line(lines[0]):
        return ""
    return text


def assemble_chemistry_reply(
    prose: str,
    verified: VerifiedChemistry,
    *,
    marked: bool = False,
    correction: str | None = None,
) -> str:
    """Prose plus the solver's answer, scene, and structure. One blank line between.

    ``correction`` (a line saying the verified value) goes directly above the card.
    A marked card lands under the reply's **Answer** heading in place of the
    model's own final line.
    """
    fences = _solver_fences(verified, marked=marked)
    answer = verified.result.answer.strip()
    if marked and answer:
        body = _answer_body(answer, verbatim=verified.result.verbatim)
        prose = land_answer_card(prose.strip(), body, above=correction)
        fences, correction = fences[1:], None  # the card is the first solver fence
    parts = [prose.strip(), correction or "", *fences]
    body = "\n\n".join(part for part in parts if part).strip()
    return f"{body}\n" if body else ""


# A card's symbol: M of "M(CO₂) = 44.01 g/mol", pH, n.
_CARD_SYMBOL = re.compile(r"^\s*(?:\\mathrm\{)?([A-Za-z]{1,2})(?![A-Za-z])")


def _contradicted(prose: str, verified: VerifiedChemistry) -> bool:
    """The Answer writes one value against the card's own symbol (its species or none:
    "M = 28.01 g/mol" for M(CO₂)), and it is another than the card's."""
    body = _answer_body(verified.result.answer.strip(), verbatim=verified.result.verbatim)
    label = answer_fence_value(body).partition("=")[0]
    head = _CARD_SYMBOL.match(label)
    asked = (label.strip(), head.group(1)) if head and label.strip() else ()
    return asked_verdict(prose, body, asked) == "conflict"


def _correction(prose: str, verified: VerifiedChemistry) -> str | None:
    """One line when the prose's own final value differs from the verified answer."""
    answer = verified.result.answer.strip()
    if not answer:
        return None
    body = _answer_body(answer, verbatim=verified.result.verbatim)
    if stated_verdict(prose, body) != "conflict":
        return None
    return correction_line(body)


def validate_chemistry_fences(
    content: str, verified: object | None = None, *, correct: bool = True
) -> str:
    """Drop model answer/scene/structure fences and append the solver's copies.

    ``correct`` adds a correction line above the card when the prose states a
    different final value; the server never corrects its own (instant) text.
    """
    if not isinstance(verified, VerifiedChemistry):
        return content
    # An unclosed model fence would swallow the solver fences appended below it.
    prose = _without_one_line_answer(_strip_owned_fences(close_unclosed_fences(content)))
    answer = verified.result.answer.strip()
    if correct and answer and _contradicted(prose, verified):
        # The Answer gives the card's own quantity one other value: the reply keeps it, with
        # no check and no solver picture (``math/fence_conflict.py``).
        return land_answer_card(prose.strip(), None)
    if answer:
        # A reply in parts: the card under the part it answers, each other part its own
        # card (``part_card``), never the last part's heading (walkthrough B4, 2026-12-02).
        body = _answer_body(answer, verbatim=verified.result.verbatim)
        fences = _solver_fences(verified, marked=True)
        landed = in_its_part(prose, body, fences[1:])
        if landed is not None:
            return f"{landed.strip()}\n"
    correction = _correction(prose, verified) if correct else None
    return assemble_chemistry_reply(prose, verified, marked=True, correction=correction)


def replace_unclosed_chemistry_fences_safe(content: str, verified: object | None) -> str:
    """Chemistry-owned fallback. Never hand the turn to math graph recovery."""
    closed = close_unclosed_fences(content)
    try:
        return validate_chemistry_fences(closed, verified=verified)
    except Exception:
        logger.exception("chemistry fence recovery failed")
        cleaned = _strip_owned_fences(closed)
        if isinstance(verified, VerifiedChemistry) and verified.result.answer.strip():
            answer = format_chemistry_answer_fence(
                verified.result.answer, verbatim=verified.result.verbatim, marked=True
            )
            parts = [cleaned, answer]
            body = "\n\n".join(part for part in parts if part).strip()
            return f"{body}\n" if body else ""
        return cleaned
