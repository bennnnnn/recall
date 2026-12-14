"""The shape a message asks its picture to be: tall for a phone, wide for a screen.

"Make me a picture of a cat in scrubs, I want it as my lock screen" and then "can you make
it tall so it fits my phone screen" came back square twice, the second the same picture
again (the owner's long chat, 2026-12-13): the chat's picture never asked the provider for
a shape, though it takes one (``generation.AspectRatio``). The words name the shape of the
picture itself ("make it tall", "a wide version", "in landscape") or the screen it is for; a
word about what is in it ("a tall giraffe", "a cat with wide eyes", "Times Square") names no
shape, and a shape the message turns down ("wide, not tall") is not asked for. Anything else
stays the provider's square.
"""

from __future__ import annotations

import re

from app.modules.images.generation import AspectRatio

# What a shape word says of the picture itself: "make it tall", "it a bit wider", "the image
# taller", or "a tall version", "vertical format", "a square crop".
_PICTURE = r"(?:it|this|that|them|one|the\s+(?:picture|image|pic|photo|wallpaper|poster|drawing))"
_FRAME = (
    r"(?:version|one|format|frame|image|picture|pic|photo|crop|ratio|aspect|orientation|"
    r"shape|size|layout|banner|poster|wallpaper|flyer)"
)


# A verb that acts on the picture itself: "make it tall", never "give it wide eyes".
_RESHAPE = r"(?:make|made|turn|crop|resize|format|change|set|do|want|need|keep|get)"


def _of_the_picture(shape_word: str) -> str:
    return (
        rf"\b{_RESHAPE}\s+{_PICTURE}\s+(?:[a-z]+\s+){{0,2}}?{shape_word}\b"
        rf"|\b{shape_word}\s+{_FRAME}\b"
    )


# A shape turned down: "not tall", "not too wide", "no square", "don't make it tall", "I don't
# want it tall", "tall instead of wide" (the shape after "instead of" or "rather than").
_TURNED_DOWN = re.compile(
    r"\b(?:not|no|never)\s+(?:too\s+|so\s+|a\s+)?[a-z]+"
    r"|\b\w+n['\u2019]t\s+(?:\w+\s+){0,3}?(?:tall(?:er)?|wide(?:r)?|vertical|horizontal|square)\b"
    r"|\b(?:instead\s+of|rather\s+than)\s+(?:a\s+)?[a-z]+",
    re.IGNORECASE,
)

# A phone's screen, a story or a reel: tall. "Portrait" is the tall frame a painting of a
# person is drawn in too, so it gets the 3:4 a portrait has.
_TALL = re.compile(
    _of_the_picture(r"(?:tall(?:er)?|vertical(?:ly)?)")
    + r"|\b(?:lock\s*screen|home\s*screen|phone\s+(?:wallpaper|background|screen)|"
    r"wallpaper\s+for\s+(?:my\s+)?phone|(?:ig|instagram)\s+(?:story|reels?)|tik\s*tok|"
    r"(?:for|as)\s+(?:a|my)\s+reels?)\b",
    re.IGNORECASE,
)
_PORTRAIT = re.compile(r"\bportrait\s+(?:mode|orientation|format)\b|\bin\s+portrait\b", re.I)
# A computer's screen, a banner or a header: wide. "Landscape" as the frame, and as scenery
# too ("a mountain landscape"), which is drawn wide.
_WIDE = re.compile(
    _of_the_picture(r"(?:wide(?:r)?|horizontal(?:ly)?)")
    + r"|\b(?:widescreen|landscape|cover\s+photo|"
    r"(?:make|draw|create|design|generate|paint)\s+(?:me\s+)?(?:a|an|my)\s+(?:[a-z]+\s+){0,2}?"
    r"(?:banner|header)|(?:as|for)\s+(?:a|my)\s+(?:[a-z]+\s+)?(?:banner|header)|"
    r"(?:desktop|laptop|computer|pc|monitor)\s+(?:wallpaper|background|screen)|"
    r"youtube\s+thumbnail)\b",
    re.IGNORECASE,
)
_SQUARE = re.compile(
    _of_the_picture("square")
    + r"|\bsquare\s+(?:logo|icon|post)\b|\b(?:profile\s+(?:pic(?:ture)?|photo)|pfp|avatar|"
    r"app\s+icon)\b",
    re.IGNORECASE,
)


def asked_shape(text: str) -> AspectRatio | None:
    """The aspect ratio ``text`` asks its picture for, or None for the provider's own."""
    asked = _TURNED_DOWN.sub(" ", text)
    if _TALL.search(asked):
        return "9:16"
    if _PORTRAIT.search(asked):
        return "3:4"
    if _WIDE.search(asked):
        return "16:9"
    if _SQUARE.search(asked):
        return "1:1"
    return None
