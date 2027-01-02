"""A request to see something: "draw it", "graph the curve", "show it", "a picture of it".

Only the words are read here. A request whose object is a pronoun names nothing of its own;
what "it" is, is read from the chat by a model (``chat.decision.referent_read``), never by a word
rule: an ordinary follow-up ("what is the domain?", "wow") is no new subject, and a word
list that guessed otherwise drew nothing after it.
"""

from __future__ import annotations

import re

from app.services.text.text_normalize import collapse_ws

# "Draw it", "graph this", "can you plot that please", "animate it": a request to see the
# subject. A motion is seen moving ("animate it", "simulate it", live STEM round 2026-12-17:
# "animate it" after a solved problem was no request to see it, and got "I couldn't draw this
# diagram").
_STILL_VERBS = (
    "graph",
    "plot",
    "sketch",
    "draw",
    "visualize",
    "visualise",
    "chart",
    "illustrate",
)
_MOTION_VERBS = ("animate", "simulate")
_SEE_VERBS = (*_STILL_VERBS, *_MOTION_VERBS)
_POLITE_PREFIXES = ("please ", "can you ", "could you ")
# The objects that name nothing: the subject is one the chat named.
_PRONOUN_OBJECTS = frozenset({"", "it", "this", "that"})
# "Show it", "can I see it", "a picture of it": asked to be shown, in words a photo lookup
# uses too. Live (2026-11-09) "show it" after sin(x) searched photos for "it". "Give me
# that" and "send me that" accept an offer, and stay out.
_SHOW_LEADS = (
    "show me ",
    "show us ",
    "show ",
    "let me see ",
    "can i see ",
    "could i see ",
    "may i see ",
    "i want to see ",
)
_PICTURE_OF = re.compile(
    r"(?:(?:a|an|the) )?(?:picture|photo|image|pic|drawing|diagram|sketch|graph|plot|animation"
    r"|simulation) of "
)


def _without_politeness(lower: str) -> str:
    text = lower
    changed = True
    while changed:
        changed = False
        if text.startswith("please "):
            text = text[7:].strip()
            changed = True
        if text.endswith(" please"):
            text = text[:-7].strip()
            changed = True
        for prefix in _POLITE_PREFIXES:
            if text.startswith(prefix):
                text = text[len(prefix) :].strip()
                changed = True
                break
    return text


def see_request_object(line: str) -> str | None:
    """What a request to see names: "" for the verb alone ("Plot"), "it" for "draw it",
    "the curve" for "graph the curve"; None for a line that is no such request."""
    lower = _without_politeness(collapse_ws(line).lower().rstrip(".!?"))
    for verb in _SEE_VERBS:
        if lower == verb:
            return ""
        if lower.startswith(f"{verb} "):
            return lower[len(verb) + 1 :].strip()
    return None


def asks_for_a_drawing(line: str) -> bool:
    """A request to see the subject drawn ("draw it", "graph this", "a picture of it"), not
    only shown: "show me that" after a solve asks for its working (review, 2026-11-10)."""
    if see_request_object(line) is not None:
        return True
    lower = _without_politeness(collapse_ws(line).lower().rstrip(".!?"))
    return _PICTURE_OF.search(lower) is not None


def _shown_object(line: str) -> str | None:
    """What a request to see or be shown names ("it" for "show me a picture of it"), or
    None for a line that is no such request."""
    rest = see_request_object(line)
    if rest is None:
        lower = _without_politeness(collapse_ws(line).lower().rstrip(".!?"))
        rest = next((lower[len(lead) :] for lead in _SHOW_LEADS if lower.startswith(lead)), None)
        if rest is None and _PICTURE_OF.match(lower) is None:
            return None
        rest = lower if rest is None else rest
    picture = _PICTURE_OF.match(rest)
    return (rest[picture.end() :] if picture else rest).strip()


