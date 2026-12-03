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
from app.modules.physics.optic_elements import (
    converging_element,
    diverging_element,
    signed_distances,
)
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
    rf"{_LENGTH}\s+(?:in\s+front\s+of|from|away\s+from|before)\b"
    rf"|\bobject\s+distance\b\s*(?:of|is|=|:)?\s*{_LENGTH}",
    re.IGNORECASE,
)
_HEIGHT = re.compile(rf"{_LENGTH}\s+(?:tall|high)\b|\bheight\s+(?:of\s+)?{_LENGTH}", re.IGNORECASE)
_MIRROR = re.compile(r"(?<!plane )\bmirrors?\b", re.IGNORECASE)
_ELEMENT = re.compile(r"\b(?:mirrors?|lens(?:es)?)\b", re.IGNORECASE)
# The image's place and its size, in the asked clause ("the position and height of the
# image", "where is the image and how tall is it").
_PLACE = re.compile(r"\b(?:position|location|where|distance|place)\b", re.IGNORECASE)
_SIZE = re.compile(r"\b(?:height|tall|size|big|magnification|magnified)\b", re.IGNORECASE)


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
    # The asked clause, and the sentence it ends: "Where is the image and how tall is it?"
    # asks "how tall is it" of the image the sentence names.
    sentences = [part for part in re.split(r"(?<=[.?!])\s+", cleaned.strip()) if part]
    asked = f"{ask_clause(cleaned) or ''} {sentences[-1] if sentences else ''}"
    if "image" not in asked.lower() or not (_PLACE.search(asked) and _SIZE.search(asked)):
        return None
    if _ELEMENT.search(cleaned) is None or signed_distances(cleaned):
        return None
    diverging = diverging_element(cleaned)
    if not diverging and not converging_element(cleaned):
        return None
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
    params["mirror"], units["mirror"] = (1.0 if _MIRROR.search(cleaned) else 0.0), ""
    params["diverging"], units["diverging"] = (1.0 if diverging else 0.0), ""
    return PhysicsIntent(
        kind="optics",
        physics_op=IMAGE_PLACE_AND_SIZE,
        physics_params=params,
        physics_units=units,
        operation="solve",
    )
