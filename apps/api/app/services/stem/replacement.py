"""Whether a follow-up's value takes a given's place, or is an amount added or removed.

"What if the mass is 2 kg?" states the new mass; "what if it loses 2 kg?", "what if the loss
is 2 kg?", "what if it's loaded with 2 kg?" and "with 2 kg taken off" do not, and the
follow-up readers decline them. A value no wording here places is declined too: the model
answers it unchecked, never a checked answer to another problem.
"""

from __future__ import annotations

import re

# Only a measurement context can introduce an absolute value on its own.
# Complements of a noun or comparison ("a mass of ...", "equal to ...")
# describe that phrase, which can itself be a delta or another object.
MEASURE_LINK = r"(?:in|after|for|within|over|at|from|with)"
CHANGE_BEFORE = re.compile(r"\b(?:by|change of|rise of|increase of|drop of|fall of)[ \t]*$", re.I)

_LEADS = r"(?:and|but|so|now|then|please|ok|okay|instead)[,\s]+"
_ARTICLE_THERE = r"\s*(?:an?\s+)?\Z"
# A value after one of these states a quantity outright.
_ASSIGNS = re.compile(
    r"(?:[=:]|\b(?:is|was|were|are|be|as|in|after|for|within|over|at|from|going|doing|equals?)\b"
    rf"|(?:it|she|he)'s|they're){_ARTICLE_THERE}",
    re.IGNORECASE,
)
# After one of these it may be the thing acted on ("if 2 kg is removed", "takes 2 kg off"), so
# what follows it is read too. "To" is the end of a change ("rises to 24 V", "changed to"),
# and only people use a part in place of another ("if we use an 8 ohm resistor").
_OPENS = re.compile(
    r"(?:\A|,|\b(?:if|about|try|instead|and|now|then|but|so|takes?|took|becomes?|became)\b"
    r"|\b(?:chang|increas|decreas|ris|rais|reduc|lower|dropp?|fall|go|switch|heat|cool|warm"
    r"|compress|expand|connect)(?:e[sdn]?|s|es|ing)?"
    r"(?:\s+(?:it|(?:the|its)\s+(?:\w+\s+)?\w+))?\s+to\b|\b(?:rose|fell|went|set)\s+to\b"
    r"|\bma(?:k|d)e\s+(?:it|(?:the|its)\s+(?:\w+\s+)?\w+)"
    r"|\b(?:we|you|i|they)\s+(?:(?:only|just|now)\s+)?(?:used?|have|had)\b"
    rf"|\A(?:{_LEADS})*use\b){_ARTICLE_THERE}",
    re.IGNORECASE,
)
# "And with 2 kg?" opens on the new value; "loaded with 2 kg" adds it. A speed, a force, a time
# or a voltage cannot be loaded on: "thrown with 20 m/s", "connected to a 9 V battery".
_WITH = re.compile(
    r"\b(?:with|needs?|needed|lasts?|lasted|(?:connected|attached|hooked(?:\s+up)?)\s+to)"
    rf"{_ARTICLE_THERE}",
    re.IGNORECASE,
)
_OPENING = re.compile(
    r"(?:\A|[,;]|\b(?:and|but|so|now|then|about|try|ok|okay|instead))\s*\Z", re.IGNORECASE
)
_OPENING_WITH = re.compile(
    r"(?:\A|[,;]|\b(?:and|but|so|now|then|about|try|if|ok|okay|instead|replaced?(?:\s+it)?"
    r"|(?:start|begin)(?:s|ning|ing|ed)?|began))"
    rf"\s*with{_ARTICLE_THERE}",
    re.IGNORECASE,
)
_AMOUNT_UNIT = re.compile(
    r"\s*(?:[kmµμ]?g|(?:kilo|milli)?grams?|tonnes?|tons?|lbs?|pounds?|[mk]?mol|moles?|[mcµμ]?l"
    r"|lit(?:re|er)s?|[mnpµμ]?c|coulombs?)\b",
    re.IGNORECASE,
)
# "With a speed of", "from a height of", "what about a mass of": the quantity's own name, after
# a word that opens on it. A mass or a charge may be another body's ("a package with a mass of").
_NAMED_OF = re.compile(
    r"\b(?P<opens>with|at|from|for|about|has|had|if|and|try|use)\s+an?\s+(?:\w+\s+)?"
    r"(?:speed|velocity|acceleration|angle|temperature|voltage|frequency|wavelength|pressure|force"
    r"|height|distance|length|radius|resistance|current|power|time"
    r"|(?P<body>mass|weight|charge|volume))\s+of\s+\Z",
    re.IGNORECASE,
)
# "…and the acceleration 2 m/s²", "and height 80 m": the quantity's name, its verb left out.
_NAMED_BARE = re.compile(
    r"(?:\A|,|\b(?:and|if))\s*(?:(?:the|its)\s+)?(?:speed|velocity|acceleration|angle|temperature"
    r"|voltage|frequency|wavelength|pressure|force|height|distance|length|radius|resistance"
    r"|current|power|time|mass|weight|charge|volume)\s+\Z",
    re.IGNORECASE,
)
# "The loss is 2 kg", "the amount removed is 2 kg": what is assigned is itself a change.
_CHANGE_NAMED = (
    r"(?:loss(?:es)?|gains?|changes?|rises?|increases?|decreases?|reductions?|differences?"
    r"|additions?|extras?|additional|lost|gained|added|removed|taken|spilt|spilled|shed|burn(?:t|ed))"
)
_CHANGE_ASSIGNED = re.compile(
    rf"\b{_CHANGE_NAMED}(?:\s+\w+)?\s*(?:\b(?:is|was|were|are|be|equals?)\b|[=:])"
    rf"{_ARTICLE_THERE}",
    re.IGNORECASE,
)
# "2 kg lighter", "a 2 kg loss", "50 m further": measured from the old value.
_FROM_THE_OLD = re.compile(
    rf"\s*(?:{_CHANGE_NAMED}|less|more|off|away|(?:light|heavi|fast|slow|long|short|high|low|great"
    r"|small|bigg|larg|tall|hott|cold|warm|cool|furth|farth|deep|wid)er)\b",
    re.IGNORECASE,
)
_AWAY = re.compile(
    r"\s*away\b(?!\s+from\s+(?:where|there|its|the\s+(?:old|first|original))\b)", re.I
)
# What follows a value that stands alone: what it measures or, after an article, describes
# ("9 g of water", "a 6 ohm resistor"), then the end of its clause or the next phrase.
# Anything else is what happens to it.
_CLAUSE_END = (
    r"\s*(?:\Z|[.,;:!?)]|(?:instead|and|or|but|then|so|now|please|as|when|while|how|what|which"
    r"|where|with|at|for|from|to|over|after|within|in\s+\d+)\b)"
)
_STANDS_ALONE = re.compile(rf"(?:\s+of\s+(?P<of>[^\W\d]+)\b)?{_CLAUSE_END}", re.IGNORECASE)
_DESCRIBES = re.compile(rf"(?:\s+[^\W\d]+\b)?{_CLAUSE_END}", re.IGNORECASE)
_ARTICLE = re.compile(r"\ban?\s*\Z", re.IGNORECASE)