# An object that names only the kind of picture, of the chat's own subject: "draw the ray
# diagram", "draw the circuit", "show the forces on the block", "draw the path", "show the
# field lines around the wire", "draw the heating curve". Each, after a worked problem, got
# "I couldn't draw this diagram." (physics round, 2026-12-17): only "it" named the chat's
# problem. A value of its own ("the forces on a 5 kg box") is a subject of its own.
# A picture named by its kind alone ("the graph", "the diagram") is the turn's read's to
# take as the chat's: "show me the graph" asks to see it by the read, never by its words
# (``test_graph_area_followup``). Named with what it is of ("the ray diagram", "the heating
# curve"), or by a thing only a picture of the chat's shows ("the circuit", "the forces on
# the block"), it asks by its words.
# Only kinds a worked problem's picture has, and only after "the", "its", "this": "draw a
# beach scene" and "show me cute cat pictures" are pictures of their own (review of #3120,
# round 2: they lost the image and the photo they asked for).
_GENERIC_KIND = r"(?:diagrams?|graphs?|curves?|plots?|sketch)"
_SPECIFIC_KIND = (
    r"(?:circuits?|forces|paths?|trajector(?:y|ies)|field(?:\s+lines)?|setup|situation"
    r"|motion|animation|simulation|collision|rays)"
)
_OF_IT = (
    r"(?:\s+(?:on|of|for|around|in|acting\s+on|through)\s+(?:the|that|this|it|its|them)"
    r"(?:\s+[a-z]+){0,2})?"
)
_DETERMINER = r"(?:the|its|their|this|that)"
_WORD = rf"(?!{_DETERMINER}\b|an?\b)[a-z][\w-]*\s+"
_NAMES_A_PICTURE = re.compile(
    rf"{_DETERMINER}\s+(?:(?:{_WORD}){{1,2}}{_GENERIC_KIND}"
    rf"|(?:{_WORD}){{0,2}}{_SPECIFIC_KIND}){_OF_IT}"
)


# A request to see it move: a still graph or shape is no answer to it (review of #3117:
# "animate it" after "graph y = sin(x)" got the same still graph, with no reply). The verb
# ("animate it") or the picture it names ("show me an animation of it").
_MOVING_VERBS = ("animate", "simulate")
_MOVING_PICTURE = re.compile(r"\b(?:animat\w*|simulat\w*)\b")


def asks_to_see_moving(line: str) -> bool:
    """A request to see something move: "animate it", "simulate it", "show me an animation
    of it". A still picture (a maths graph, a circuit) answers none of them."""
    lower = _without_politeness(collapse_ws(line).lower().rstrip(".!?"))
    return lower.startswith(_MOVING_VERBS) or (
        _shown_object(line) is not None and _MOVING_PICTURE.search(lower) is not None
    )


def asks_to_see_it(line: str) -> bool:
    """ "Draw it", "show me that", "a picture of it": a request to see what the chat named,
    by a pronoun alone. A picture named by its kind ("draw the circuit") is no such request
    here: the image and photo intents read "draw the scene" as a picture of its own."""
    return _shown_object(line) in _PRONOUN_OBJECTS


def asks_to_see(line: str) -> bool:
    """ "Draw it", "graph this", "Plot", "show it", "can I see that?", "a picture of it",
    "draw the ray diagram": a request to see something the chat named, and nothing of its
    own."""
    shown = _shown_object(line)
    if shown is None:
        return False
    return shown in _PRONOUN_OBJECTS or (
        not any(char.isdigit() for char in shown) and _NAMES_A_PICTURE.fullmatch(shown) is not None
    )


def asks_to_see_still(line: str) -> bool:
    """``asks_to_see``, but never "animate it" or "simulate it": a request a still picture
    answers (a maths graph or shape)."""
    return asks_to_see(line) and not asks_to_see_moving(line)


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
    rf"(?:,?(?<![ \t])[ \t]+(?:and|also|then)[ \t]+)?\b(?:please[ \t]+)?(?:"
    # Motion requests can state forces or interactions. Remove only bare
    # requests or an unmodified object, never an arbitrary trailing clause.
    rf"(?:{'|'.join(_MOTION_VERBS)})\b(?:[ \t]+(?:(?:its|the|this|that)[ \t]+)?[a-z-]+)?"
    rf"|(?:{'|'.join(_STILL_VERBS)})\b"
    rf"(?:[ \t]+(?!{_CONDITION}\b)(?:[^\W\d_]|['-])+){{0,4}})"
    r"(?=,?[ \t]+and[ \t]+(?:also[ \t]+)?(?:find|calculate|work[ \t]+out|determine|compute"
    r"|state|give|what|how)\b|[ \t]*(?:[.?!;](?!\d)|\n|$))",
    re.IGNORECASE,
)
# What a request at a sentence's start leaves: "and find the total distance".
_LEFT_AND = re.compile(r"(^|[.?!;\n][ \t]*),?[ \t]*and[ \t]+(?:also[ \t]+)?(\w)", re.IGNORECASE)


def without_picture_requests(text: str) -> str:
    """``text`` without its standalone drawing instructions."""
    out = _PICTURE_REQUEST.sub("", text)
    if out == text:
        return text
    out = _LEFT_AND.sub(lambda m: m.group(1) + m.group(2).upper(), out)
    out = re.sub(r"[ \t]+([.?!;,])", r"\1", re.sub(r"[ \t]{2,}", " ", out))
    # A request that was its own sentence leaves its full stop behind.
    out = re.sub(r"([.?!;])(?:[ \t]*[.?!;])+", r"\1", out)
    return re.sub(r"^[\s.?!;,]+", "", out).strip()
