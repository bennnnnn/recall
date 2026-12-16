"""Read the roles of a dilution's volume givens from the words at each span."""

import re

from app.services.law_binding.fit import Fit, Question
from app.services.law_binding.givens import Given
from app.services.law_binding.spec import FormulaSpec
from app.services.law_binding.units import dimension_of

_FINAL = re.compile(
    r"\b(?:dilut\w*\s+(?:\w+\s+){0,3}to|(?:final|total)\s+volume(?:\s+of)?|"
    r"made\s+up\s+to|to\s+(?:a\s+)?(?:final|total)\s+volume\s+of)\s*[:=]?\s*$",
    re.I,
)
_ADDED = re.compile(r"\b(?:add(?:s|ed|ing)?|with)\s*$", re.I)
_WATER = re.compile(r"\s*(?:of\s+)?(?:pure\s+|distilled\s+|deionized\s+)?water\b", re.I)
_PASSIVE_ADD = re.compile(r"\s+(?:(?:is|was)\s+)?(?:added|mixed in)\b", re.I)
_ADDITION = re.compile(r"\badd(?:s|ed|ing)?\b", re.I)


def _volume_role(text: str, given: Given) -> str | None:
    before = text[max(0, given.start - 65) : given.start]
    after = text[given.end :].lstrip()[len(given.unit) :]
    if _FINAL.search(before):
        return "v2"
    water = _WATER.match(after)
    if water and (_ADDED.search(before) or _PASSIVE_ADD.match(after, water.end())):
        return "v_added"
    return None


def fit_dilution(spec: FormulaSpec, question: Question, strength: int) -> Fit | None:
    """Keep stock, final volume and added water distinct, regardless of their order."""
    molarity, volume = dimension_of("mole/liter"), dimension_of("liter")
    concentrations = [given for given in question.givens if given.dimension == molarity]
    volumes = [given for given in question.givens if given.dimension == volume]
    if len(question.givens) != 3 or len(concentrations) != 1 or len(volumes) != 2:
        return None
    roles = [_volume_role(question.text, given) for given in volumes]
    if roles.count(None) != 1:
        return None
    if "v2" in roles and _ADDITION.search(question.text):
        # The addition may be another stated operation, not the stated final volume.
        return None
    bound = {"m1": concentrations[0]} | {
        role or "v1": given for role, given in zip(roles, volumes, strict=True)
    }
    return Fit(
        spec,
        {name: given.value for name, given in bound.items()},
        {name: given.unit for name, given in bound.items()},
        strength,
    )
