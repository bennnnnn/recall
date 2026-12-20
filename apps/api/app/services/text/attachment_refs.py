"""The lines a stored message holds for its pictures and files, not for its words:
``[Image: /attachments/<id>/file]``, ``[File: …]`` and the server's notes beside a file.

Shared by the attachments module, which writes them, and by readers that want only what
a message says (a chat title; the answer-ready push, which shows only what the user typed).
Linear line scans, no regex on message bodies.
"""

from __future__ import annotations


def is_image_marker_line(line: str) -> bool:
    s = line.strip()
    return s.startswith("[Image:") and s.endswith("]") and len(s) > len("[Image:]")


def is_file_ref_line(line: str) -> bool:
    s = line.strip()
    return s.startswith("[File:") and s.endswith("]") and len(s) > len("[File:]")


# The server's own notes beside a file ("[File attached: application/zip. Recall can't read
# this file type yet — tell the user…]", "[File note: only the first 30 pages…]"): words
# for the model, never the user's.
_SERVER_NOTE_PREFIXES = ("[File attached:", "[File note:")


def is_server_note_line(line: str) -> bool:
    s = line.strip()
    return s.startswith(_SERVER_NOTE_PREFIXES) and s.endswith("]")


def without_attachment_refs(text: str) -> str:
    """The message without its ``[Image: …]`` and ``[File: …]`` path lines and the server's
    notes beside a file; a file's text stays.

    A reader that wants what the message is about (the chat title) gets the file's words,
    not a storage path in their place, nor a note that invites "Unsupported file".
    """
    lines = [
        line
        for line in text.splitlines()
        if not (is_image_marker_line(line) or is_file_ref_line(line) or is_server_note_line(line))
    ]
    return "\n".join(lines).strip()


def typed_words(text: str) -> str:
    """Only what the user typed: the caption, which a stored message holds before its first
    ``[Image: …]`` or ``[File: …]`` line (``_with_attachment_markers``); "" for a picture or
    file sent alone. A file's header and text, pasted or extracted, follow that line and are
    never the user's typed words."""
    lines: list[str] = []
    for line in text.splitlines():
        if is_image_marker_line(line) or is_file_ref_line(line):
            break
        lines.append(line)
    return "\n".join(lines).strip()
