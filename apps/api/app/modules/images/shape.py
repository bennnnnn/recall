"""The shape a message asks its picture to be: tall for a phone, wide for a screen.

"Make me a picture of a cat in scrubs, I want it as my lock screen" and then "can you make
it tall so it fits my phone screen" came back square twice, the second the same picture
again (the owner's long chat, 2026-12-13): the chat's picture never asked the provider for
a shape, though it takes one (``generation.AspectRatio``). The words name the shape or the
screen it is for; anything else stays the provider's square.
"""

from __future__ import annotations

import re

from app.modules.images.generation import AspectRatio

# A phone's screen, a story or a reel: tall. "Portrait" is the tall frame a painting of a
# person is drawn in too, so it gets the 3:4 a portrait has.
_TALL = re.compile(
    r"\b(?:tall(?:er)?|vertical(?:ly)?|lock\s*screen|home\s*screen|phone\s+(?:wallpaper|"
    r"background|screen)|wallpaper\s+for\s+(?:my\s+)?phone|(?:ig|instagram)\s+story|"
    r"tik\s*tok|reels?)\b",
    re.IGNORECASE,
)
_PORTRAIT = re.compile(r"\bportrait\s+(?:mode|orientation|format)\b|\bin\s+portrait\b", re.I)
# A computer's screen, a banner or a header: wide. "Landscape" as the frame, and as scenery
# too, which is drawn wide.
_WIDE = re.compile(
    r"\b(?:wide(?:r)?|widescreen|horizontal(?:ly)?|landscape|banner|header|cover\s+photo|"
    r"(?:desktop|laptop|computer|pc|monitor)\s+(?:wallpaper|background|screen)|"
    r"youtube\s+thumbnail)\b",
    re.IGNORECASE,
)
_SQUARE = re.compile(r"\b(?:square|profile\s+(?:pic(?:ture)?|photo)|pfp|avatar|icon)\b", re.I)


def asked_shape(text: str) -> AspectRatio | None:
    """The aspect ratio ``text`` asks its picture for, or None for the provider's own."""
    if _TALL.search(text):
        return "9:16"
    if _PORTRAIT.search(text):
        return "3:4"
    if _WIDE.search(text):
        return "16:9"
    if _SQUARE.search(text):
        return "1:1"
    return None
