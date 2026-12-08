# ruff: noqa: RUF001 -- the line a reply left with no card ends on, in the app's languages.
"""A practice card is shown right or not at all, its right option in no fixed place, and
numbered on from the chat's last.

The 500-turn chat (2026-12-03) found quiz cards keyed to a wrong option, cards whose
explanation thought aloud ("Wait—the correct option is 13.2 g, so the answer index should be
0"), the right option first on nearly every card, and "Exercise 1" on every card of a lesson.
Each card is held here, after the reply's own repair (``quiz_cards``):

A key the server cannot confirm is not shown unless the card's own working, every step of
its arithmetic right, works it out (``quiz_working``): the STEM chat (2026-12-03/04) still
showed 61.3 m for 62.74, 5.35 for 5.18 and a remainder of 7 for 3, each keyed by working with
a wrong step, and marked the learners who worked them out right wrong. A wrong card is worse
than none.

- The server's answer to its question (``quiz_check``), when it has one of the options' kind:
  the card keeps its key when that is the server's option; a key on another option moves to
  it when the card's working, its second thoughts cut, writes that option, stays when right
  working writes its own key (two readings: the server's value never overrides working),
  and otherwise the card goes, as it does when no option is the server's. Several options
  holding the server's value are no verdict, unless it is exact and the card's key is the
  one written as the server writes it (``quiz_values.verdict``).
- With no such answer, a card goes that still thinks aloud, whose working ends on a value
  that is none of its options (``quiz_arithmetic.working_misses``), writes a wrong step or
  names another option by letter, or, asking for a value, never works its key out.
- The options of a card that stands are shuffled, the key following its option: the same
  card always the same way, so a regenerate or a re-read moves nothing. A card whose options
  name each other ("all of the above") or whose words name one by letter keeps its order; a
  symbol in its maths ("$F = ma$"), a unit ("2.0 A") or a part's "(a)" names none.
- A label ending in a number ("Exercise 1") counts on from the same label's highest number on
  the chat's earlier cards.

A card that goes takes its own "Your turn" heading with it when nothing else is under it, and
a reply left with no card says in one line that its practice question was left out.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections.abc import Iterable, Sequence
from typing import Any

from app.modules.chat.quiz_arithmetic import working_misses
from app.modules.chat.quiz_cards import DOUBT, QUIZ_LANG, card_json, practice_cards
from app.modules.chat.quiz_steps import checked_to
from app.modules.chat.quiz_values import Verdict, reached_option
from app.modules.chat.quiz_working import (
    asks_a_value,
    named_options,
    names_another,
    unlettered,
    worked_to,
    wrong_working,
)
from app.services.text.md_fence_scan import Fence, block_end, map_fence_blocks

# A card's explanation talking about the card rather than the question: what it builds,
# never what it teaches ("the options are built on the one-τ value", "check that number
# against the options", "the answer index should be 0"), or that its options miss the answer
# ("so none of these options is correct; the correct value is 42.6%", shown keyed to 17.0%
# in a live lesson, 2026-12-08), or that names its own key as someone else's ("but the
# question's answer key treats N₂ as limiting instead", "the listed correct option, 2.82 g,
# comes from…", a lesson card keyed 2.82 g whose working left no H₂; live, 2026-12-08). Never
# an explanation that teaches by ruling options out ("Among these options, only a list can be
# changed"; review of #2947).
_ABOUT_THE_CARD = re.compile(
    r"\b(?:answer|option)\s+index\b|\bindex should\b|\bnot (?:in|among|one of) (?:the|these|"
    r"those) (?:list|options|choices|answers)\b|\b(?:against|among) the (?:options|choices)\b|"
    r"\bthe (?:options|choices) (?:are|were) (?:built|wrong|based)\b|\bnone of (?:the|these|"
    r"those) (?:options|choices|answers)\b|\b(?:this|the) (?:question|card|quiz) (?:is|was) "
    r"(?:flawed|wrong|broken)\b|\b(?:answer|option) key\b|\bthe (?:listed|keyed|marked|given) "
    r"(?:correct |right )?(?:option|answer|choice)\b(?!\s+(?:choices|options|answers))",
    re.IGNORECASE,
)
# An option that names others: it has its place among them. Said in the app's languages.
_NAMES_OTHERS = re.compile(
    r"\b(?:all|none|both|neither) of (?:the )?(?:above|these|them|those)\b|"
    r"\b(?:the|all|options?|answers?|choices?) above\b|\babove (?:options?|answers?|choices?)\b|"
    r"\b[A-H] (?:and|or|y|o|et|ou|e|и|или|ve|veya) [A-H]\b|anteriores|ci-dessus|précédent|acima|"
    r"выше|перечисленн|yukarıdaki|hepsi|hiçbiri|उपरोक्त|ከላይ",
    re.IGNORECASE,
)
# Its options named by letter: "option B", "so option a", "The correct answer is B.",
# "Answer: C", "(c)", "C)". Read in the words around the maths, a letter after "answer" or
# before ")" a capital: "$H = 13.2$ m" and "J/(kg°C)" name no option, nor does a part's "(a)"
# on a card whose question has parts (the key stayed first on 11 of 42 STEM cards,
# 2026-12-03).
_BY_LETTER = re.compile(
    r"\b(?i:option|choice)\s*:?\s*\(?[A-Ha-h]\)?(?![\w'])|"
    r"\b(?i:answer)(?:\s+is)?\s*:?\s*\(?[A-H]\)?(?![\w'])|"
    r"(?<![\w°/])\([A-Ha-h]\)|(?<![\w°/(])[A-H]\)"
)
# A question's parts: "(a) Find the 30th term. (b) …".
_PART = re.compile(r"\([a-h]\)")
# A capital A to H standing alone in the words, in any language ("la A", "вариант B"): an
# article "A" before a word is none ("A gas has…"), nor is a quantity's symbol or a unit, a
# letter with an operator or a number beside it ("F = ma", "2 A", "+ C"), or a bracket
# touching it ("F(x)"); "la B (24 m/s)" names B.
_LONE_LETTER = re.compile(r"(?<![\w'’])(?:[B-H]|A(?!\s+\w))(?![\w'’])")
_BESIDE_A_SYMBOL = re.compile(r"[\d+\-−*/=×·^_]")
# Maths in the words: a symbol in it is no option's letter. Kept as a number, so a unit after
# it ("$I = 2.0$ A") still reads as one.
_MATHS = re.compile(r"\$[^$]*\$|\\\(.*?\\\)")


def _words(text: str) -> str:
    """``text`` with its maths as a stand-in number; maths that is one capital alone ("so
    option $A$") is that letter."""
    return _MATHS.sub(lambda found: _maths_letter(found[0]) or " 0 ", text)


def _maths_letter(maths: str) -> str:
    inner = maths.strip("$").removeprefix("\\(").removesuffix("\\)").strip()
    return inner if re.fullmatch(r"[A-H]", inner) else ""


def _names_a_letter(explanation: str) -> bool:
    """The explanation names an option by a letter standing alone in its words."""
    words = _words(explanation)
    for found in _LONE_LETTER.finditer(words):
        before = words[: found.start()].rstrip()[-1:]
        after = words[found.end() :].lstrip()[:1]
        touching = words[found.end() : found.end() + 1]
        beside = _BESIDE_A_SYMBOL.match(before or " ") or _BESIDE_A_SYMBOL.match(after or " ")
        if not beside and touching != "(":
            return True
    return False


# A label that counts: "Exercise 2", "Question 10", "Ejercicio 3"; not "Question 1 of 3",
# "Question 1/3", "Exercise 1.2" or "Q1".
_COUNTED = re.compile(r"^(?P<stem>[^\d\s]+(?: [^\d\s]+)*)(?P<space>\s)(?P<number>\d{1,3})$")
# Where a card that went stood, until the text around it is tidied.
_GONE = "\x00quiz-gone\x00"
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+\S.*$")

# A reply left with no card says so, in the reply's language.
LEFT_OUT = {
    "en": "I left out a practice question here because its answer didn't check out. Ask for "
    "another one and I'll write a new one.",
    "es": "Quité una pregunta de práctica porque su respuesta no era correcta. Pídeme otra y "
    "escribiré una nueva.",
    "fr": "J'ai retiré une question d'entraînement car sa réponse n'était pas juste. "
    "Demande-m'en une autre et j'en écrirai une nouvelle.",
    "pt": "Tirei uma pergunta de prática porque a resposta dela não estava certa. Peça outra "
    "e eu escrevo uma nova.",
    "ru": "Я убрал тренировочный вопрос: его ответ оказался неверным. Попроси другой, и я "
    "напишу новый.",
    "tr": "Bir alıştırma sorusunu çıkardım çünkü cevabı doğru çıkmadı. Başka bir tane iste, "
    "yenisini yazayım.",
    "am": "የልምምድ ጥያቄን አስወጣሁት፤ መልሱ ትክክል አልነበረም። ሌላ ጠይቀኝ፣ አዲስ እጽፋለሁ።",
    "hi": "मैंने एक अभ्यास प्रश्न हटा दिया क्योंकि उसका उत्तर सही नहीं निकला। दूसरा माँगो, मैं नया लिख दूँगा।",
}


def thinks_aloud(explanation: str) -> bool:
    """The explanation second-guesses itself or talks about the card it is on."""
    return bool(DOUBT.search(explanation) or _ABOUT_THE_CARD.search(explanation))


def _options(card: dict[str, Any]) -> list[str] | None:
    options, answer = card.get("options"), card.get("answer")
    if not isinstance(options, list) or len(options) < 2:
        return None
    if not all(isinstance(option, str) for option in options):
        return None
    if not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer < len(options):
        return None
    return options


def _settled_working(explanation: str) -> str:
    """The explanation before its first second thought or word about the card."""
    before = DOUBT.split(explanation, maxsplit=1)[0]
    return _ABOUT_THE_CARD.split(before, maxsplit=1)[0].strip().rstrip(",;:(")


def _second_thought_moves(explanation: str, options: list[str], key: int) -> bool:
    """The explanation thinks aloud and its thought changes the answer: the working before it
    reaches no key, or what follows it reaches another option. "Let's double-check: 2(3) + 1
    = 7" after "x = 3" confirms, and teaches (review of #2745); talk of the card's own
    options or index is never teaching."""
    # "None of these options is prime" is the reason for a keyed "None of these": an option
    # that names the others is no card disowning itself (review of #2947).
    if _ABOUT_THE_CARD.search(explanation) and not _NAMES_OTHERS.search(options[key]):
        return True
    if not DOUBT.search(explanation):
        return False
    before = _settled_working(explanation)
    after = DOUBT.split(explanation, maxsplit=1)[1]
    return reached_option(before, options) != key or reached_option(after, options) not in (
        None,
        key,
    )


def judged(card: dict[str, Any], verdict: Verdict | None) -> dict[str, Any] | None:
    """The card as it may be shown, or None when it goes (the module docstring)."""
    options = _options(card)
    explanation = card.get("explanation")
    if options is None or not isinstance(explanation, str):
        return card
    key = card["answer"]
    doubts = thinks_aloud(explanation)
    if verdict is None:
        return _unconfirmed(card, options, key)
    right = verdict.right
    if right is None:
        return None
    if right == key and not doubts:
        return card
    # Working (an equation, its second thoughts cut) that writes the server's option and no
    # other moves the key there; a sentence the repair wrote ("The answer is 17.6 g.") is no
    # working, nor one naming each root of the question ("the roots are 4 and 3": the
    # larger?), nor one naming its pick by letter, which a move would contradict, nor
    # working with a wrong step.
    before = _settled_working(explanation)
    named = named_options(before, options) if "=" in before else set()
    ends = named == {right} or (not named and worked_to(card, right, before))
    if (
        ends
        and not _BY_LETTER.search(before)
        and not wrong_working({**card, "explanation": before})
    ):
        return {**card, "answer": right, "explanation": before}
    if not doubts and not wrong_working(card) and checked_to(card, key, before):
        # Arithmetic, every step right and from the question's numbers, that comes to its
        # own key, against a solver's reading that reaches another option: two readings, and
        # the server's value is never stamped over working it contradicts. The card stands;
        # a key only restated goes, which stamps nothing either.
        return card
    return None  # a key the server answers otherwise and no right working reaches


def _unconfirmed(card: dict[str, Any], options: list[str], key: int) -> dict[str, Any] | None:
    """A card the server has no word on stands only on its own working: never thinking aloud
    to another answer, never ending on a value that is no option, with no wrong step and no
    other option named by letter, and, when the card asks for a value, working its key out
    (``quiz_working``)."""
    explanation = str(card["explanation"])
    if _second_thought_moves(explanation, options, key) or working_misses(card):
        return None
    if wrong_working(card) or names_another(card):
        return None
    if asks_a_value(card) and not worked_to(card, key, _settled_working(explanation)):
        return None
    return card


def shuffled(card: dict[str, Any]) -> dict[str, Any]:
    """The options in an order of their own, the key on its option (the module docstring)."""
    options = _options(card)
    if options is None or len(options) < 3:
        return card
    question = str(card.get("question", ""))
    words = _words(" ".join([question, str(card.get("explanation", ""))]))
    if _PART.search(question):
        words = _PART.sub(" ", words)
    named = _BY_LETTER.search(words) or _names_a_letter(str(card.get("explanation", "")))
    if any(_NAMES_OTHERS.search(option) for option in options) or named:
        return card
    seed = hashlib.sha256(json.dumps([card.get("question"), options]).encode()).digest()
    order = list(range(len(options)))
    random.Random(seed).shuffle(order)  # noqa: S311 - a card's order, no secret
    return {**card, "options": [options[i] for i in order], "answer": order.index(card["answer"])}


def counted_labels(replies: Iterable[str]) -> dict[str, int]:
    """Each counting label's highest number on these replies' cards, by its words."""
    highest: dict[str, int] = {}
    for reply in replies:
        for card in practice_cards(reply):
            found = _COUNTED.match(card.label)
            if found:
                stem = found["stem"].casefold()
                highest[stem] = max(highest.get(stem, 0), int(found["number"]))
    return highest


def _relabelled(card: dict[str, Any], counted: dict[str, int]) -> dict[str, Any]:
    label = card.get("label")
    found = _COUNTED.match(label.strip()) if isinstance(label, str) else None
    if found is None:
        return card
    stem = found["stem"]
    number = counted.get(stem.casefold(), 0) + 1
    counted[stem.casefold()] = number
    return {**card, "label": f"{stem}{found['space']}{number}"}


def _tidied(text: str) -> str:
    """The text without the marks of cards that went, nor a heading left with nothing
    under it but them."""
    lines = text.split("\n")
    kept: list[str] = []
    for index, line in enumerate(lines):
        if _HEADING.match(line):
            rest = (later for later in lines[index + 1 :] if later.strip())
            following = next(rest, None)
            if following is not None and following.strip() == _GONE:
                after = next(
                    (later for later in lines[index + 1 :] if later.strip() not in ("", _GONE)),
                    None,
                )
                if after is None or _HEADING.match(after):
                    continue
        kept.append(line)
    tidy = "\n".join(kept)
    # Only the blank lines around a card that went close up: a fenced code block's stay.
    tidy = re.sub(rf"\n*{re.escape(_GONE)}\n*", "\n\n", tidy)
    return tidy.strip("\n") + ("\n" if text.endswith("\n") else "")


def held_cards(
    text: str,
    verdicts: Sequence[Verdict | None],
    *,
    earlier: Iterable[str] = (),
    language: str = "en",
) -> str:
    """Each closed card held (the module docstring); ``verdicts`` are the server's, one per
    closed card in order, None where it has none."""
    if f"```{QUIZ_LANG}" not in text:
        return text
    counted = counted_labels(earlier)
    seen = 0
    gone = 0

    def hold(fence: Fence, body: str) -> str:
        nonlocal seen, gone
        verdict = verdicts[seen] if seen < len(verdicts) else None
        seen += 1
        original = text[fence.start : block_end(text, fence)]
        card, _mended = card_json(body)
        if card is None:
            return original
        kept = judged(unlettered(card), verdict)
        if kept is None:
            gone += 1
            return _GONE
        fixed = _relabelled(shuffled(kept), counted)
        if fixed == card:
            return original
        opener = text[fence.start : fence.body_start]
        closer = text[fence.body_end : block_end(text, fence)]
        body_json = json.dumps(fixed, ensure_ascii=False)
        return f"{opener}{fence.opener.prefix}{body_json}\n{closer}"

    held = map_fence_blocks(text, hold, lang=QUIZ_LANG)
    if not gone:
        return held
    tidy = _tidied(held)
    if not practice_cards(tidy):
        tidy = f"{tidy.rstrip()}\n\n{LEFT_OUT.get(language, LEFT_OUT['en'])}"
    return tidy


def closed_cards(text: str) -> list[dict[str, Any] | None]:
    """Each closed quiz card's JSON in order, its options unlettered, None for one that does
    not read."""
    found: list[dict[str, Any] | None] = []

    def note(fence: Fence, body: str) -> str:
        card = card_json(body)[0]
        found.append(None if card is None else unlettered(card))
        return text[fence.start : block_end(text, fence)]

    map_fence_blocks(text, note, lang=QUIZ_LANG)
    return found
