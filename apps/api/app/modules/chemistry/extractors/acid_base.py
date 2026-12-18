"""pH, pOH and acid strength: a solution's acidity from its concentration or its constant."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.modules.chemistry.extractors.parsing import (
    _N,
    _search,
)
from app.modules.chemistry.formula_patterns import CHEMICAL_FORMULA, FORMULA_END
from app.modules.chemistry.schemas import ChemistryIntent
from app.services.law_binding.ask import ask_clause

# A second value right after a stated one: "from pH 6 to 4", "pH 2 and 4". A unit after it
# makes it another quantity, in either case ("pH 4 and 25 °C", "to 3 mL", "to 2 SF", "25 C",
# "25 Celsius"; review of #3109, round 2); a capitalised word is no unit ("pH 2 and 4 Which").
_NEXT_VALUE = re.compile(
    rf"\s*(?:to|and|or|then|vs\.?|versus|→|->)\s*({_N})(?!\.?\d)"
    r"(?!\s*(?:[a-zµ°%]|[A-Z](?![a-z])|(?i:celsius|kelvin|fahrenheit)\b))"
)


# A pH stated as a fact of the scale ("pH 7 is neutral") is no value of this solution.
_REFERENCE = re.compile(r"\bneutral\b|\bpure\s+water\b", re.IGNORECASE)
# The solution changed after its value was stated: the asked one is the new solution's
# ("A solution has pH 3. It is diluted 100-fold. What is the new [H+]?", review of #3109).
# Only a verb acting on the solution, or the value asked of the changed one ("the new [H+]",
# "the final pH", "[H+] now"): "then" and "final" alone change nothing ("If the pH is 4,
# then what is [H+]?", "Find the pH, then the pOH", "final answer to 2 s.f."; round 2).
_CHANGED = re.compile(
    r"\b(?:dilut\w*|added|add(?:s|ing)?\s+(?:\d|water|more|some|acid|base)|mix(?:es|ed|ing)?"
    r"|evaporat\w*|neutrali[sz]\w*)\b"
    r"|\b(?:new|final|resulting)\s+(?:pH|pOH|\[|concentration|molarity|hydrogen|hydroxide)"
    r"|(?:\bpH|\bpOH|\]|\bconcentration)\s+(?:is\s+)?now\b",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[.?!](?=\s|$)")


@dataclass(frozen=True, slots=True)
class _Stated:
    """The distinct values a label states, and where the first of them ends."""

    values: tuple[float, ...] = ()
    end: int = 0


def _sentence(text: str, at: int) -> str:
    starts = [match.end() for match in _SENTENCE_END.finditer(text, 0, at)]
    end = _SENTENCE_END.search(text, at)
    return text[starts[-1] if starts else 0 : end.start() if end else len(text)]


def _stated(pattern: str, text: str, flags: int = re.IGNORECASE) -> _Stated:
    """Every distinct value ``pattern`` labels, in order, with a second one run on after it.
    A reference value ("pH 7 is neutral") counts only when nothing else is stated."""
    own: list[tuple[float, int]] = []
    reference: list[tuple[float, int]] = []
    for match in re.finditer(pattern, text, flags):
        found = [float(match.group(1))]
        after = _NEXT_VALUE.match(text, match.end())
        if after is not None:
            found.append(float(after.group(1)))
        kind = reference if _REFERENCE.search(_sentence(text, match.start())) else own
        kind.extend((value, match.end()) for value in found)
    kept = own or reference
    values: list[float] = []
    for value, _ in kept:
        if value not in values:
            values.append(value)
    return _Stated(tuple(values), kept[0][1] if kept else 0)


def _extract_ph(text: str) -> ChemistryIntent | None:
    # pH has to be what was asked. A stated pH beside [H+] is a given, so a
    # conjugate-fraction question is not answered as pH = 4. Each conversion reads one value:
    # a question that states two ("from pH 5 to pH 3", "[H+] = 1e-3 and 1e-5") compares them,
    # and one of them converted answers none of it, so it declines (QA, 2026-12-17).
    asked = ask_clause(text) or ""
    h = _stated(rf"\[H\+?\]\s*=\s*({_N})", text, flags=0)
    if h.values and re.search(r"\bpH\b", asked):
        return _one("ph_from_h", "h", h, text)
    oh = _stated(rf"\[OH-?\]\s*=\s*({_N})", text, flags=0)
    if oh.values and re.search(r"\bpOH\b", asked):
        return _one("poh_from_oh", "oh", oh, text)
    poh = _stated(rf"\bpOH\s*=\s*({_N})", text)
    if poh.values and re.search(r"\bpH\b", text):
        return _one("ph_from_poh", "poh", poh, text)
    # "pH = 4.75", "a pH of 4.75", "pH 4.75"; never "the pH of 0.01 M HCl".
    ph = _stated(rf"\bpH\s*(?:=|of|is|:)?\s*({_N})(?!\s*(?:M|mM|mol)\b)(?!\.?\d)", text)
    # [H+] stated beside the pH is a given, not what is asked ("Find the conjugate fraction").
    if ph.values and not h.values and re.search(r"\[H\+?\]|hydrogen ion", text, re.IGNORECASE):
        return _one("h_from_ph", "ph", ph, text)
    if re.search(r"\b(?:buffer|Henderson)\b", text, re.IGNORECASE):
        pka = _search(rf"\bpK(?:a|ₐ)\s*=\s*({_N})", text)
        base = _search(rf"\[(?:A-|A⁻|base)\]\s*=\s*({_N})", text)
        acid = _search(rf"\[(?:HA|acid)\]\s*=\s*({_N})", text)
        if pka is not None and base is not None and acid is not None:
            return ChemistryIntent(
                kind="acid_base",
                chemistry_op="buffer_ph",
                params={"pka": pka, "base": base, "acid": acid},
            )
    return None


def _one(operation: str, name: str, stated: _Stated, text: str) -> ChemistryIntent | None:
    """The conversion of the one value stated, or None when two are or the solution changes
    after it."""
    if len(stated.values) != 1 or _CHANGED.search(text, stated.end):
        return None
    return ChemistryIntent(
        kind="acid_base", chemistry_op=operation, params={name: stated.values[0]}
    )


_AMPHIPROTIC = re.compile(r"\bamphiprotic\b|\bintermediate form\b", re.IGNORECASE)
_SPECIATION = re.compile(
    r"\b(?:speciation|charge[- ]balance|every species|all species)\b", re.IGNORECASE
)
# Superscript 2 + superscript minus is the typeset charge. Mixed keyboard forms stay too.
_SUP2 = "\u00b2"
_SUP_MINUS = "\u207b"
_UNI_MINUS = "\u2212"
_A2_CHARGE = r"(?:\^2-|2-|" + _SUP2 + _SUP_MINUS + r"|" + _SUP2 + r"-|2" + _UNI_MINUS + r")"
_A2_SPECIES = r"\[A" + _A2_CHARGE + r"\]|(?<![A-Za-z])A" + _A2_CHARGE + r"(?![A-Za-z0-9])"
_A2_BODY = _A2_SPECIES + r"|fully deprotonated"
# The ask names this concentration. "concentration of H+ ... forms A2-" does not.
_A2_ASK = re.compile(
    r"(?:"
    r"(?:what|find|calculate|determine)\s+(?:is\s+)?(?:the\s+)?"
    r"(?:(?:concentration|molarity)\s+)?(?:of\s+)?(?:the\s+)?"
    r"|(?:concentration|molarity)\s+of\s+(?:the\s+)?"
    r")(?:" + _A2_BODY + r")",
    re.IGNORECASE,
)
_KA_STEP = {"1": "1", "2": "2", "₁": "1", "₂": "2"}


def _step_constants(text: str) -> dict[str, float]:
    """pKa1, Ka2, and the same labels with a subscript 1 or 2."""
    found: dict[str, float] = {}
    for match in re.finditer(
        rf"(?<![A-Za-z0-9])(p?Ka)\s*([12₁₂])\s*=\s*({_N})",
        text,
        re.IGNORECASE,
    ):
        kind = "pka" if match.group(1).lower().startswith("p") else "ka"
        found[f"{kind}{_KA_STEP[match.group(2)]}"] = float(match.group(3))
    return found


def _pka_pair(found: dict[str, float]) -> tuple[float, float] | None:
    def one(index: str) -> float | None:
        pka = found.get(f"pka{index}")
        if pka is not None:
            return pka
        ka = found.get(f"ka{index}")
        if ka is None or ka <= 0:
            return None
        return -math.log10(ka)

    first, second = one("1"), one("2")
    if first is None or second is None:
        return None
    return first, second


def _stated_molarity(text: str) -> float | None:
    match = re.search(rf"({_N})\s*M(?![A-Za-z])", text)
    return None if match is None else float(match.group(1))


def _with_concentration(text: str, params: dict[str, float]) -> dict[str, float]:
    molarity = _stated_molarity(text)
    if molarity is not None:
        params["concentration"] = molarity
    return params


def _asks_for_a2(text: str) -> bool:
    if _SPECIATION.search(text):
        return False
    asked = _A2_ASK.search(text)
    if asked is None:
        return False
    # "[A2-] = 1e-6" states the concentration. It does not ask for it.
    return re.match(r"\s*=", text[asked.end() :]) is None


def _extract_acid_solution(text: str) -> ChemistryIntent | None:
    if _AMPHIPROTIC.search(text):
        found = _step_constants(text)
        pka_values = _pka_pair(found)
        if pka_values is None or re.search(r"\bpH\b", text) is None:
            return None
        params = {"pka1": pka_values[0], "pka2": pka_values[1]}
        for key in ("ka1", "ka2"):
            if key in found and f"p{key}" not in found:
                params[key] = found[key]
        return ChemistryIntent(
            kind="acid_base",
            chemistry_op="amphiprotic_ph",
            params=_with_concentration(text, params),
        )
    if _asks_for_a2(text):
        ka2 = _step_constants(text).get("ka2")
        if ka2 is not None:
            return ChemistryIntent(
                kind="acid_base",
                chemistry_op="diprotic_a2",
                params=_with_concentration(text, {"ka2": ka2}),
            )
    if re.search(r"\bweak acid\b", text, re.IGNORECASE):
        pair = _molar_formula(text)
        ka = _search(rf"\bKa\s*=\s*({_N})", text, flags=0)
        if pair and ka is not None:
            return ChemistryIntent(
                kind="acid_base",
                chemistry_op="weak_acid_ph",
                formula=pair[1],
                params={"concentration": pair[0], "ka": ka},
            )
    if re.search(r"\bweak base\b", text, re.IGNORECASE):
        pair = _molar_formula(text)
        kb = _search(rf"\bKb\s*=\s*({_N})", text, flags=0)
        if pair and kb is not None:
            return ChemistryIntent(
                kind="acid_base",
                chemistry_op="weak_base_ph",
                formula=pair[1],
                params={"concentration": pair[0], "kb": kb},
            )
    if re.search(r"\bpolyprotic\b", text, re.IGNORECASE):
        pair = _molar_formula(text)
        ka1 = _search(rf"\bKa1\s*=\s*({_N})", text, flags=0)
        if pair and ka1 is not None:
            return ChemistryIntent(
                kind="acid_base",
                chemistry_op="polyprotic_ph",
                formula=pair[1],
                params={"concentration": pair[0], "ka1": ka1},
            )
    if re.search(r"\bstrong acid\b", text, re.IGNORECASE):
        pair = _molar_formula(text)
        if pair:
            return ChemistryIntent(
                kind="acid_base",
                chemistry_op="strong_acid_ph",
                formula=pair[1],
                params={"concentration": pair[0]},
            )
    if re.search(r"\bstrong base\b", text, re.IGNORECASE):
        pair = _molar_formula(text)
        if pair:
            return ChemistryIntent(
                kind="acid_base",
                chemistry_op="strong_base_ph",
                formula=pair[1],
                params={"concentration": pair[0]},
            )
    ka = _constant(text, "Ka")
    kb = _constant(text, "Kb")
    if ka is not None and re.search(r"\bpKa\b", text):
        return ChemistryIntent(
            kind="acid_base", chemistry_op="ka_kb", target="pKa", params={"ka": ka}
        )
    if kb is not None and re.search(r"\bpKb\b", text):
        return ChemistryIntent(
            kind="acid_base", chemistry_op="ka_kb", target="pKb", params={"kb": kb}
        )
    if ka is not None and re.search(r"\bKb\b", text, flags=0):
        return ChemistryIntent(
            kind="acid_base", chemistry_op="ka_kb", target="Kb", params={"ka": ka}
        )
    if kb is not None and re.search(r"\bKa\b", text, flags=0):
        return ChemistryIntent(
            kind="acid_base", chemistry_op="ka_kb", target="Ka", params={"kb": kb}
        )
    return None


def _molar_formula(text: str) -> tuple[float, str] | None:
    match = re.search(rf"({_N})\s*M\s+({CHEMICAL_FORMULA}){FORMULA_END}", text)
    if match is None:
        return None
    return float(match.group(1)), match.group(2)


def _constant(text: str, symbol: str) -> float | None:
    """A stated Ka or Kb: "Ka = 1.8e-5", "the Kb of NH3 is 1.8e-5", "Ka for HF: 6.8e-4".

    Exactly one value: a second one leaves open which constant the question means.
    """
    values = [
        float(match.group(1))
        for match in re.finditer(
            rf"(?<![A-Za-z]){symbol}(?![A-Za-z0-9])(?:\s+(?:of|for)\s+(?:the\s+)?"
            rf"[A-Za-z0-9()]+(?:\s+(?:acid|ion|base))?)?\s*(?:=|is|was|:)\s*({_N})",
            text,
        )
    ]
    return values[0] if len(values) == 1 else None
