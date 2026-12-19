"""The server's answers to a question a model wrote down as maths, as a card draws them."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.services.stem.rounding_rule import number_latex


@dataclass(frozen=True)
class FormalValue:
    """The server's value for one part the question asks ("" for the whole question)."""

    part: str
    symbol: str
    value: float
    unit: str
    # The value with each standard constant it uses anywhere in its tolerance (g as 9.8
    # or 10): a reply in that range made an assumption, not an error.
    low: float
    high: float
    # The numbers, as the question writes them, this value is worked out from.
    uses: tuple[float, ...]
    # The setup's own answer agrees; None when it gave none.
    agrees: bool | None = None
    axis_label: str = ""
    axis_sign: int = 1

    @property
    def card_value(self) -> str:
        """The value as card maths: "31.07\\ \\mathrm{m}"."""
        return card_maths_of(self.value, self.unit) + self.axis_latex

    @property
    def axis_latex(self) -> str:
        if not self.axis_label or self.value == 0:
            return ""
        sign = "+" if self.axis_sign == 1 else "-"
        return rf"\quad ({sign}:\ \text{{{self.axis_label}}})"


@dataclass(frozen=True)
class StatedConflict:
    """A relation the question's values must keep and do not (a lever said to balance whose
    moments differ): ``left`` and ``right`` are its two sides as card maths, ``broken`` the
    relation they stand in ("\\neq", ">", "<")."""

    meaning: str
    left: str
    broken: str
    right: str
    # The relation itself in the setup's symbols, as maths ("MA \\le VR"), said when the
    # setup gave it no words.
    relation: str = ""


@dataclass(frozen=True)
class FormalWorking:
    """Display rows from one grounded setup and its unique, checked solution."""

    target: str
    givens: tuple[str, ...]
    equations: tuple[str, ...]
    substitutions: tuple[str, ...]


@dataclass(frozen=True)
class FormalAnswer:
    """What the server worked out from the model's setup: each part's value whose setup
    answer agrees with it, and the checks the question's own values break."""

    values: tuple[FormalValue, ...] = ()
    conflicts: tuple[StatedConflict, ...] = ()
    working: FormalWorking | None = None
    from_relations: bool = False
    # Why the reading may share the reply's misreading (``formal.doubts.reading_doubts``).
    doubts: tuple[str, ...] = ()
    # The model alias that wrote the setup down ("" when unknown).
    reader: str = ""
    # Every value the server worked out from the setup, the setup's own answer agreeing or
    # not: a reader's own number is mental arithmetic, its equations the reading. Only a card
    # two companies read alike is held to these (``chat.formal_turn``), and only to check it.
    solved: tuple[FormalValue, ...] = ()
    # What the question does not give that its answer needs, read where the setup was not
    # solvable: no value then, only these (``FormalProblem.missing``).
    missing: tuple[str, ...] = ()
    # The unit of the value the question asks for, beside ``missing``.
    asked_unit: str = ""


def card_maths_of(value: float, unit: str) -> str:
    from app.services.formal.money import currency_mark, money_latex

    mark = currency_mark(unit)
    if mark is not None:
        return money_latex(value, mark)  # a sum of money, to the cent
    return f"{number_latex(value)}\\ {unit_latex(unit)}".rstrip("\\ ")


# Unit spellings pint reads, as a card draws them.
_UNIT_LATEX = {
    "degC": "^\\circ\\mathrm{C}",
    "delta_degC": "^\\circ\\mathrm{C}",
    "degF": "^\\circ\\mathrm{F}",
    "degree": "^\\circ",
    "ohm": "\\Omega",
    "percent": "\\%",
    "%": "\\%",
}


def unit_latex(unit: str) -> str:
    """``m/s^2`` as ``\\mathrm{m/s^{2}}``; "" for a pure number."""
    text = unit.strip()
    if not text or text == "dimensionless":
        return ""
    if text in _UNIT_LATEX:
        return _UNIT_LATEX[text]
    # A count per measure (drops/min written "1/min") reads "min^{-1}", never "1/min".
    if text.startswith("1/") and not re.search(r"[/*^ ]", text[2:]):
        text = f"{text[2:]}^-1"
    text = re.sub(r"\*\*|\^", "^", text)
    text = re.sub(r"\^(-?\d+)", r"^{\1}", text)
    # One backslash: two are a LaTeX line break (N*m showed a break, then "cdot").
    product = re.sub(r"\s*\*\s*", "\\\\cdot ", text)
    return f"\\mathrm{{{product}}}"


def answer_of(result: dict[str, Any]) -> FormalAnswer | None:
    """A solved setup's ``FormalResult`` JSON as the answer a reply is held to; for one the
    setup could not solve for want of a value, only what is missing."""
    if not result.get("solved"):
        missing = tuple(str(item) for item in result.get("missing") or [] if str(item).strip())
        unit = str(result.get("asked_unit") or "")
        return FormalAnswer(missing=missing, asked_unit=unit) if missing else None
    from_relations = result.get("from_relations") is True
    solved = tuple(
        FormalValue(**{**value, "uses": tuple(value.get("uses") or ())})
        for value in result.get("answers") or []
    )
    values = tuple(value for value in solved if from_relations or value.agrees is True)
    # A broken check is said only of a setup whose own answers all agree with the server's:
    # a misread setup (the wrong arms) would open a right reply with a false contradiction.
    agreed = [value.get("agrees") for value in result.get("answers") or []]
    trusted = bool(agreed) and all(agree is True for agree in agreed)
    conflicts = tuple(
        StatedConflict(**conflict) for conflict in (result.get("conflicts") or []) if trusted
    )
    raw_work = result.get("working")
    working = (
        FormalWorking(
            target=raw_work["target"],
            givens=tuple(raw_work["givens"]),
            equations=tuple(raw_work["equations"]),
            substitutions=tuple(raw_work["substitutions"]),
        )
        # Every value asked, each the setup's own answer: one working shows them all.
        if raw_work and (from_relations or trusted)
        else None
    )
    if not values and not conflicts and not solved:
        return None
    doubts = tuple(str(doubt) for doubt in result.get("doubts") or ())
    return FormalAnswer(values, conflicts, working, from_relations, doubts, solved=solved)
