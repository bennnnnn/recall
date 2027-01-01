"""Ordered legs whose lengths and headings the question states directly."""

import re

from app.modules.physics.scene_drawing.headings import Mention, stated_headings
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.services.law_binding.ask import ASK_VERBS
from app.services.law_binding.givens import Given

# Only infer the sum when the ask describes the trip itself. An additional
# destination, purpose clause or origin can ask for a different vector.
_RESULT_REQUEST = re.compile(
    r"(?:[\s.,?!:;]|\b(?:is|are|its|the|his|her|their|"
    r"magnitude|direction|bearing|angle|compass|final|total|net|resultant|displacements?|"
    r"draw|show|sketch|vectors?|diagram|arrows?|and|of|this|it|please)\b)+",
    re.I,
)


# The endpoint must be the original point. An arbitrary new destination
# cannot be inferred from the known leg coordinates.
_TO_ORIGIN = re.compile(
    r"\b(?:from (?:the )?(?:finish|end|endpoint) |(?:needed|required) )?"
    r"(?:to (?:get |travel |go )?back |to return |back )?to (?:the |its |his |her )?"
    r"(?:start(?:ing point)?|origin|initial position|original position)\b"
    r"|\b(?:needed |required )?to close the (?:triangle|loop|polygon)\b",
    re.I,
)


def to_origin(question: str) -> bool:
    return _TO_ORIGIN.search(question) is not None


_WHOLE = re.compile(r"\b(?:resultant|net|total|overall)\b", re.I)
# "… of a walker who goes": the body whose trip it is, and the trip's own words after it.
_WALKER = re.compile(
    r"\s+(?:of|for)\s+(?:a|an|the)\s+(?:\w+\s+){1,2}(?:who|that|which)\b.*", re.I | re.S
)
_ORDER = ("first", "second", "third", "fourth", "fifth")
_LEG = re.compile(
    rf"\b({'|'.join(_ORDER)}|last|[1-5](?:st|nd|rd|th))\s+(?:displacement|leg|vector)\b",
    re.I,
)


def requested_leg(question: str) -> int | None:
    """Index of a single requested segment, in travel order. Last is -1."""
    mentions = list(_LEG.finditer(question))
    # "The last leg and the resultant": the whole journey is asked too.
    if len(mentions) != 1 or to_origin(question) or _WHOLE.search(question):
        return None
    mention = mentions[0]
    clause = re.split(r"[.?!:;]", question[: mention.start()])[-1]
    if not ASK_VERBS.search(clause):
        return None
    rank = mention[1].lower()
    if rank == "last":
        return -1
    return _ORDER.index(rank) if rank in _ORDER else int(rank[0]) - 1


def asks_about_trip(prefix: str) -> bool:
    """Every leading ask must describe the trip, even if a later one just asks to draw."""
    for clause in re.split(r"[.?!:;]", prefix):
        verb = ASK_VERBS.search(clause)
        if verb is None:
            continue
        asked = _WALKER.sub("", clause[verb.end() :])
        if not _RESULT_REQUEST.fullmatch(_TO_ORIGIN.sub(" ", asked)):
            return False
    return True


def displacement_legs(question: str) -> list[tuple[Given, Mention, str]] | None:
    if len(question) > 1000:
        return None
    target = requested_leg(question)
    if target is not None:
        question = _LEG.sub("displacement", question)
    if not re.search(r"\bdisplacements?\b", question, re.I):
        return None
    if re.search(
        r"\b(?:not|never|except|relative|difference|reverse\w*|graph|plot|chart|or)\b",
        question,
        re.I,
    ):
        return None
    stated = Stated.of(question)
    givens = [g for g in stated.left if g.dimension == dimension_of("m")]
    angles = [g for g in stated.left if g.dimension == dimension_of("°")]
    if not 2 <= len(givens) <= 5 or len(givens) + len(angles) != len(stated.left):
        return None
    if target is not None and target >= len(givens):
        return None
    text = stated.text
    if not asks_about_trip(text[: givens[0].start]):
        return None
    ends = [stated.after_at(g) for g in givens]
    directions = stated_headings(text, givens, ends)
    legs = []
    previous = None
    for given, end in zip(givens, ends, strict=True):
        headings = directions.get(given.start, [])
        if len(headings) != 1 or not headings[0].readable or not given.si or given.si <= 0:
            return None
        heading = headings[0]
        if heading.start < end or not re.fullmatch(
            r"\s*(?:due\s+|to the\s+|at\s+|on (?:a )?)?", text[end : heading.start], re.I
        ):
            return None
        # Do not connect separate bodies, alternatives, or different origins.
        if previous is not None and not re.fullmatch(
            r"\s*,?\s*(?:(?:and\s+)?then\s+|and\s+|,\s*)", text[previous : given.start], re.I
        ):
            return None
        previous = heading.end
        legs.append((given, heading, text[heading.start : heading.end]))
    if not re.search(r"\bthen\b", text, re.I) and not re.search(
        r"\b(?:sum|resultant|net|total)\b", text, re.I
    ):
        return None
    # An angle is part of one heading, never a spare condition on the trip.
    if any(
        not any(h.start <= angle.start and angle.end <= h.end for _, h, _ in legs)
        for angle in angles
    ):
        return None
    request = ASK_VERBS.sub(" ", text[legs[-1][1].end :])
    request = _TO_ORIGIN.sub(" ", request)
    if not request.strip(" .?!") or not _RESULT_REQUEST.fullmatch(request):
        return None
    return legs
