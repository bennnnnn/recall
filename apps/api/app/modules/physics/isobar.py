"""Conditions for treating a gas process as one isobar in both the solve and diagram."""

from __future__ import annotations

import re

from app.modules.turn_reading.see_request import asks_for_a_drawing, asks_to_see
from app.services.law_binding.ask import ASK_VERBS

UNSUPPORTED_ISOBAR = "unsupportedisobar"

_ISOBAR = re.compile(
    r"\b(?:isobaric(?:ally)?|(?:constant|fixed|uniform) pressure"
    r"|pressure (?:is |remains |held )?constant)\b",
    re.I,
)
_OTHER_PATH = re.compile(
    r"\b(?:cycle|isothermal\w*|adiabatic\w*|isochoric\w*|stages?|variable|varying)\b", re.I
)
# Area down to zero uses absolute pressure. A relative pressure alone
# gives work against the pressure difference, not total boundary work.
_RELATIVE = re.compile(
    r"\b(?:gauge|gage|relative pressure|(?:above|below|relative to)\s+(?:the\s+)?"
    r"(?:ambient|atmospher\w*|external|reference)|(?:[km]?pa|psi|bar)g)\b",
    re.I,
)
# A return or a second state change may have no additional measurements.
_NEXT_PROCESS = re.compile(
    r"\b(?:and|before|after|followed by)\s+(?:(?:it|the gas|is|a|being|further)\s+)*"
    r"(?:expan\w*|compress\w*|return\w*|cool\w*|heat(?:s|ed|ing)|contract\w*)\b"
    r"|\bconstant (?:volume|temperature)\b",
    re.I,
)
# Heated and so expanding, or cooled and so contracting: one process said with two verbs.
_ONE_PROCESS = re.compile(
    r"\b(?:heat(?:s|ed)(?:\s+up)?|warm(?:s|ed)(?:\s+up)?)\s+and\s+(?:it\s+)?(?=expan)"
    r"|\bcool(?:s|ed)(?:\s+down)?\s+and\s+(?:it\s+)?(?=contract|compress)",
    re.I,
)
_NEGATED_CONSTRAINT = re.compile(
    r"(?:\b(?:non|not|never|no|without)\b|n['\u2019]t\b)"
    r"[\s\-\u2010-\u2014]*(?:\w+\s+){0,4}(?:constant|fixed|uniform|isobaric\w*)\b",
    re.I,
)
_SEQUENCE = re.compile(r"\b(?:then|followed by|subsequently|afterwards?)\b[,\s]*", re.I)


def single_isobar(question: str) -> bool:
    """Require an affirmative constraint. Separate ordered tasks from ordered states."""
    if (
        not _ISOBAR.search(question)
        or _OTHER_PATH.search(question)
        or _RELATIVE.search(question)
        or _NEXT_PROCESS.search(_ONE_PROCESS.sub("", question))
        or _NEGATED_CONSTRAINT.search(question)
    ):
        return False
    for clause in _SEQUENCE.split(question)[1:]:
        if not (ASK_VERBS.match(clause) or asks_for_a_drawing(clause) or asks_to_see(clause)):
            return False
    return True


def pressure_reference_note(question: str) -> str:
    """Keep the pressure datum when a template cannot check the calculation."""
    if not _RELATIVE.search(question) or not re.search(
        r"\b(?:pressure|isobaric|gas|[km]?pa|psi|bar)\b", question, re.I
    ):
        return ""
    return (
        "Distinguish gauge and absolute pressure. Total gas boundary work uses absolute "
        "pressure, so add the reference pressure to gauge pressure first. If that reference "
        "is unspecified, leave it symbolic and explain why the total is undetermined. "
        "Never silently assume an atmosphere. The gauge area alone gives work relative "
        "to that reference. Use a pressure difference directly only when requested. "
    )