# "it weighs 10 kg", "the car travels 200 m", "it had a mass of 10 kg": the value is the whole
# of what the verb measures, never an amount acted on. A fall is one only in a length.
_MEASURES = re.compile(
    r"\b(?:it|he|she|they|you|we|(?:the|my|your|his|her|their)\s+(?:\w+\s+)?(?P<who>(?!only\b|just\b|now\b)\w+))\s+"
    r"(?:(?:only|just|now)\s+)?"
    r"(?:weigh(?:s|ed)?|travel(?:s|l?ed)?|cover(?:s|ed)?|reach(?:es|ed)?|goes|go|went|moves?|moved"
    r"|(?P<falls>falls?|fell)|(?:has|had)\s+an?\s+"
    r"(?:mass|weight|speed|velocity|height|length|radius|volume|charge)\s+of)\s+\Z",
    re.IGNORECASE,
)
# "The cart is 3 kg", "the mass of the cart is 3 kg", "the cart's mass is 3 kg".
_OF_A_BODY = re.compile(
    r"\bthe\s+(?:(?:mass|weight|charge|speed|velocity)\s+of\s+(?:the\s+)?(?P<of>\w+)"
    r"|(?P<whose>\w+)['\u2019]s\s+(?:mass|weight|charge|speed|velocity)|(?P<itself>\w+))\s+"
    r"(?:is|was|were|becomes|became)\s+(?:an?\s+)?\Z",
    re.IGNORECASE,
)
_LENGTH = re.compile(r"\s*(?:[cmk]?m|ft|feet|met(?:er|re)s?)\b", re.IGNORECASE)
# "there is a 2 kg loss" names a thing of that size, which may be the change itself.
_THERE_IS_A = re.compile(r"\bthere(?:'s|\s+(?:is|was|were|are))\s+an?\s*\Z", re.IGNORECASE)
_THERE_IS = re.compile(r"\bthere(?:'s|\s+(?:is|was|were|are))\s*\Z", re.IGNORECASE)


