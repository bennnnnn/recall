"""A text read aloud without its emoji.

Kokoro reads an emoji by its name: "Great job 🎉" played as "Great job party popper", a list
of fruit as "Tomato… Direct hit…", and 🌱 in a Spanish reply as "planta joven" (2026-12-01,
the audio sent back through ``/speech/transcribe``). tts-1 skips them. So every Listen clip,
whatever voice reads it and whichever phone sent it, loses them before a provider sees it.

Gone: pictographs (the emoji blocks, the dingbats and miscellaneous symbols, flags), any symbol
asked to show as an emoji (``↔️``, ``©️``), and what builds one: variation selectors, skin
tones, the joiner of a family, a flag's tags. A keycap reads as its digit ("1️⃣" is "1"); a
``#️⃣`` or ``*️⃣`` goes, and 🔟 is "10". Kept: letters in every script (Ethiopic, Devanagari),
digits, ``°``, ``%``, ``±``, maths arrows and signs, ``©`` and ``™`` written plainly, and the
dingbat digits ❶ to ➓.

The sentence stays one: the space before an emoji goes with it ("Done 🎉." is "Done."), one
between words stays ("Great🎉job" is "Great job"), and a sentence that was only emoji goes
with its stop ("Great job. 🎉. Next" is "Great job. Next"), so clips still split at sentences.

The phone strips the same before it splits a reply into clips (``lib/emoji.ts``);
``docs/fixtures/spoken_emoji_cases.json`` holds both to the same cases.
"""

from __future__ import annotations

import re

# Pictographs a voice reads by name. U+2776-2793 (the dingbat digits) are numbers, kept.
_PICTOGRAPHS = (
    "\U00002139\U0000231a\U0000231b\U00002328\U000023cf"
    "\U000023e9-\U000023f3\U000023f8-\U000023fa\U000024c2"
    "\U000025aa\U000025ab\U000025b6\U000025c0\U000025fb-\U000025fe"
    "\U00002600-\U00002775\U00002794-\U000027bf\U00002934\U00002935"
    "\U00002b05-\U00002b07\U00002b1b\U00002b1c\U00002b50\U00002b55"
    "\U00003030\U0000303d\U00003297\U00003299"
    "\U0001f000-\U0001faff"
)
# What builds an emoji: variation selectors, the joiner, the keycap mark, skin tones, tags.
_BUILDERS = "\U0000fe0e\U0000fe0f\U0000200d\U000020e3\U0001f3fb-\U0001f3ff\U000e0020-\U000e007f"
# One emoji: a pictograph, a # or * keycap, or any other symbol asked to show as one
# (U+FE0F), with its builders.
_ONE = rf"(?:[{_PICTOGRAPHS}]|[#*]\U0000fe0f?\U000020e3|[^\s\w]\U0000fe0f)[{_BUILDERS}]*"
# A run of emoji, with the spaces between them ("🎉 🎈 🥳").
_EMOJI_RUN = re.compile(rf"{_ONE}(?:[ \t]*{_ONE})*")
# A digit's keycap reads as the digit; 🔟 as 10.
_KEYCAP = re.compile("([0-9])\U0000fe0f?\U000020e3")
_KEYCAP_TEN = "\U0001f51f"

_SPACE = " \t"
# A sentence's or a clause's stop: after an emoji it stays; after nothing, it goes too.
# The ellipsis; CJK's full stop, ! and ?; Ethiopic's full stop, comma and semicolon.
_STOPS = frozenset(".!?,;:\U00002026\U00003002\U0000ff01\U0000ff1f\U00001362\U00001363\U00001364")
# A closing mark takes no space before it ("(🎉)" leaves "()", not "( )").
_CLOSERS = frozenset(")]}\U000000bb\U0000201d\U00002019\"'")


def _space_between(last: str, following: str) -> str:
    """A space where an emoji stood between two words; none at a line's edge or before a stop."""
    if not last or last.isspace():
        return ""
    if not following or following.isspace() or following in _CLOSERS or following in _STOPS:
        return ""
    return " "


def without_emoji(text: str) -> str:
    """``text`` with its emoji taken out and its sentences still whole (module docstring)."""
    text = _KEYCAP.sub(r"\1", text.replace(_KEYCAP_TEN, "10"))
    if not _EMOJI_RUN.search(text):
        return text
    pieces: list[str] = []
    last = ""
    pos = 0
    for match in _EMOJI_RUN.finditer(text):
        before = text[pos : match.start()].rstrip(_SPACE)
        if before:
            pieces.append(before)
            last = before[-1]
        after = match.end()
        while after < len(text) and text[after] in _SPACE:
            after += 1
        stop_end = after
        while stop_end < len(text) and text[stop_end] in _STOPS:
            stop_end += 1
        # "Done 🎉." keeps its stop; "Great job. 🎉." (a sentence of emoji alone) does not.
        if stop_end > after and last and not last.isspace() and last not in _STOPS:
            pieces.append(text[after:stop_end])
            last = text[stop_end - 1]
        space = _space_between(last, text[stop_end : stop_end + 1])
        if space:
            pieces.append(space)
            last = space
        pos = stop_end
    pieces.append(text[pos:])
    return "".join(pieces)
