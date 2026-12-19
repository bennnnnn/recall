"""The numbers a question writes that a model's setup of it never used.

A reading that agrees with the reply can still be the same misreading (both took the
question to be a simpler one): a number the question states and no answer is worked out
from is the plainest sign of that. A reading is trusted as a second, independent one
(``chat.formal_turn``, the owner's rule of 2026-12-18) only when it leaves none out. Each
place counts: a number the question writes twice is two values, and a setup that used one
given of it left the other out ("10 km at 20 km/h and back at 10 km/h", review of #3129).

Not a value of the problem, so never left out: an item's number ("Question 2"), a unit's
power ("m/s^2"), a digit inside a name ("H2O", "v0"), the precision an answer is asked to
("to 2 decimal places"), the angle a stated ratio names ("37" in "sin 37° = 0.6"), and an
angle in degrees whose sine, cosine or tangent the question states and the setup used (the
slope's "37°" when the setup uses the question's "sin 37° = 0.6"). Only a ratio the question
writes beside its name excuses an angle, and only the angle it is stated for: a rope's 53°
is no slope's 37° because cos 53° is the 0.6 stated for sin 37° (an angle in symbols, "sin θ
= 0.6", may be any whose ratio it is). Only a number written in degrees is an angle: a
wait of 60 s is no angle because cos 60° is a 0.5 s the setup used, nor water at 60 degrees
centigrade (review of #3129). Never the reverse: a
setup that takes sin 37° itself for the question's 0.6 works another value (a ramp's 6.34
m/s for the book's 6.32; Haiku, 2026-12-18).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

from app.services.formal.evidence import fold_evidence, number_tokens, parse_number
from app.services.stem.problem_followup import item_number
from app.services.stem.school_rounding import asked_rounding

# A trigonometric value a question writes rounds its angle's sine, cosine or tangent.
_TRIG_SLACK = 0.01
# Of several precisions asked ("to 2 d.p. ... to 3 s.f."), each one's span is read out.
_MOST_ROUNDINGS = 4


def numbers_left_out(question: str, used: Iterable[float]) -> tuple[str, ...]:
    """Each number ``question`` writes that is none of ``used`` (the setup's values, as the
    question writes them, one for each given), as the question writes it; a number it cannot
    read is left out. Each value used reads one place the question writes it: a number
    written twice is two values ("10 km at 20 km/h, back at 10 km/h"), and a setup that uses
    it once left the other out."""
    sizes = [abs(value) for value in used]
    unread = list(sizes)
    text = _without_roundings(fold_evidence(question))
    ratios = [(angle, ratio) for angle, ratio in _stated_ratios(text) if _among(ratio, sizes)]
    left: list[str] = []
    for token in number_tokens(text):
        start, end = token.span()
        if (
            item_number(text, start, end)
            or _inside_a_name(text, start)
            or _named_ratio(text, start)
        ):
            continue
        number = parse_number(token.group())
        if number is None:
            left.append(token.group())
        elif not _take(abs(number), unread) and not (
            _DEGREES_AFTER.match(text, end) and any(_states(pair, abs(number)) for pair in ratios)
        ):
            left.append(token.group())
    return tuple(left)


def _without_roundings(text: str) -> str:
    """``text`` with each precision it asks blanked, its other spans where they were."""
    for _ in range(_MOST_ROUNDINGS):
        _, _, span = asked_rounding(text)
        if span is None or not text[span[0] : span[1]].strip():
            break
        text = text[: span[0]] + " " * (span[1] - span[0]) + text[span[1] :]
    return text


# "sin 37°", "cos(37°)", "sen 37°": the angle names the ratio stated beside it.
_RATIO_NAME = re.compile(r"\b(?:sin|sen|cos|tan|tg)\s*\(?\s*$")
# A ratio's name, its value stated within this many characters after it ("sin 37° = 0.6",
# "take cos θ as 0.80").
_RATIO = re.compile(r"\b(?:sin|sen|cos|tan|tg)(?![a-z])")
_RATIO_REACH = 24
# A number written in degrees, in the app's languages ("37°", "37^\circ", "37 degrees",
# "37 grados", "37 graus", "37 градусов", "37 derece", "37 डिग्री", "37 ዲግሪ"), never a
# temperature ("60 °C", "60 degrees Celsius").
_DEGREES_AFTER = re.compile(
    # Each optional part opens on its own sign, never a space, so no two space runs meet
    # (three met: cubic backtracking on a run of spaces, the slow-regex check).
    r"\s*(?:°|(?:\^\s*)?(?:\{\s*)?\\circ|(?:deg|grad|grau|градус)\w*(?!\w)|derece|डिग्री|ዲግሪ)"
    r"(?!\s*(?:[cfk](?![a-z])|cel|fah|kel|cent[ií]grad|santigrat|цельс|фаренг|кельв"
    r"|सेल्सियस|फ़ॉरेनहाइट|फ़ारेनहाइट|फारेनहाइट|केल्विन|ሴልሺየስ|ፋራናይት|ኬልቪን))",
    # "60 °C", "60 degrees Celsius", "degrees centigrade", "grados centígrados", "градусах
    # Цельсия" are temperatures, capital or not; a degree word is read whole, so "degree"
    # never leaves "s Celsius" after it.
    re.IGNORECASE,
)


def _stated_ratios(text: str) -> list[tuple[float | None, float]]:
    """Each sine, cosine or tangent value the question states, with the angle in degrees it
    is stated for (None for one in symbols, "sin θ"): the first number after the ratio's
    name that is not its angle in degrees."""
    ratios: list[tuple[float | None, float]] = []
    for name in _RATIO.finditer(text):
        window = text[name.end() : name.end() + _RATIO_REACH]
        angle: float | None = None
        for token in number_tokens(window):
            number = parse_number(token.group())
            if _DEGREES_AFTER.match(window, token.end()):
                angle = None if number is None else abs(number)  # the angle the ratio names
                continue
            if number is not None:
                ratios.append((angle, abs(number)))
            break
    return ratios


def _states(pair: tuple[float | None, float], angle: float) -> bool:
    """The ratio ``pair`` is stated for ``angle`` degrees: named for it ("sin 37° = 0.6" is
    the 37° slope's, never a 53° rope's whose cosine is 0.6 too, review of #3129), or, stated
    for an angle in symbols ("sin θ = 0.6"), the sine, cosine or tangent of it."""
    named, ratio = pair
    return _among(angle, (named,)) if named is not None else _trig_pair(angle, ratio)


def _among(number: float, values: Iterable[float]) -> bool:
    return any(math.isclose(number, value, rel_tol=1e-9, abs_tol=1e-12) for value in values)


def _named_ratio(text: str, start: int) -> bool:
    """The number is the angle of a sine, cosine or tangent the question writes: part of
    the ratio's name, as the angle itself is read where the question first gives it."""
    return _RATIO_NAME.search(text, max(0, start - 8), start) is not None


def _inside_a_name(text: str, start: int) -> bool:
    """A digit written onto a letter: a formula's count (H2O), a symbol's index (v0, t_1)."""
    before = text[start - 1 : start]
    return bool(before) and (before.isalpha() or before == "_")


def _take(number: float, unread: list[float]) -> bool:
    """``number`` is a value of ``unread``, which it then takes out."""
    for at, value in enumerate(unread):
        if math.isclose(number, value, rel_tol=1e-9, abs_tol=1e-12):
            del unread[at]
            return True
    return False


def _trig_pair(angle: float, ratio: float) -> bool:
    """``ratio`` is the sine, cosine or tangent of ``angle`` degrees, as a question rounds it."""
    if not 0 < angle < 90 or ratio <= 0:
        return False
    radians = math.radians(angle)
    return any(
        math.isclose(ratio, exact, rel_tol=_TRIG_SLACK)
        for exact in (math.sin(radians), math.cos(radians), math.tan(radians))
    )
