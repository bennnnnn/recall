"""Where a mirror's or a lens's image is and how tall it is, asked together, with the signs
said in words.

Physics QA round 2 (2026-12-02): "An object 4.0 cm tall is placed 10 cm in front of a concave
mirror of focal length 15 cm. Find the position and height of the image and describe it." No
law took both asks (the image-height law holds only outside F), and the reply's model took
the concave mirror's f as -15 cm: an image 6 cm behind the mirror, 2.4 cm tall and
diminished. Real is positive, as a school book has it: a concave mirror's or a converging
lens's focal length is positive, so the image is 30 cm behind the mirror (v = -30 cm),
upright and three times the object's size, 12 cm.

So a question that names the element (a concave or convex mirror, a converging or
diverging lens, ``optic_elements``), states its focal length and the object's distance, and
asks where the image is together with how tall or how magnified it is, reads as one solve
(``solvers.optics_image``): the image's distance and its size or magnification, each a size
with the side and the nature in words, the sign the working's to show. A question that
writes a sign on a distance states a convention of its own, and is not read here.
"""

from __future__ import annotations

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.extractors.unit_patterns import LENGTH_UNIT_PATTERN, NUMBER
from app.modules.physics.optic_elements import signed_distances
from app.modules.physics.schemas import PhysicsIntent

IMAGE_PLACE_AND_SIZE = "image_place_and_size"

_LENGTH = rf"{NUMBER}\s*(?:{LENGTH_UNIT_PATTERN})(?![A-Za-z0-9/^])"
_ONE_LENGTH = re.compile(
    rf"(?P<n>{NUMBER})\s*(?P<u>{LENGTH_UNIT_PATTERN})(?![A-Za-z0-9/^])", re.IGNORECASE
)
_FOCAL = re.compile(rf"\bfocal(?:\s+length)?\b\s*(?:of|is|=|:)?\s*{_LENGTH}", re.IGNORECASE)
# The object's distance: "placed 10 cm in front of", "10 cm from the mirror", "an object
# distance of 10 cm". A height ("4.0 cm tall") is never it.
_DISTANCE = re.compile(
    # The length is the object's from the element itself: "20 cm from the focal point of a
    # mirror" or "from the centre of curvature" is no object distance (review of #2721).
    rf"{_LENGTH}\s+(?:in\s+front\s+of|from|away\s+from|before)\s+"
    r"(?:(?:the|a|an|this|its)\s+)?(?:[a-z-]+\s+){0,2}?(?:mirror|lens|it)\b"
    rf"|\bobject\s+distance\b\s*(?:of|is|=|:)?\s*{_LENGTH}",
    re.IGNORECASE,
)
_HEIGHT = re.compile(rf"{_LENGTH}\s+(?:tall|high)\b|\bheight\s+(?:of\s+)?{_LENGTH}", re.IGNORECASE)
_MIRROR = re.compile(r"(?<!plane )\bmirrors?\b", re.IGNORECASE)
_LENS = re.compile(r"\blens(?:es)?\b", re.IGNORECASE)
# A kind word names the element only beside it ("a diverging lens", "the mirror is
# concave"): "light diverging from the object" names no lens (review of #2721).
_ELEMENT_AFTER = (
    r"(?:(?:thin|spherical|glass|curved|small|large|big)\s+)?(?:mirrors?|lens(?:es)?)\b"
)
_ELEMENT_IS = r"\b(?:mirror|lens)\s+(?:is|was)\s+(?:a\s+)?"


# The element's own name gives its sign, never a nature stated or asked ("is it a real or
# virtual image?" names no diverging element; review of #2721).
_CONVEX = re.compile(
    rf"\b(?:bi)?convex\s+{_ELEMENT_AFTER}|{_ELEMENT_IS}(?:bi)?convex\b", re.IGNORECASE
)
_CONCAVE = re.compile(
    rf"\b(?:bi)?concave\s+{_ELEMENT_AFTER}|{_ELEMENT_IS}(?:bi)?concave\b", re.IGNORECASE
)
_CONVERGING = re.compile(
    rf"\bconverging\s+{_ELEMENT_AFTER}|{_ELEMENT_IS}converging\b", re.IGNORECASE
)
_DIVERGING_WORD = re.compile(
    rf"\bdiverging\s+{_ELEMENT_AFTER}|{_ELEMENT_IS}diverging\b", re.IGNORECASE
)
# A length that is the image's own ("forms an image 30 cm from the lens") or a screen's: the
# object's distance is then no given here.
_IMAGE_LENGTH = re.compile(rf"\b(?:image|screen)\b[^.?!]{{0,40}}?{_LENGTH}", re.IGNORECASE)
# The image's place and its size, in the asked clause ("the position and height of the
# image", "where is the image and how tall is it").
_PLACE = re.compile(r"\b(?:position|location|where|distance|place)\b", re.IGNORECASE)
_ASK_WORD = re.compile(
    r"\b(?:find|where|what|how|calculate|determine|locate|give|state|work\s+out)\b", re.IGNORECASE
)
_HEIGHT_ASK = re.compile(r"\b(?:height|tall|size|big|high)\b", re.IGNORECASE)
_MAGNIFICATION_ASK = re.compile(r"\bmagnifi(?:cation|ed)\b", re.IGNORECASE)
# Its nature asked beside them ("describe it", "real or virtual?"): the card says it in words.
_NATURE_ASK = re.compile(
    r"\bdescribe\b|\bnature\b|\b(?:real|virtual|upright|erect|inverted)\s+or\b", re.IGNORECASE
)


