"""Read stated and neglected forces in a physics question."""

import re

# Air resistance and what the words say of it. It acts when the words right after it say so
# ("is significant", "must be taken into account", "cannot be ignored", "is not negligible")
# or it is brought in ("with air resistance", "due to air resistance") and nothing after sets
# it aside. Named in a question about it ("why does air resistance matter?") or set aside
# ("ignore air resistance", "taken as zero") it is said to do nothing.
_AIR = re.compile(r"\b(?:air\s+(?:resistance|friction|drag)|drag)\b")
_BROUGHT_IN = re.compile(
    r"\b(?:with|including|considering|taking\s+into\s+account|accounting\s+for|due\s+to)"
    r"\s+(?:the\s+)?$"
)
_SET_ASIDE_WORD = re.compile(
    r"\b(?:neglected|negligible|ignored|disregarded|zero|absent|omitted|excluded)\b"
)
_ACTS_WORD = re.compile(
    r"\b(?:significant|important|present|included|considered|large|considerable|appreciable"
    r"|taken\s+into\s+account|accounted\s+for)\b"
)
_NEGATION = re.compile(r"\b(?:not|never|cannot)\b|n['\u2019]t\b")
# "non-negligible", "non zero": a "non" on the set-aside word itself turns it (review of #3028);
# one on another word ("the non-spherical ball is negligible") does not.
_NON = re.compile(r"\bnon[-\s]?$")
_WORDS_AFTER = 6
# What is said past here is said of another force: "friction acts but damping is negligible".
_OTHER_CLAUSE = re.compile(r"[.,;:?!]|\b(?:but|while|whereas|although|though|yet)\b")
# "drag-free motion", "air resistance free": set aside by its own word (review of #3114).
# Never the "free" of "free fall": "subject to air resistance free falls" brings drag in.
_FREE = re.compile(r"[-\s]free\b(?![\s-]*fall)")


def air_resistance_acts(lower: str) -> bool:
    """The question says air resistance acts on the motion, and does not set it aside."""
    for found in _AIR.finditer(lower):
        said = _said_after(lower, found.end())
        if said == "acts" or (
            said is None and _BROUGHT_IN.search(lower, max(0, found.start() - 40), found.start())
        ):
            return True
    return False


# A set-aside said before the mention: "neglecting air resistance", "in the absence of drag".
# A short list or "the effect of" may stand between: "neglecting friction and air resistance",
# "neglect the effect of air resistance" (review of #3028).
_SET_ASIDE_BEFORE = re.compile(
    # A verb that sets aside may run over a short list or "the effect of" ("neglecting
    # friction and air resistance"); "no" only names the next thing ("no wind and air
    # resistance acts" sets the wind aside, review of #3028).
    r"\b(?:ignor\w*|neglect\w*|disregard\w*)\s+(?:the\s+|any\s+)?(?:effects?\s+of\s+(?:the\s+)?)?"
    r"(?:[a-z]+\s+(?:and|or)\s+(?:the\s+)?)?$"
    # "no friction or air resistance", "without friction and air resistance": one word before
    # the mention, and never "no wind and air resistance acts", read after (review of #3028).
    r"|\b(?:without|no|(?<!non-)(?<!non )negligible|absence\s+of)\s+(?:the\s+|any\s+)?"
    r"(?:[a-z]+\s+(?:or|and)\s+(?:the\s+)?)?$"
)


def air_resistance_set_aside(lower: str) -> bool:
    """The question sets air resistance aside, before its mention ("neglecting air
    resistance") or after it ("air resistance is assumed negligible"); a negation turns
    either ("do not neglect air resistance", "don't ignore drag")."""
    return any(force_set_aside(lower, found) for found in _AIR.finditer(lower))


def unexcluded_air_resistance(lower: str) -> bool:
    """A launch with multiple outputs needs every mention of drag explicitly set aside."""
    return any(not force_set_aside(lower, mention) for mention in _AIR.finditer(lower))


def air_resistance_stated(lower: str) -> bool:
    """Drag is part of the motion: said to act, or named and not set aside in a sentence that
    states ("drag acts on it", "a parachute and drag slow it"), never only in one that asks
    about it ("why does air resistance matter?")."""
    return air_resistance_acts(lower) or any(
        not force_set_aside(lower, mention) and not _in_a_question(lower, mention)
        for mention in _AIR.finditer(lower)
    )


# A sentence that asks about drag rather than states it: "Explain the effect of air
# resistance.", "Discuss why drag matters." (review of #3114).
_ASKING_LEAD = re.compile(r"\s*(?:explain|describe|discuss|comment|suggest|state|why|how|what)\b")


# Drag the question sets rather than asks about: a condition ("if air resistance acts",
# "taking air resistance into account", "with drag") or drag said to act ("drag acts on it;
# how long ...?"), however the sentence ends (review of #3114).
_SET_BEFORE = re.compile(
    r"\b(?:if|when|whenever|with|taking|assuming|assume|given|where|while|includ\w*"
    r"|consider\w*|account\w*|allow\w*)\b[^.?!;:,]*$"
)
_ACTING_AFTER = re.compile(r"\s*(?:also\s+|still\s+)?(?:acts?|acting|is\s+acting|slows?)\b")
_SENTENCE_STOP = re.compile(r"[.!?;](?=\s|$)|\n")


def _in_a_question(lower: str, mention: re.Match[str]) -> bool:
    if _ACTING_AFTER.match(lower, mention.end()):
        return False
    stops = [stop.end() for stop in _SENTENCE_STOP.finditer(lower, 0, mention.start())]
    opened = stops[-1] if stops else 0
    if _SET_BEFORE.search(lower, opened, mention.start()):
        return False
    after = _SENTENCE_STOP.search(lower, mention.end())
    if after is not None and after.group() == "?":
        return True
    if after is None and lower.rstrip().endswith("?"):
        return True
    return _ASKING_LEAD.match(lower, opened) is not None


def force_set_aside(lower: str, mention: re.Match[str]) -> bool:
    """A specific force is explicitly excluded or described as negligible ("drag-free")."""
    if _FREE.match(lower, mention.end()):
        return True
    said = _said_after(lower, mention.end())
    if said is not None:
        return said == "aside"
    before = lower[max(0, mention.start() - 40) : mention.start()]
    aside = _SET_ASIDE_BEFORE.search(before)
    return (
        aside is not None
        and _NEGATION.search(before, max(0, aside.start() - 12), aside.start()) is None
    )


def _said_after(lower: str, end: int) -> str | None:
    """What the words right after a mention say of it: "acts", "aside", or nothing. A
    negation before the word turns it: "cannot be ignored" acts, "not included" is aside."""
    clause = _OTHER_CLAUSE.split(lower[end : end + 60], maxsplit=1)[0]
    words = " ".join(clause.split()[:_WORDS_AFTER])
    found = [m for m in (_SET_ASIDE_WORD.search(words), _ACTS_WORD.search(words)) if m]
    if not found:
        return None
    first = min(found, key=lambda match: match.start())
    negated = (
        _NEGATION.search(words, 0, first.start()) is not None
        or _NON.search(words, 0, first.start()) is not None
    )
    aside = _SET_ASIDE_WORD.fullmatch(first.group()) is not None
    return "aside" if aside != negated else "acts"
