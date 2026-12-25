"""What a shared link keeps of a chat: each message as its reader sees it, nothing more.

A user message is the words they typed. The server stores each attachment after them
(``[Image: /attachments/…]``, ``[File: /attachments/…]`` and a file's extracted text,
``models/orm/chat.py``'s ``MESSAGE_SEARCH_TEXT_SQL`` reads them the same way); a link
keeps none of that, nor the words the scanner read off a photo, only a ``[photo]`` or
``[file]`` line where each one was. A reply's
pictures are ``[photo]`` lines too, and its control cards (a reminder, a settings change,
the To-do button, its web sources) go. System rows never leave.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.services.subject_scan import without_photo_reading
from app.services.text.md_fence_scan import iter_fences

# The lines a link holds where a photo or a file was; the page and the phone word them.
PHOTO_LINE = "[photo]"
FILE_LINE = "[file]"

_IMAGE_MARKER = "[Image:"
_FILE_MARKER = "[File:"
_ATTACHMENT_PATH = " /attachments/"

# Cards that act on the sharer's account or carry the turn's data, never content: the
# phone's control fences (``isControlFenceLang`` in ``apps/mobile/lib/fence/registry.ts``)
# and the reply's web sources.
HIDDEN_FENCE_LANGS = frozenset(
    {
        "reminder",
        "calendar_proposal",
        "places",
        "settings_proposal",
        "reminder_proposal",
        "todo_link",
        "photo",
        "sources",
    }
)


def _is_marker(line: str, head: str) -> bool:
    stripped = line.strip()
    return stripped.startswith(head) and stripped.endswith("]")


def _is_attachment_line(line: str) -> bool:
    """The server's ``[Image: /attachments/…]`` or ``[File: /attachments/…]`` line."""
    stripped = line.strip()
    return (
        stripped.startswith((_IMAGE_MARKER, _FILE_MARKER))
        and stripped.endswith("]")
        and _ATTACHMENT_PATH in stripped
    )


def user_text(content: str) -> str:
    """The words the user typed, then a line for each photo and file they sent."""
    lines = content.split("\n")
    first = next((i for i, line in enumerate(lines) if _is_attachment_line(line)), len(lines))
    attached = lines[first:]
    photos = sum(
        1 for line in attached if _is_attachment_line(line) and _is_marker(line, _IMAGE_MARKER)
    )
    files = sum(
        1 for line in attached if _is_attachment_line(line) and _is_marker(line, _FILE_MARKER)
    )
    # The scanner writes what it read off the photo under its caption: the photo's text, not theirs.
    kept = without_photo_reading("\n".join(lines[:first])).strip()
    return "\n".join(part for part in (kept, *[PHOTO_LINE] * photos, *[FILE_LINE] * files) if part)


def _without_hidden_fences(text: str) -> str:
    pieces: list[str] = []
    cursor = 0
    for fence in iter_fences(text):
        if fence.lang in HIDDEN_FENCE_LANGS:
            pieces.append(text[cursor : fence.start])
            cursor = fence.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def reply_text(content: str) -> str:
    """The reply without its control cards, each picture a ``[photo]`` line."""
    lines = [
        PHOTO_LINE if _is_marker(line, _IMAGE_MARKER) else line
        for line in _without_hidden_fences(content).split("\n")
    ]
    return "\n".join(lines).strip()


def shared_messages(rows: Iterable[tuple[str, str]]) -> list[dict[str, str]]:
    """``(role, content)`` rows, oldest first, as a link keeps them (``{"role", "content"}``,
    the role ``user`` or ``assistant``); empty ones go."""
    kept: list[dict[str, str]] = []
    for role, content in rows:
        if role == "user":
            kept_text = user_text(content)
            if kept_text:
                kept.append({"role": "user", "content": kept_text})
        elif role == "assistant":
            kept_text = reply_text(content)
            if kept_text:
                kept.append({"role": "assistant", "content": kept_text})
    return kept