def _element(text: str) -> tuple[bool, bool] | None:
    """(is a mirror, diverges) for the one element the question names by kind; None for
    none, or a lens and a mirror, or a converging and a diverging element named together."""
    mirror, lens = _MIRROR.search(text) is not None, _LENS.search(text) is not None
    if mirror == lens:
        return None
    convex, concave = _CONVEX.search(text) is not None, _CONCAVE.search(text) is not None
    converging = _CONVERGING.search(text) is not None
    diverging_word = _DIVERGING_WORD.search(text) is not None
    if mirror:
        diverges, converges = convex or diverging_word, concave or converging
    else:
        diverges, converges = concave or diverging_word, convex or converging
    if diverges == converges:
        return None
    return mirror, diverges


def _length(match: re.Match[str] | None) -> tuple[float, str] | None:
    """The length a match holds, its number and its unit."""
    found = _ONE_LENGTH.search(match.group(0)) if match is not None else None
    if found is None:
        return None
    try:
        return float(found["n"]), found["u"]
    except ValueError:
        return None


def image_place_and_size(cleaned: str) -> PhysicsIntent | None:
    """The image's place and size, asked together (the module docstring); None otherwise."""
    # The asked clause, and the question that ends the message: "Where is the image and how
    # tall is it?" asks "how tall is it" of the image the sentence names. A closing statement
    # ("Assume the height is measured from the axis.") asks nothing.
    sentences = [part for part in re.split(r"(?<=[.?!])\s+", cleaned.strip()) if part]
    last = sentences[-1] if sentences and sentences[-1].rstrip().endswith("?") else ""
    asked = f"{ask_clause(cleaned) or ''} {last}"
    # What is asked starts at its question word: a given in the question's sentence ("an
    # object 3 cm high ...; where is the image") asks nothing (review of #2721).
    start = _ASK_WORD.search(asked)
    asked = asked[start.start() :] if start is not None else asked
    sized = _HEIGHT_ASK.search(asked) is not None or _MAGNIFICATION_ASK.search(asked) is not None
    if "image" not in asked.lower() or not (_PLACE.search(asked) and sized):
        return None
    element = _element(cleaned)
    if element is None or signed_distances(cleaned) or _IMAGE_LENGTH.search(cleaned):
        return None
    mirror, diverging = element
    focal = _length(_FOCAL.search(cleaned))
    distance = _length(_DISTANCE.search(cleaned))
    if focal is None or distance is None or focal[1] != distance[1]:
        return None
    if focal[0] <= 0 or distance[0] <= 0:
        return None
    params = {"focal": focal[0], "d_obj": distance[0]}
    units = {"focal": focal[1], "d_obj": distance[1]}
    height = _length(_HEIGHT.search(cleaned))
    if height is not None and height[1] == distance[1]:
        params["h_obj"], units["h_obj"] = height
    elif re.search(r"\b(?:height|tall|high)\b", asked, re.IGNORECASE):
        return None  # a height asked of an object with none stated: no size to give
    flags = {
        "mirror": mirror,
        "diverging": diverging,
        "magnification": _MAGNIFICATION_ASK.search(asked) is not None or "h_obj" not in params,
        "height": "h_obj" in params and _HEIGHT_ASK.search(asked) is not None,
        "nature": _NATURE_ASK.search(cleaned) is not None,
    }
    for name, on in flags.items():
        params[name], units[name] = (1.0 if on else 0.0), ""
    return PhysicsIntent(
        kind="optics",
        physics_op=IMAGE_PLACE_AND_SIZE,
        physics_params=params,
        physics_units=units,
        operation="solve",
    )
