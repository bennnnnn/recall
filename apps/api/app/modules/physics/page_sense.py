"""Which way a magnetic picture turns, as the question's words set it: a charge's circle in a
field and a wire's field circles, seen with the page.

These are picture facts no law's equation holds, so they ride on the intent's
``scene_setup`` (``request_context``), never as a value of the law: a hidden value there
was bound by the counts and sizes the question states (review of #3126).

Every reading here is conservative. A direction it does not read, a charge of no known
sign, or a page direction its words do not tie to the thing it sets (the field round a
moving charge, the current in a wire) gives no sense, and no picture: a circle turning the
wrong way beside a checked radius is worse than none.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Literal

from app.modules.physics.field_lines.stated import stated_charges
from app.modules.physics.scene_drawing.headings import Mention, read_heading

# A page direction: into it, or out of it toward whoever looks at it.
_PAGE = r"(?:the\s+)?(?:page|paper|screen|plane|board|diagram)"
_LOOKER = r"(?:the\s+)?(?:viewer|reader|observer|you|us)"
_INTO = re.compile(
    rf"\b(?:into|enter(?:s|ing)?)\s+{_PAGE}\b|\baway\s+from\s+{_LOOKER}\b|(?<![\w+])-\s?z\b"
    r"|\bnegative\s+z\b",
    re.IGNORECASE,
)
_OUT_OF = re.compile(
    rf"\b(?:out\s+of|leav(?:es|ing))\s+{_PAGE}\b|\btowards?\s+{_LOOKER}\b|(?<![\w-])\+\s?z\b|\bpositive\s+z\b",
    re.IGNORECASE,
)
# In-plane directions. A side modifying a rule or an angle is not a
# direction of a physical quantity. Apply this to all magnetic pictures.
_IN_PAGE_WAY = (
    r"\b(?:positive|negative)\s+[xy]\b|"
    r"\b(?:(?:up|down|left|right)wards?|(?:up|down)|north\w*|south\w*|east\w*|west\w*"
    r"|(?:left|right)(?![\s-]*(?:angles?\b|hand[\s-]+rule\b))"
    r"|horizontal\w*|vertical\w*|[xy]\s*-?\s*(?:axis|direction))\b|(?<![\w+-])[+-]\s?[xy]\b"
    r"|\b(?:along|parallel\s+to|towards?|in\s+the)\s+(?:the\s+)?(?:positive\s+|negative\s+)?[xy]\b"
    rf"|\b(?:along|across|parallel\s+to|in\s+the\s+plane\s+of|(?:up|down)\s+){_PAGE}\b"
)
_IN_PAGE = re.compile(_IN_PAGE_WAY, re.IGNORECASE)
# Unsigned orientation fixes an axis, without specifying the sign along it.
_PAGE_ALTERNATIVES = re.compile(r"\b(?:into|out\s+of)\s+(?:and|or)\s+(?:out\s+of|into)\b", re.I)
_PAGE_NORMAL = re.compile(rf"\b(?:normal|perpendicular|orthogonal)\s+to\s+{_PAGE}\b", re.I)
# Another direction a field may be said to have: no page direction, so no picture.
_OTHER_WAY = re.compile(
    rf"\b(?:directions?|directed|pointing|points?)\b|{_IN_PAGE_WAY}", re.IGNORECASE
)
# A direction said in words none of the above read: "towards the top of the page", "pointing
# in the +ĵ direction". One the question asks for ("and its direction", "in which direction"),
# or only said to be at right angles, states none.
_READ = "\0"  # stands where a direction that was read stood
_UNREAD_WAY = re.compile(
    r"\b(?:in\s+(?:the|an?|this|that)\s+(?:\S+\s+){0,3}?directions?|directed|pointing|points|towards?)\b"
    rf"(?!\s+(?:(?:is|in|along|to|of)\s+)?(?:the\s+)?(?:{_READ}|perpendicular|normal|orthogonal|at\s+right\s+angles))"
    r"|\b(?:anti-?parallel|opposite|opposing|against)\b"
    r"|\b(?:top|bottom|edge|sides?|corner)\s+of\s+(?:the\s+|this\s+)?(?:page|paper|screen|diagram)\b"
    # From one side to the other, or between a magnet's poles: no heading of its own.
    r"|\bfrom\s+(?:the\s+)?(?:top|bottom|left|right|above|below|north|south|east|west)\b"
    r"|\bto\s+(?:the\s+)?(?:top|bottom)\b|\bpoles?\b"
    # Along z with no sign is neither into the page nor out of it.
    r"|\bz\s*-?\s*(?:axis|direction)\b|\b(?:along|parallel\s+to)\s+(?:the\s+)?z\b"
    r"|[îĵ]|k\u0302|\b[ijk][\s-]?hat\b",
    re.IGNORECASE,
)
# "Due north" and "vertically upwards" are north and upwards.
_QUALIFIED = re.compile(
    r"\b(?:due|directly|straight|vertically|horizontally)\s+"
    r"(?=(?:to(?:wards?)?\s+(?:the\s+)?)?(?:up|down|left|right|north|south|east|west))",
    re.IGNORECASE,
)
# A sentence ends at a stop followed by a space or the end: never a decimal point.
_SENTENCE = re.compile(r"[.?!;](?=\s|$)")
# A clause a conjunction opens ("…, and the field there goes into the page").
_CLAUSE = re.compile(r"\b(?:and|but|while|whereas|where|which|so)\b", re.IGNORECASE)
# A clause whose subject is the field: a direction in it is the field's at a point, never the
# current's, whatever current its words name on the way ("The magnetic field at P, 4 cm
# from a wire carrying 10 A, is into the page").
_FIELD_SUBJECT = re.compile(
    r"\s*(?:(?:the|a|its|this|that)\s+)?(?:(?:uniform|resulting|net)\s+)?(?:magnetic\s+)?"
    r"(?:field|flux)\b",
    re.IGNORECASE,
)
# A charge's sign: a named particle; else the sign its stated charge gives in its own phrase.
_NEGATIVE_PARTICLE = re.compile(r"\belectrons?\b|\banti-?protons?\b", re.IGNORECASE)
_POSITIVE_PARTICLE = re.compile(r"(?<!anti-)\bprotons?\b|\balpha\b|\bpositrons?\b", re.I)
# What a page direction is said of, the nearest such word before it in its sentence.
_CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "current",
        re.compile(
            r"\bcurrents?\b|\bcarr(?:y|ies|ying|ied)\b|\bflow\w*|\bruns?\b|\brunning\b"
            r"|\bgoing\b|\bgoes\b|\d\s*(?:[mkμµ]?a|amps?|amperes?)\b",
            re.IGNORECASE,
        ),
    ),
    # A direction verb alone cannot change its subject. A field around
    # a wire carrying a current is disambiguated by _field_subject.
    (
        "field",
        re.compile(
            r"\bfields?\b|\bB\b|\blines?\b|\bflux\b",
            re.IGNORECASE,
        ),
    ),
    ("force", re.compile(r"\bforces?\b", re.I)),
    # Distinguish a velocity from the force whose direction the student asks about.
    (
        "motion",
        re.compile(
            r"\bmov(?:e|es|ed|ing)\b|\btravel\w*|\bvelocit(?:y|ies)\b|\bspeeds?\b"
            r"|\bfired\b|\bshot\b|\bprojected\b|\benter(?:s|ed|ing)?\b|\bheads?\b|\bheading\b"
            r"|\bm/s\b",
            re.IGNORECASE,
        ),
    ),
)
# A sense the question states: "moves in a clockwise circle", "circles anticlockwise".
_STATED_TURN = re.compile(r"\b(?:(anti|counter)[\s-]?)?clockwise\b", re.IGNORECASE)

Turning = Literal["turns_clockwise", "turns_anticlockwise"]
Running = Literal["current_out_of_page", "current_into_page"]
_Way = Literal["into", "out"]
_WAYS: tuple[tuple[re.Pattern[str], _Way], ...] = ((_INTO, "into"), (_OUT_OF, "out"))


def charge_sign(text: str) -> int | None:
    """+1 or -1 as the words give the charge's sign; None when they give both or none. A
    named particle, or a charge whose own phrase or written sign gives one ("-2e-6 C", "a
    negative charge of 2 nC"); the negative of "the negative x direction" is no charge's
    (``field_lines.stated``). A charge written with no sign is positive."""
    signs = {
        sign
        for pattern, sign in ((_NEGATIVE_PARTICLE, -1), (_POSITIVE_PARTICLE, 1))
        if pattern.search(text)
    }
    charges = [charge for charge in stated_charges([text]) if charge.kind == "unit"]
    signs |= {charge.sign for charge in charges if charge.named}
    if signs:
        return signs.pop() if len(signs) == 1 else None
    return 1 if charges else None


def turning(text: str) -> Turning | None:
    """Which way a charge goes round in a field, as the page sees it. A positive charge in a
    field into the page turns anticlockwise (F = qv cross B); a negative one, or a field out of
    it, the other way. A sense the question states is the picture's, and one its field and
    charge contradict gives none. With no direction of the field stated, any sense is some
    field's and the picture turns anticlockwise; a direction it does not read, or a stated one
    with a charge of no known sign, has none."""
    stated: set[Turning] = {
        "turns_anticlockwise" if m.group(1) else "turns_clockwise"
        for m in _STATED_TURN.finditer(text)
    }
    if len(stated) > 1:
        return None
    said = stated.pop() if stated else None
    way = _field_way(text)
    if way == "unread":
        return None
    if way == "unstated":
        return said or "turns_anticlockwise"
    sign = charge_sign(text)
    if sign is None:
        return said
    read: Turning = "turns_anticlockwise" if (way == "into") == (sign > 0) else "turns_clockwise"
    return read if said in (None, read) else None


def _field_way(text: str) -> _Way | Literal["unstated", "unread"]:
    """The field's page direction, when every page direction the words give is the field's;
    "unread" when one is the charge's own or its force's, or another direction is said."""
    # Coordinated alternatives can share the final noun ("into and out
    # of the page"). The final direction alone does not settle the sign.
    if _PAGE_ALTERNATIVES.search(text):
        return "unread"
    ways = set()
    for sentence, match, way in _page_directions(text):
        if _said_of(sentence[: match.start()]) != "field":
            return "unread"
        ways.add(way)
    if len(ways) > 1:
        return "unread"
    if ways:
        return ways.pop()
    return "unread" if _OTHER_WAY.search(text) else "unstated"


Axis = Literal["+x", "-x", "+y", "-y"]
_CARDINAL: dict[float, Axis] = {0: "+x", 90: "+y", 180: "-x", 270: "-y"}
_AXIS = re.compile(r"(?:(?P<sign>[+-]|positive|negative)\s*)?(?P<axis>[xy])$", re.I)


def _plane_axis(match: re.Match[str]) -> Axis | None:
    """Signed coordinates, a directed basis vector, or a cardinal heading."""
    words = match[0].lower()
    if axis := _AXIS.search(words):
        sign = axis["sign"]
        if not sign:
            # 'along y' names the basis vector. 'parallel to y' and
            # 'along the y-axis' leave the sign undetermined.
            if not words.startswith("along ") or re.match(
                r"[\s-]*axis\b", match.string[match.end() :], re.I
            ):
                return None
        negative = sign in {"-", "negative"}
        if axis["axis"] == "x":
            return "-x" if negative else "+x"
        return "-y" if negative else "+y"
    # The point a motion comes from is opposite to its heading.
    origin = re.search(r"\bfrom\s+(?:the\s+)?(?:due\s+)?$", match.string[: match.start()], re.I)
    heading = read_heading((origin[0] if origin else "") + words)
    return _CARDINAL.get(heading.angle % 360) if isinstance(heading, Mention) else None


WireNormal = Running | Literal["field_into_page", "field_out_of_page"]


def particle_projection(text: str) -> tuple[WireNormal, Axis, int] | None:
    """Require both directions and a known charge sign. No conventional axes."""
    text = _QUALIFIED.sub("", text)
    sign = charge_sign(text)
    if (
        sign is None
        or _PAGE_NORMAL.search(text)
        or re.search(r"\b(?:parallel|antiparallel|oblique)\b", text, re.I)
        or any(True for _ in _unread_ways(text))
    ):
        return None
    way = _field_way(text)
    if way not in ("into", "out"):
        return None
    axis = _plane_direction(text, "motion")
    if not axis or re.search(r"\b(?:never|not|except|instead|revers\w*|then)\b", text, re.I):
        return None
    return ("field_into_page" if way == "into" else "field_out_of_page", axis, sign)


def _plane_direction(text: str, owner: str) -> Axis | None:
    """The sole directed in-plane vector, attached to its own subject."""
    axes: set[Axis] = set()
    for sentence in _sentences(text):
        for match in _IN_PAGE.finditer(sentence):
            before = sentence[: match.start()]
            if _said_of(before) != owner or re.search(r"\b(?:not|never|except)\b", before, re.I):
                return None
            axis = _plane_axis(match)
            if axis is None:
                return None
            axes.add(axis)
    return axes.pop() if len(axes) == 1 else None


def wire_projection(text: str) -> tuple[WireNormal, Axis] | None:
    """Read the normal and the signed in-plane vector, preserving which is I and which is B."""
    text = _QUALIFIED.sub("", text)
    if _PAGE_NORMAL.search(text) or _PAGE_ALTERNATIVES.search(text):
        return None
    # The plane is free to rotate only when no direction is said, and a diagonal one
    # ("to the right, towards the top of the page") is not the axis it names first.
    if any(True for _ in _unread_ways(text)):
        return None
    normals: set[WireNormal] = set()
    for sentence, match, way in _page_directions(text):
        before = sentence[: match.start()]
        if re.search(r"\b(?:not|never|except)\b", before, re.I):
            return None
        owner = _said_of(before)
        if owner == "field":
            normals.add("field_into_page" if way == "into" else "field_out_of_page")
        elif owner == "current" and not _field_subject(before):
            normals.add("current_into_page" if way == "into" else "current_out_of_page")
        else:
            return None
    if not normals and not _IN_PAGE.search(text):
        return "current_out_of_page", "+x"
    if len(normals) != 1:
        return None
    normal = normals.pop()
    in_plane = "current" if normal.startswith("field_") else "field"
    if in_plane == "field" and not _IN_PAGE.search(text):
        return normal, "+x"
    axis = _plane_direction(text, in_plane)
    return (normal, axis) if axis else None


def running(text: str) -> Running | None:
    """Which way a wire's current runs as its picture sees it end-on. A page direction the
    nearest cue before it in its sentence ties to the current ("carrying 20 A into the page")
    sets it; one tied to the field, said in a clause about the field, or tied to nothing, or
    two that disagree, gives no picture, nor does a current said to run in the page ("along
    the page from left to right"). With none stated, the picture shows it out of the page."""
    if _PAGE_ALTERNATIVES.search(text):
        return None
    senses: set[Running] = set()
    for sentence, match, way in _page_directions(text):
        before = sentence[: match.start()]
        if _field_subject(before) or _said_of(before) != "current":
            return None
        senses.add("current_into_page" if way == "into" else "current_out_of_page")
    for sentence in _sentences(text):
        for match in _IN_PAGE.finditer(sentence):
            if _said_of(sentence[: match.start()]) == "current":
                return None
    if len(senses) > 1 or any(_said_of(before) == "current" for before in _unread_ways(text)):
        return None
    return senses.pop() if senses else "current_out_of_page"


def _unread_ways(text: str) -> Iterator[str]:
    """The words before each direction said in words no reader here takes."""
    for sentence in _sentences(text):
        for pattern in (_INTO, _OUT_OF, _IN_PAGE):
            sentence = re.sub(
                rf"(?:{pattern.pattern})(?:[\s-]*directions?\b)?", _READ, sentence, flags=re.I
            )
        for match in _UNREAD_WAY.finditer(sentence):
            yield sentence[: match.start()]


def _sentences(text: str) -> Iterator[str]:
    start = 0
    for end in [*(m.end() for m in _SENTENCE.finditer(text)), len(text)]:
        yield text[start:end]
        start = end


def _page_directions(text: str) -> Iterator[tuple[str, re.Match[str], _Way]]:
    """Each page direction the words give, with its sentence and which way it goes."""
    for sentence in _sentences(text):
        for pattern, way in _WAYS:
            for match in pattern.finditer(sentence):
                yield sentence, match, way


def _field_subject(before: str) -> bool:
    """The clause a direction is said in, up to it, has the field as its subject."""
    opens = [m.end() for m in _CLAUSE.finditer(before)]
    start = max(opens, default=0)
    # A fronted location or other introductory phrase ends at a comma.
    # Test clause starts only, so the object of "find the field" stays an object.
    starts = [start, *(m.end() for m in re.compile(",").finditer(before, start))]
    return any(_FIELD_SUBJECT.match(before, pos) for pos in starts)


# A coordinated direction describes the same subject as the orientation
# before it. The reference object ("perpendicular to its velocity") has
# no independent direction here. Keep independent subjects as cues.
_ORIENTATION = re.compile(
    r"\b(?:perpendicular|parallel|normal|orthogonal|antiparallel)\s+to\s+"
    r"(?:(?:the|its|their|a|an|initial|\w+['\u2019]s|magnetic)\s+)*"
    r"(?:velocity|motion|field|current|force|B),?\s+and\s+"
    r"(?:(?:is\s+)?(?:directed|pointing|oriented)\s+)?$",
    re.IGNORECASE,
)


# The carrier itself just before its direction ("the wire is parallel to …"), never the one a
# force acts on ("is the force on the wire parallel to …").
_CARRIER_NAMED = re.compile(
    r"(?<!\bon )(?<!\bon the )(?<!\bon a )\b(?:wire|conductor|rod|particle|charge|proton|electron)"
    r"\s+(?:(?:is|was|were|lies|runs|moves|lying|placed|held|laid|kept)\s+)*$",
    re.IGNORECASE,
)


def describes_carrier(before: str, *, wire: bool) -> Literal["stated", "supposed"] | None:
    """How the words before a direction give it to the carrier: "stated" by the setup ("If a
    charge of 2 C moves at 10 m/s parallel to …" included, its own values beside it),
    "supposed" or asked ("what if the wire is parallel to …?"), None when it is not the
    carrier's ("is the force parallel to …?")."""
    clause = _SENTENCE.split(before)[-1]
    if _said_of(clause) != ("current" if wire else "motion") and not _CARRIER_NAMED.search(clause):
        return None
    # "Is its velocity parallel to the field?" asks; only a setup states.
    if re.search(r"\b(?:whether|does|would|could)\b|^\s*(?:is|are|was|were)\b", clause, re.I):
        return "supposed"
    if re.search(r"\bif\b(?!.*\d)", clause, re.I):
        return "supposed"
    return "stated"


def _said_of(before: str) -> str | None:
    """What the words before a page direction say it of: the kind of the nearest cue (the
    current, the field, or a charge's motion), or None with none."""
    if modifier := _ORIENTATION.search(before):
        before = before[: modifier.start()]
    nearest = [
        (max((m.end() for m in pattern.finditer(before)), default=-1), kind)
        for kind, pattern in _CUES
    ]
    end, kind = max(nearest)
    return kind if end >= 0 else None
