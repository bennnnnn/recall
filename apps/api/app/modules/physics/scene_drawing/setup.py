"""The physics readers' own reading of a question's setup, which a described scene must
agree with.

``extract_physics_intent`` is the reader the solvers and the STEM sweep trust: it reads a
launch's height and direction, a collision's type and which body moves, the media a ray
passes between, the planet an orbit goes round. A question in parts is read part by part
as its solve reads it (``split_parts.part_readings``). A scene is drawn only from one of
these readings; a setup no reader reads is not drawn.

A request to see the picture is no part of the setup: the picture answers it. A solve
declines a question that also asks to draw ("Find the angle of refraction and draw the
ray."), as its card would not finish it, and so its setup went unread and its picture
undrawn (STEM round, 2026-12-06). The question is read again without its requests to
draw, sketch or plot.
"""

from __future__ import annotations

import re

from app.modules.physics.ask import quantity_questions
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.question_split import MAX_PARTS
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.split_parts import part_readings

# Readings at most: a question in eight parts is read twice per part.
_MAX_READINGS = 17

# A request to draw, sketch or plot what the question sets up, to the end of its clause: its
# sentence's end, or an "and" that goes on to ask something else ("Draw the circuit and find
# the current"). Its object is a few words with no preposition and no colon: "Draw its path
# on the Moon", "with air drag", "including drag" or "Draw the circuit: a 6 V battery ..."
# states the setup, and stays.
_CONDITION = (
    r"(?:on|in|into|with|without|at|for|from|to|of|under|over|by|through|across|inside|near"
    r"|when|if|where|as|including|includes?|ignoring|neglecting|assuming|using|accounting"
    r"|considering|allowing|taking)"
)
_PICTURE_REQUEST = re.compile(
    # Blanks open where their run does (quadratic from each of a long run, the regex scan of
    # 2026-12-14).
    r"(?:,?(?<![ \t])[ \t]+(?:and|also|then)[ \t]+)?\b(?:please[ \t]+)?(?:draw|sketch|plot)\b"
    rf"(?:[ \t]+(?!{_CONDITION}\b)[\w'-]+){{0,4}}"
    r"(?=,?[ \t]+and[ \t]+(?:also[ \t]+)?(?:find|calculate|work[ \t]+out|determine|compute"
    r"|state|give|what|how)\b|[ \t]*(?:[.?!;](?!\d)|\n|$))",
    re.IGNORECASE,
)
# What a request at a sentence's start leaves: "and find the total distance".
_LEFT_AND = re.compile(r"(^|[.?!;\n][ \t]*),?[ \t]*and[ \t]+(?:also[ \t]+)?(\w)", re.IGNORECASE)


# A playback window at the end of an instruction. Matching the entire suffix keeps
# events such as "at 1 s a second ball hits it" in the setup checked by the reader.
_SECONDS = r"(?:\d+(?:\.\d+)?|\.\d+)[ \t]*(?:seconds?|secs?|s)\b"
_FALL_WINDOW = re.compile(
    r"\b(?:show|animate)\s+(?:its|the\s+ball's)\s+motion\s+(?:during|for)\s+the\s+first\s+"
    rf"(?P<first>second|{_SECONDS})[.!?]?\s*$"
    r"|\bshow\s+(?:where\s+(?:it|the\s+ball)\s+is|its\s+position)\s+at\s+"
    rf"(?P<times>{_SECONDS}(?:\s*(?:,\s*(?:and\s+)?|and\s+)(?:at\s+)?{_SECONDS})*)[.!?]?\s*$",
    re.IGNORECASE,
)


def fall_window_seconds(text: str) -> float | None:
    """Last requested instant, including a first second stated in words."""
    match = _FALL_WINDOW.search(text)
    return float(_last_time(match)) if match else None


def _last_time(match: re.Match[str]) -> str:
    times = re.findall(r"\d+(?:\.\d+)?|\.\d+", match.group())
    return max(times, key=float) if times else "1"


def fall_window_question(text: str) -> str:
    """Translate viewing times into the position reader's own question for drawing only."""
    match = _FALL_WINDOW.search(text)
    if match is None:
        return text
    last = _last_time(match)
    return f"{text[: match.start()]} Find its position after {last} s."


def without_picture_requests(text: str) -> str:
    """``text`` without its requests to draw, sketch or plot."""
    out = _PICTURE_REQUEST.sub("", text)
    if out == text:
        return text
    out = _LEFT_AND.sub(lambda m: m.group(1) + m.group(2).upper(), out)
    out = re.sub(r"[ \t]+([.?!;,])", r"\1", re.sub(r"[ \t]{2,}", " ", out))
    # A request that was its own sentence leaves its full stop behind.
    out = re.sub(r"([.?!;])(?:[ \t]*[.?!;])+", r"\1", out)
    return re.sub(r"^[\s.?!;,]+", "", out).strip()


def setup_readings(text: str) -> list[PhysicsIntent]:
    """The readings of ``text`` the physics reader makes: the whole question, then each
    of its parts; then the question without its requests to see a picture."""
    readings: list[PhysicsIntent] = []
    texts = [text, *part_readings(text)][:_MAX_READINGS]
    plain = without_picture_requests(text)
    if plain != text and plain:
        texts.append(plain)
    for reading in texts:
        intent = extract_physics_intent(reading)
        if intent is not None and intent.physics_op:
            readings.append(intent)
    # A single setup can ask for several quantities under one verb. Use
    # the ordinary readers, keeping every given, only if the full read failed.
    if not readings and len(texts) <= 2:
        for question in quantity_questions(text, MAX_PARTS):
            intent = extract_physics_intent(question)
            if intent is not None and intent.physics_op:
                readings.append(intent)
    return readings
