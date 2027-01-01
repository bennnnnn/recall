"""Finalize passes for the server's part of a multi-part reply.

"Draw a cat wearing a hat and also explain black holes": the
picture drawn beside the answer goes above it, or a line says why it could not.
``chat/finalize/finalize_passes.py`` lists them in order. Both commit the text: ``done``
carries what they added, so a later pass's failure keeps it. Each request the model
answered in its own section is set off from the next by a hairline.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.modules.chat.drawn_picture import app_draws_the_picture
from app.modules.chat.figure_answers import with_found_values
from app.modules.chat.finalize.finalize_subjects import fallback_text
from app.modules.chat.finalize.request_sections import label_sections
from app.modules.chat.turn_prep.reading import plan_of
from app.modules.images.reply_picture import ReplyPicture
from app.services.part.place import part_around, pictures_follow_parts, pictures_under_cards
from app.services.stem.question_parts import labelled_parts_by_label
from app.services.text.md_fence_scan import line_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState


async def attach_reply_picture(state: FinalizeState) -> str:
    """The picture above the reply. A stopped reply draws nothing (its slot comes back), and
    neither does one whose picture the app draws itself (``drawn_picture``): the circuit
    the solve drew is the circuit asked for, never a painting of one above it."""
    ctx = state.ctx
    picture = ctx.reply_picture
    if not isinstance(picture, ReplyPicture):
        return state.text
    stopped = state.should_cancel is not None and state.should_cancel()
    if state.was_cancelled or stopped or app_draws_the_picture(ctx):
        picture.cancel()
        return state.text
    text, ids = await picture.attach(state.text)
    # After the answer photo's pass, which sets the list: the picture is linked beside it.
    ctx.answer_photo_ids = [*ctx.answer_photo_ids, *ids]
    state.committed = fallback_text(text, server_text=state.server_text)
    return text


# "### Weather in Paris": one request's section. "---": the hairline between two.
_SECTION = re.compile(r"^#{2,3}\s+\S")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")


def divide_request_sections(state: FinalizeState) -> str:
    """A message that asks several things: a hairline between the requests' sections."""
    settings = state.settings
    plan = plan_of(state.ctx.user_message_content, settings)
    if not plan.several_requests:
        return state.text
    return label_sections(state, divide_sections(state.text))


def divide_sections(text: str) -> str:
    """``---`` before every section heading but the first, unless one is there already."""
    out: list[str] = []
    seen = False
    for line, fence in zip(text.split("\n"), line_fences(text), strict=True):
        if fence is None and _SECTION.match(line):
            previous = next((kept for kept in reversed(out) if kept.strip()), "")
            if seen and not _RULE.match(previous):
                # A blank line first: "text" then "---" is a heading in markdown.
                out.extend(["", "---", ""] if out and out[-1].strip() else ["---", ""])
            seen = True
        out.append(line)
    return "\n".join(out)


def place_pictures_by_part(state: FinalizeState) -> str:
    """A question in lettered parts: each picture that one part's values belong to, right
    after that part is answered rather than with the others under the reply (owner,
    2026-11-21). Every picture is attached and every card landed by now: a picture the
    drawing pass placed by its part, before the cards, now follows that part's card."""
    parts = labelled_parts_by_label(state.ctx.user_message_content or "")
    drawing = state.ctx.drawing
    text = pictures_under_cards(state.text, drawing.placed if drawing is not None else [])
    text = pictures_follow_parts(text, parts)
    if text != state.text:
        state.committed = fallback_text(text, server_text=state.server_text)
    return text


def label_found_values(state: FinalizeState) -> str:
    """Each picture drawn for this turn, labelled with what the reply finds for it: last, so
    its label is the card's value as it is saved (a formal answer may have corrected it), and
    only from the part it stands under."""
    ctx, text = state.ctx, state.text
    drawn = [*(ctx.drawing.fences if ctx.drawing is not None else []), *ctx.figure_fences]
    for fence in drawn:
        at = text.find(fence)
        if at >= 0:
            labelled = with_found_values(fence, part_around(text, at))
            text = text[:at] + labelled + text[at + len(fence) :]
    if text != state.text:
        state.committed = fallback_text(text, server_text=state.server_text)
    return text
