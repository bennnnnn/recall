"""Shared applicability of free-space field laws."""

import re

from app.modules.physics.givens import unit_expression

MATERIAL_MARKER = "nonvacuumfield"
# The charge stated first is not the one the field is asked of: it was shared or led away.
MOVED_CHARGE_MARKER = "movedcharge"

_VACUUM = r"(?:vacuum|free[\s-]+space)"
_FREE_SPACE_CONSTANT = re.compile(
    rf"\b(?:{_VACUUM}\s+permittivity|permittivity\s+of\s+(?:a\s+)?{_VACUUM})\b", re.I
)
# "Use permittivity ε₀ = 8.85e-12 F/m" is the same constant by its symbol, and with that value
# read out of the line "use permittivity." is what is left of it.
_FREE_SPACE_SYMBOL = re.compile(
    r"\bpermittivity\s*,?\s*\(?\s*(?=(?:[\u03b5\u03f5]|epsilon|eps)\s*_?\s*\{?[0\u2080])"
    r"|\b(?:use|using|take|with)\s+(?:the\s+)?permittivity\s*(?=[.,;)]|$)",
    re.I,
)
_ARTICLES = r"(?:(?:a|an|the|some|pure|distilled|deioni[sz]ed|hot|cold|liquid)\s+){0,3}"
# A substance round the charges, wherever it is named.
_SUBSTANCE = re.compile(
    rf"\b(?:in|within|inside|under|through|by|between)\s+{_ARTICLES}(?:[a-z]+\s+)?"
    r"(?:oil|(?:sea)?water|glass|liquids?|fluids?|solvents?|solutions?|gel|materials?|substances?"
    r"|insulators?|electrolytes?|benzene|toluene|hexane|ethanol|methanol|alcohol|acetone|ether"
    r"|glycer(?:ine?|ol)|paraffin|kerosene|petrol|turpentine|mercury|mica|plastic|rubber|wax"
    r"|porcelain|ceramics?|paper|wood|quartz|silicon|germanium|polythene|polystyrene|teflon|nylon"
    r"|bakelite|ebonite|perspex|resin|amber|sulph?ur|sulfur|ice|acid|honey|milk|blood)\b",
    re.I,
)
# One no list holds, where the words put the charges in it: "placed in olefin", "0.3 m apart in
# octadecane". An instruction ("in standard form", "in detail") puts nothing anywhere.
_ENVIRONMENT = re.compile(
    r"\b(?:(?:plac|situat|locat|suspend|embedd|surround|immers|submerg)ed|put|kept|held|apart"
    r"|\d\s*(?:[cmnk]?m|met(?:er|re)s?))\s+(?:with)?in(?:side)?\s+(?:(?:a|an|the)\s+)?(?=[a-z])",
    re.I,
)
_FREE_OR_DESCRIPTION = re.compile(
    rf"(?:{_VACUUM}|air|si|terms|scientific|which|each|both|total|order|equilibrium|magnitude|"
    r"detail|standard|(?:an?\s+)?empty|(?:the\s+)?(?:middle|same|ground\s+state)|region|contact|"
    r"(?:(?:same|opposite|horizontal|vertical|straight|single|common|[xyz]|[xyz]-?[xyz]|uniform|"
    r"electric|positive|negative|[-+])\s+){0,2}"
    r"(?:diagram|figure|picture|space|line|row|plane|direction|position|axis|field|triangle|square|lab|laboratory))"
    r"\b",
    re.I,
)
_UNIT_WORD = re.compile(r"[a-zµμ]+", re.I)

# The available point-charge laws use free-space permittivity. A material
# or a supplied permittivity changes the law for force, energy and field alike.
_MATERIAL = re.compile(
    r"\b(?:dielectrics?|permittivit\w*|medium(?![-\s]*sized)|kappa|immersed|submerged)\b"
    r"|κ|[εϵ](?!\s*_?\s*\{?[0₀])|\b(?:epsilon|eps)_?\s*r\b",
    re.I,
)


# A redistribution requires a separate solve before its final charges can be used as givens.
_REDISTRIBUTION = re.compile(
    r"\b(?:touch(?:es|ed|ing)?|contact|ground(?:ed|ing)?|earthed|redistribut\w*|discharg\w*|"
    r"transfer(?:s|red|ring)?|connect\w*\s+(?:by|with|via)\s+(?:a\s+)?(?:conducting\s+)?wire)\b",
    re.I,
)


# The same words with no charge moved: the atom's ground state, bodies said not to touch, energy.
_NOT_MOVED = re.compile(
    r"\bground[\s-]+(?:state|level)\b|\b(?:on|above|below)\s+the\s+ground\b"
    r"|(?:\b(?:not|never|without)|n['\u2019]t)\s+(?:(?:in|be|being|make|making|physically)\s+){0,2}"
    r"(?:contact|touch(?:ing)?)\b"
    r"|\benergy\s+(?:(?:that\s+)?(?:is|was|be)\s+)?(?:being\s+)?transferred\b"
    r"|\bwork\s+(?:is\s+)?(?:done|needed|required)\s+(?:to|in)\s+transfer(?:ring)?\b",
    re.I,
)


def charge_moved(text: str) -> bool:
    """A stated charge is shared, transferred or led to earth before the question's state."""
    return _REDISTRIBUTION.search(_NOT_MOVED.sub("", text)) is not None


def _names_a_unit(text: str, at: int) -> bool:
    """ "in millinewtons", "in N": the unit an answer is asked in."""
    word = _UNIT_WORD.match(text, at)
    if word is None:
        return False
    # The catalog's rules read lowercase text: "in n/c" is still N/C.
    return unit_expression(word[0]) is not None or unit_expression(word[0].upper()) is not None


def material_field(text: str) -> bool:
    """An insulating body alone need not change the medium between charges."""
    bare = _FREE_SPACE_SYMBOL.sub("", _FREE_SPACE_CONSTANT.sub("", text))
    if _MATERIAL.search(bare) or _SUBSTANCE.search(text):
        return True
    return any(
        not _FREE_OR_DESCRIPTION.match(text, match.end()) and not _names_a_unit(text, match.end())
        for match in _ENVIRONMENT.finditer(text)
    )
