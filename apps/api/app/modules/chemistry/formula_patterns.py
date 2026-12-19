"""The patterns a chemical formula and a written reaction match in a user's text.

Every chemistry reader (the gate, the extractors, the sig-figs and card readers) finds
formulas and equations with these, so they sit below all of them.
"""

from __future__ import annotations

import re

from app.modules.chemistry.formula import LEADING_GROUP
from app.modules.chemistry.input_text import HYDRATE_DOT
from app.modules.chemistry.species import ARROWS

# Formula characters are case-sensitive on purpose: under ``re.IGNORECASE`` "sodium" split into
# "so" + "di" + "um" in Fibonacci-many ways (a 32-letter run cost seconds); ``(?-i:…)`` pins only
# the formula, callers keep their flags. Subscripts are read whole (possessive): given back one
# at a time to a charge ("Fe3+" is Fe, 3, +), a long run of digits took quadratic time.
CHEMICAL_FORMULA = (
    rf"(?-i:(?:e-|{LEADING_GROUP}[A-Z][a-z]?[0-9]*+(?:\([A-Za-z0-9]+\)[0-9]*+)*"
    r"(?:[A-Z][a-z]?[0-9]*+(?:\([A-Za-z0-9]+\)[0-9]?)?)*)"
    r"(?:\^(?:\{\d*[+-]\}|\d*[+-])|\d*[+-])?"
    r"(?:\((?:aq|s|l|g)\))?)"
)
# A formula has ended: no letter, digit or subscript ("CO_x") follows, and no hydrate dot
# or square bracket carries it on. A reader without hydrates declines CuSO4·5H2O, never
# reading its CuSO4; nor is K4[Fe(CN)6] its K4 (chemistry round, 2026-12-18: 156.39 g/mol).
# A full stop with no space after it joins more formula ("X.Y" left unread is no X).
FORMULA_END = rf"(?![A-Za-z0-9_{HYDRATE_DOT}\[\]]|\.[A-Za-z0-9(\[])"
# A formula with a square-bracketed complex, read whole by ``formula.parse_formula``:
# K4[Fe(CN)6], [Cu(NH3)4]SO4. Bounded: a bracket run is at most 40 characters.
BRACKETED_FORMULA = rf"(?-i:(?=[A-Za-z0-9()]*\[)\[?[A-Z][A-Za-z0-9()\[\]{HYDRATE_DOT}]{{1,40}})"
# A formula with the water (or second salt) of a hydrate: CuSO4·5H2O, Na2CO3·10H2O. The input
# reader (``input_text``) writes every hydrate dot as this one character.
SAMPLE_FORMULA = (
    rf"{CHEMICAL_FORMULA}"
    rf"(?-i:(?:{HYDRATE_DOT}\d{{0,2}}(?:[A-Z][a-z]?\d*|\([A-Za-z0-9]+\)\d*)+)*)"
)
ARROW = "(?:" + "|".join(re.escape(arrow) for arrow in ARROWS) + ")"
# Coefficients stop at two digits so a nuclide such as 238U is not "238 U".
_TERM = rf"(?:\d{{1,2}}\s*)?{CHEMICAL_FORMULA}"
# A match may not start inside a token ("CuSO4.5H2O" must not truncate to
# "H2O -> …") and may not end where a bracket, hydrate dot or digit continues.
# A period that ends a sentence ("… -> H2O.") is still allowed.
# A side has at most this many species. Unbounded, a long "Al + Al + …" with no arrow
# was rescanned from every term: quadratic, 0.14 s on the 4,000-character gate window.
# A match never starts after a "+", so a longer side matches nothing rather than its
# last few species.
_MAX_TERMS_PER_SIDE = 24
EQUATION_RE = re.compile(
    rf"(?<![A-Za-z0-9·\[])(?<![A-Za-z0-9]\.)(?<!\+)(?<!\+\s)(?<!\+\s\s)"
    rf"((?:{_TERM}\s*\+\s*){{0,{_MAX_TERMS_PER_SIDE}}}{_TERM}\s*{ARROW}\s*"
    rf"(?:{_TERM}\s*\+\s*){{0,{_MAX_TERMS_PER_SIDE}}}{_TERM})"
    rf"(?![A-Za-z0-9·\]]|\.\d)"
)
