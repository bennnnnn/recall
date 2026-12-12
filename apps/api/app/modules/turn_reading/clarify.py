"""Whether a ranking question says what it is for."""

from __future__ import annotations

import re

from app.services.text.text_normalize import straighten_apostrophes

# A ranking ask: "the best countries", "top universities", "which laptop should I buy".
_RANKING = re.compile(
    r"\b(?:best|top|ideal|greatest|recommended)\b|\b(?:which|what)\b[^.?!]{0,40}?\bshould\s+"
    r"(?:i|we)\s+(?:buy|get|choose|pick|use|learn|try|visit|move\s+to)\b",
    re.IGNORECASE,
)


# What it is for, after the ranking word: "for business", "to live in", "under $500",
# "in Paris". "For me", "in the world" or "ever" name no purpose: the user's own wants
# are still unknown, and the card may ask them.
_PURPOSE = re.compile(
    r"\b(?:for|to|under|below|within|in)\s+(?!(?:me|us|myself|ourselves|the\s+world|general"
    r"|my\s+(?:needs|situation|case|life))\b)[\w$€£]",
    re.IGNORECASE,
)
# Nor does a person or an occasion that ends the ask: "what should I get my girlfriend for her
# birthday" turns on her taste and the budget, and got a generic list where a card would have
# asked them (QA chat, 2026-12-11). A person, an occasion, or both ("my wife on our
# anniversary", "my dad's birthday", "to get my mom"); "for her programming course" still
# names one (review of #3015).
_FOR_SOMEONE = re.compile(
    r"(?:(?:get|give|buy)\s+)?"
    r"(?:(?:her|him|them|(?:my|our|his|her|their)\s+(?:\w+\s+)?(?:moms?|mums?|mothers?"
    r"|dads?|fathers?|parents?|wives|wife|husbands?|girlfriends?|boyfriends?|partners?"
    r"|friends?|sisters?|brothers?|sons?|daughters?|kids?|children|family|boss(?:es)?"
    r"|teachers?|grandmas?|grandpas?))(?:'s\s+(?:birthday|anniversary|wedding|graduation))?"
    r"|(?:(?:my|our|his|her|their|a)\s+)?(?:birthday|anniversary|wedding|graduation)"
    r"|christmas|valentine'?s(?:\s+day)?|mother'?s\s+day|father'?s\s+day|eid|hanukkah)"
    r"(?:\s+(?:on|for)\s+(?:(?:my|our|his|her|their)\s+)?(?:birthday|anniversary|wedding"
    r"|graduation|christmas|valentine'?s(?:\s+day)?))?",
    re.IGNORECASE,
)
_ASK_END = re.compile(r"[?.!,;]")


def names_its_purpose(text: str) -> bool:
    """A "best X" question that says what it is for, which has a good general answer.

    "What are the best countries for business" got a card asking what mattered most and
    what kind of business, after three suggestions: business was the answer to "best for
    what". "What is the best country?", "the best laptop for me" and "the best gift for my
    dad" still may ask.
    """
    text = straighten_apostrophes(text)
    ranking = _RANKING.search(text)
    if ranking is None:
        return False
    for purpose in _PURPOSE.finditer(text, ranking.end()):
        rest = text[purpose.start() :].split(maxsplit=1)[1]
        clause = _ASK_END.split(rest, maxsplit=1)[0].strip()
        if not _FOR_SOMEONE.fullmatch(clause):
            return True
    return False