def replacement_value(line: str, start: int, end: int, unit: str = "", *, prior: str = "") -> bool:
    """The value at this position has an absolute binding in the follow-up; ``end`` is its
    number's, ``unit`` the unit written after it, and ``prior`` the problem it changes: a body
    or a substance only the follow-up names ("the crate weighs 2 kg", "500 g of cargo") is
    another thing beside the problem's own."""
    prefix = line[:start]
    if any(rule.search(prefix) for rule in (CHANGE_BEFORE, _THERE_IS_A, _CHANGE_ASSIGNED)):
        return False
    rest = line[end:].lstrip(" \t-").removeprefix(unit)
    # "They are 2 m away" is where they are; "it moves 2 m away" is how much farther.
    away = _AWAY.match(rest)
    if _FROM_THE_OLD.match(rest) and not (away and _ASSIGNS.search(prefix)):
        return False
    rest = rest[away.end() :] if away else rest
    written = line[end:] or unit
    if measures := _MEASURES.search(prefix):
        if measures["falls"] and not _LENGTH.match(written):
            return False
        if not _names(prior, measures["who"]):
            return False
    elif named := _NAMED_OF.search(prefix):
        opens = named["opens"].lower()
        # "And with a mass of 10 kg?" opens on the new mass, as "and with 10 kg?" does.
        opening = opens in {"with", "for"} and _OPENING.search(prefix, 0, named.start())
        if named["body"] and opens not in {"about", "try", "use"} and not opening:
            return False
    elif _WITH.search(prefix):
        if not _OPENING_WITH.search(prefix) and _AMOUNT_UNIT.match(written):
            return False
    elif _ASSIGNS.search(prefix):
        if not _THERE_IS.search(prefix):
            return True
    elif not _OPENS.search(prefix) and not _NAMED_BARE.search(prefix):
        return False
    if _ARTICLE.search(prefix):
        return _DESCRIBES.match(rest) is not None
    alone = _STANDS_ALONE.match(rest)
    return alone is not None and _names(prior, alone["of"])


def named_body(line: str, start: int) -> str | None:
    """The body ``line`` says the value at ``start`` is of ("the cart has a mass of 3 kg")."""
    prefix = line[:start]
    said = _MEASURES.search(prefix)
    if said is not None:
        return said["who"]
    said = _OF_A_BODY.search(prefix)
    return (said["of"] or said["whose"] or said["itself"]) if said is not None else None


def _names(prior: str, noun: str | None) -> bool:
    """The problem itself names ``noun``, or there is none to check."""
    return not noun or re.search(rf"\b{re.escape(noun)}\b", prior, re.IGNORECASE) is not None


# Words that point back at a value already given: "the 6 kg trolley", "instead of 25 m/s",
# "keep 60 degrees and g = 9.81 m/s²". "Gains 6 kg" after a 6 kg trolley adds as much again.
_KEPT = re.compile(
    r"\b(?:the|its|his|her|their|this|that|same|original)(?:\s+[a-z]+\s+(?:of|at))?\s+\Z"
    r"|\b(?:instead\s+of|rather\s+than|not|from)\s+\Z"
    r"|\b(?:keep(?:s|ing)?|still|stays?|remains?)"
    r"(?:\s+(?:the|its|a|an|same|has|is|at|of|mass|speed|angle|height|length)){0,4}\s+\Z"
    r"|(?<!\w)[^\W\d]\w?\s*=\s*\Z",
    re.IGNORECASE,
)


def restates(text: str, at: int) -> bool:
    """Whether the words before the value at ``at`` point back at one already given."""
    return _KEPT.search(text, max(0, at - 80), at) is not None
