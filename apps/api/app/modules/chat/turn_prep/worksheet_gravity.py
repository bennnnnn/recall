"""The value of g one of a problem's questions takes in place of the shared one."""

from __future__ import annotations

import re

# The value given to g: "g = 10", "take g as 10", never the grams of "5 g = 0.005 kg".
G_VALUE = re.compile(
    r"((?:(?<!\d)(?<!\d )\bg|\b[Dd]ue to gravity)\s*(?:=|\u2248|as|is|of|to be)\s*)(\d+(?:\.\d+)?)"
    r"(\s*(?:(?:m|cm|ft|km)\s*/\s*s(?:ec)?\s*(?:\^?\s*\{?2\}?|\u00b2)"
    r"|(?:m|cm|ft|km)\s*s(?:ec)?\s*(?:\^?\s*\{?[-\u2212]2\}?|\u207b\u00b2)"
    r"|N\s*(?:/\s*kg|kg\s*(?:\^?\s*\{?[-\u2212]1\}?|\u207b\u00b9))"
    r"|(?:met(?:er|re)s?|feet) per second (?:squared|per second)))?"
)


def with_g_of(facts: str, said: str) -> str:
    """``facts`` with the value of g ``said`` gives in place of theirs: a question that takes
    g = 1.6 under "Take g = 10." is worked with its own alone."""
    own = G_VALUE.search(said)
    if own is None:
        return facts
    # With its own unit: 1.6 m/s² under "Take g = 32 ft/s²." is no 1.6 ft/s².
    return G_VALUE.sub(lambda shared: f"{shared[1]}{own[2]}{own[3] or ''}", facts)
