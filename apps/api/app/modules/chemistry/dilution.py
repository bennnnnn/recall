"""Read the roles of a dilution's volume givens from the words at each span."""

import re

from app.modules.chemistry.given_units import CHEMISTRY_UNITS
from app.services.law_binding.fit import Fit, Question, value_end
from app.services.law_binding.givens import Given
from app.services.law_binding.spec import FormulaSpec
from app.services.law_binding.units import dimension_of

_FINAL = re.compile(
    r"\b(?:dilut\w*\s+(?:\w+\s+){0,3}to(?:\s+(?:a\s+)?volume\s+of)?|"
    r"(?:final|total)\s+volume(?:\s+of)?|"
    r"made\s+up\s+to|to\s+(?:a\s+)?(?:final|total)\s+volume\s+of)\s*[:=]?\s*$",
    re.I,
)
_DILUTE_STOCK = re.compile(r"\bdilut\w*\s+(?:from\s+)?(?:(?:a\s+)?volume\s+of\s+)?$")
_TO_VOLUME = re.compile(r"(?:[^.?!]|\.(?=\d))*\s+to(?:\s+(?:a\s+)?volume\s+of)?\s*")
_ADDED = re.compile(r"\b(?:add(?:s|ed|ing)?|with)\s*$", re.I)
_WATER = re.compile(r"\s*(?:of\s+)?(?:pure\s+|distilled\s+|deionized\s+)?water\b", re.I)
_PASSIVE_ADD = re.compile(r"\s+(?:(?:is|was)\s+)?(?:added|mixed in)\b", re.I)
_CONCENTRATION_ASK = re.compile(
    r"\b(?:(?P<stock>original|initial|starting|stock)\s+(?:solution\s+)?)?"
    r"(?:concentration|molarity)\b",
    re.I,
)
_ASK_CONTEXT = re.compile(r"[?!;\n]|\b(?:when|if|after|given)\b", re.I)
_ION_ASK = re.compile(r"\b(?:ions?|ion_[a-z]+|cations?|anions?)\b|\[[A-Z]", re.I)
_OTHER_CONCENTRATION = re.compile(
    r"\b(?:mass concentration|molality|molal concentration"
    r"|(?:mass|weight) (?:fraction|percent(?:age)?)|parts per (?:million|billion)|ppm|ppb)\b|%",
    re.I,
)
_CONCENTRATION_CHANGE = re.compile(
    r"\b(?:chang(?:e|es|ed)|increas\w*|decreas\w*|difference|reduction|drop|ratio|factor)\b",
    re.I,
)
_UNIT_REQUEST = re.compile(r"\b(?:in|express(?:ed)? (?:in|as))\s+", re.I)
_SPECIFIC_SOLUTE = re.compile(r"\s+of\s+(?:(?:the|a|an)\s+)?([a-z_]+)\b", re.I)
_SOLUTION_WORDS = frozenset({"solution", "mixture", "sample", "solute", "diluted", "resulting"})
_RESULT_CONCENTRATION = re.compile(
    r"\b(?:obtains?|makes?|produces?|gives?|yields?|prepare[sd]?|"
    r"dilut\w*\s+to|final\s+(?:concentration|molarity))"
    r"\s*(?:(?:a|an|of|is|was)\s+)?[:=]?\s*$",
    re.I,
)


def _volume_role(text: str, given: Given) -> str | None:
    before = text[max(0, given.start - 65) : given.start]
    after = text[given.end :].lstrip()[len(given.unit) :]
    if _FINAL.search(before):
        return "v2"
    water = _WATER.match(after)
    if water and (_ADDED.search(before) or _PASSIVE_ADD.match(after, water.end())):
        return "v_added"
    return None


def _asks_for_solution(question: Question, solute_role: str | None) -> bool:
    target = _ASK_CONTEXT.split(question.text[question.asked_from :], maxsplit=1)[0]
    asked = _CONCENTRATION_ASK.search(target)
    if (
        _ION_ASK.search(target)
        or _OTHER_CONCENTRATION.search(target)
        or _CONCENTRATION_CHANGE.search(target)
        or (asked is not None and asked["stock"] is not None)
    ):
        return False
    molarity = dimension_of("mole/liter")
    if any(
        (unit := CHEMISTRY_UNITS.at(target, marker.end())) is not None
        and dimension_of(unit[1]) != molarity
        for marker in _UNIT_REQUEST.finditer(target)
    ):
        return False
    if asked is None:
        return True
    named = _SPECIFIC_SOLUTE.match(target, asked.end())
    return named is None or named[1].lower() in _SOLUTION_WORDS or named[1] == solute_role


def fit_dilution(
    spec: FormulaSpec, question: Question, strength: int, solute_role: str | None
) -> Fit | None:
    """Keep stock, final volume and added water distinct, regardless of their order."""
    molarity, volume = dimension_of("mole/liter"), dimension_of("liter")
    concentrations = [given for given in question.givens if given.dimension == molarity]
    volumes = [given for given in question.givens if given.dimension == volume]
    if (
        len(question.givens) != 3
        or len(concentrations) != 1
        or len(volumes) != 2
        or not _asks_for_solution(question, solute_role)
    ):
        return None
    concentration = concentrations[0]
    before = question.text[max(0, concentration.start - 65) : concentration.start]
    if _RESULT_CONCENTRATION.search(before):
        return None
    roles = [_volume_role(question.text, given) for given in volumes]
    if roles == [None, None]:
        stock, final = volumes
        start = question.lower[max(0, stock.start - 65) : stock.start]
        between = question.lower[value_end(question.lower, stock) : final.start]
        if len(between) <= 65 and _DILUTE_STOCK.search(start) and _TO_VOLUME.fullmatch(between):
            roles[1] = "v2"
    if roles.count(None) != 1:
        return None
    bound = {"m1": concentration} | {
        role or "v1": given for role, given in zip(roles, volumes, strict=True)
    }
    return Fit(
        spec,
        {name: given.value for name, given in bound.items()},
        {name: given.unit for name, given in bound.items()},
        strength,
    )
