"""Whether a given's words are a time of day ("3 pm", "15:30", "à 15 h"), which is no
amount of time: an answer worked from it is a clock reading a card would show as hours
(``formal.solve``, step 1)."""

from __future__ import annotations

import re

from app.services.formal.quotes import folded

# A time of day: "3 pm", "4:30 a.m.", "15:30", "7 o'clock" (QA chat, 2026-12-12: trains
# leaving at 3 pm and 4 pm were read as 3 h and 4 h, and the server's 7, meaning 7 pm,
# replaced the reply's right 3 h as "t = 7 h").
_CLOCK_TIME = re.compile(
    r"\b\d{1,2}(?::\d{2})?\s*(?:[ap]\.?\s?m\b\.?|o['\u2019]?clock\b)|\b\d{1,2}:\d{2}\b"
    # In the app's other languages: "à 15 h", "a las 3", "às 15h", "3 de la tarde", "saat 15'te",
    # "в 15 часов", "3 बजे" (review of #3032).
    r"|\b(?:à|às)\s+\d{1,2}\s*(?:h(?:\d{2})?|heures?|horas?)\b|\ba\s+las?\s+\d{1,2}\b(?!\s*horas?\b)"
    # Amharic: the part of the day before the hour ("ከጠዋቱ 3 ሰዓት", 3 in the morning).
    r"|(?:ከጠዋቱ|ከቀኑ|ከሰዓት\s+በኋላ|ከምሽቱ|ከሌሊቱ)\s*\d{1,2}"
    r"|\b\d{1,2}\s*(?:de\s+la\s+(?:mañana|tarde|noche)|da\s+(?:manhã|tarde|noite)"
    r"|du\s+(?:matin|soir)|बजे|час(?:\u0430|ов)?\s+(?:утра|дня|вечера))"
    # Turkish "saat 15" and never a speed's "km/saat 2 saat boyunca" (review of #3032).
    # Turkish "saat 15'te", "saat 3'te": the hour with its case ending, never a duration's
    # "3 saat 60 km/h" or "2 saat 30 dakika" (review of #3032).
    r"|(?<!/)\bsaat\s+\d{1,2}['\u2019](?:de|da|te|ta|e|a)\b|\bв\s+\d{1,2}\s*час"
    # A bare hour after "at", with no unit after it ("leaves at 3 going 60 km/h"; "at 3 s" is
    # a time taken), one of the day's parts ("3 in the afternoon"), and French "vers 15 h"
    # (review of #3032).
    r"|\bat\s+\d{1,2}\b(?!\s*(?:[.,:]\d|[mnpµμu]?s\b|(?:milli|micro|nano|pico)?secs?\b"
    r"|(?:milli|micro|nano|pico)?seconds?\b|mins?\b|minutes?\b"
    r"|h\b|hrs?\b|hours?\b|days?\b|w(?:ee)?ks?\b|months?\b|mo\b|y(?:ea)?rs?\b|decades?\b"
    r"|centur(?:y|ies)\b|m\b|cm\b|mm\b|km\b|kg\b|g\b|mph\b|m/s|km/h|°|%))"
    r"|\b\d{1,2}\s+(?:in\s+the\s+(?:morning|afternoon|evening)|at\s+night)\b"
    r"|\b(?:vers|dès)\s+\d{1,2}\s*h\b",
    re.IGNORECASE,
)


def a_time_of_day(quote: str, question: str) -> bool:
    """The quote, read with the question's words around it ("un train part à 15 h" quoted as
    "15 h"), is a time of day."""
    text, said = folded(question), folded(quote)
    # The quote where it stands whole, never inside a longer number ("5 h" in "à 15 h").
    found = re.search(rf"(?<![\d.,]){re.escape(said)}", text)
    if found is None:
        return _CLOCK_TIME.search(quote) is not None
    at = found.start()
    # Read over the whole question, so a long part of the day ("ከሰዓት በኋላ 3") is seen; the
    # time read must hold the quote: "pendant 3 h, arrive à 18 h" is no time for "3 h".
    end = at + len(said)
    return any(found.start() < end and found.end() > at for found in _CLOCK_TIME.finditer(text))
