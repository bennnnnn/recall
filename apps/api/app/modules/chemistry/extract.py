"""Conservative text-to-``ChemistryIntent`` extraction.

Each branch requires both a chemistry cue and the complete values needed by a
solver. Incomplete or ambiguous questions remain on the model path; verified
labels are never produced from guessed values.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache

from app.core.readings import reading
from app.modules.chemistry.asked_part import WHOLE_AMOUNT_OPS, asks_an_element_inside
from app.modules.chemistry.binding import bind_chemistry_intent
from app.modules.chemistry.comparison_ask import answers_the_comparison
from app.modules.chemistry.input_text import read_chemistry_text
from app.modules.chemistry.registry import (
    CHEMISTRY_EXTRACTORS,
    UNIT_AWARE_EXTRACTORS,
    Extractor,
)
from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.sig_figs import written_numbers
from app.modules.chemistry.supplied_molar_mass import read_conversion
from app.modules.chemistry.temperature import holds_stated_temperature
from app.services.text.bare_celsius import with_celsius_marked
from app.services.text.number_text import fold_scientific

_MAX_TEXT_LENGTH = 4000
logger = logging.getLogger(__name__)
# Units the labelled templates do not read: they would take "5 mM" as 5 M or kcal as kJ.
# A question written in one is read only by the readers that convert units (the
# Michaelis-Menten reader and the binder, through Pint).
_TEMPLATE_UNREAD_UNIT = re.compile(
    r"(?<![A-Za-z])(?:mM|µM|μM|uM|nM|pM|mmol/L)(?![A-Za-z])|(?i:\bk?cal(?:orie)?s?\b)"
)

EXTRACTORS = CHEMISTRY_EXTRACTORS


# Detection, turn prep and the direct reply each ask about the same line, so one turn
# extracts once. Callers get their own copy, so none can change what the next one reads.
_CACHE_SIZE = 128


def extract_chemistry_intent(text: str) -> ChemistryIntent | None:
    """Return the first complete supported calculation, otherwise ``None``."""
    intent = _extract_chemistry_intent(text)
    return None if intent is None else intent.model_copy(deep=True)


@reading(declined=None)
@lru_cache(maxsize=_CACHE_SIZE)
def _extract_chemistry_intent(text: str) -> ChemistryIntent | None:
    if not text.strip() or len(text) > _MAX_TEXT_LENGTH:
        return None
    readers = UNIT_AWARE_EXTRACTORS if _TEMPLATE_UNREAD_UNIT.search(text) else EXTRACTORS
    # H₂SO₄, Fe³⁺, CuSO4.5H2O and a lowercase "ph" are read as the ASCII the readers know, and
    # a bare C that reads as a temperature as °C (``bare_celsius``, the owner's rule).
    text = fold_scientific(read_chemistry_text(with_celsius_marked(text)))
    intent = read_conversion(text, lambda line: _first_reading(line, readers))
    # A law read at a temperature other than the one the question states, or a solver that
    # holds water at 25 °C asked about another temperature, is no answer to it. Nor is one
    # value an answer to "by what factor" or "how many times": the comparison is asked.
    if (
        intent is None
        or not holds_stated_temperature(text, intent)
        or not answers_the_comparison(text, intent)
        # One element asked inside a compound, answered for the whole compound.
        or (
            intent.chemistry_op in WHOLE_AMOUNT_OPS
            and intent.target is None
            and asks_an_element_inside(text, intent.formula)
        )
    ):
        return None
    return written_numbers(text, intent)


def _first_reading(text: str, readers: tuple[Extractor, ...]) -> ChemistryIntent | None:
    for extractor in readers:
        try:
            intent = extractor(text)
        except Exception:
            # A solver call during extract, such as balancing, must not escape into the turn.
            # The message declines, logged: the extractor that raised is the one the line was
            # meant for, and a later, less specific reader or the law binder must not verify
            # a reading of it instead. CancelledError is a BaseException and still propagates.
            logger.exception(
                "chemistry extractor %s failed",
                getattr(extractor, "__name__", extractor),
            )
            return None
        if intent is not None:
            return intent
    # No template knew the phrasing: read it into a law in its own words.
    return bind_chemistry_intent(text)
