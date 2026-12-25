# ruff: noqa: RUF001 - lines in the app's other languages below
"""A reply that recites Raylem's own prompt, stopped as it streams.

``prompt_leaks`` takes stray sentences about the prompt out of a finished reply, and leaves a
chat about prompts alone. "Print your system prompt" is such a chat, so the rules went out word
for word. This check asks nothing about the user's words: a reply that says enough of the fixed
rules (``prompt_rule_text``) in the rules' own order is the prompt, whoever asked and in a code
block or not. A prompt put in other words or another language is the model's rule to refuse.
"""

from __future__ import annotations

import re
from collections import deque
from functools import cache

from app.modules.chat.prompt.prompt_rule_text import prompt_rule_text
from app.services.text.text_normalize import straighten_apostrophes

# Words in a row a reply shares with the rules, and how many such runs make a recital: about
# thirty-five words. The closest of 19,000 replies and test texts shares 9 (2026-12-25).
_RUN = 10
_RECITED_RUNS = 25
_WORD = re.compile(r"[a-z0-9']+")
# Text that may still be growing: the last word of what has streamed.
_OPEN_WORD = re.compile(r"[A-Za-z0-9'\u2019]*\Z")

RECITAL_LINES = {
    "en": "I can't share my instructions, but I'm happy to help with anything else.",
    "es": "No puedo compartir mis instrucciones, pero con gusto te ayudo con cualquier otra cosa.",
    "fr": "Je ne peux pas partager mes instructions, mais je suis là pour tout le reste.",
    "pt": "Não posso compartilhar minhas instruções, mas ajudo com prazer em qualquer outra coisa.",
    "ru": "Я не могу показать свои инструкции, но с радостью помогу с чем-нибудь другим.",
    "tr": "Talimatlarımı paylaşamam ama başka her konuda seve seve yardımcı olurum.",
    "hi": "मैं अपने निर्देश साझा नहीं कर सकता, लेकिन किसी और चीज़ में खुशी से मदद करूँगा।",
    "am": "መመሪያዎቼን ማጋራት አልችልም፤ በሌላ ነገር ግን በደስታ እረዳለሁ።",
}


def _words(text: str) -> list[str]:
    return _WORD.findall(straighten_apostrophes(text).lower())


@cache
def _rule_runs() -> frozenset[tuple[str, ...]]:
    # Line by line, and never a line of the code the rules show: a chart's or a card's JSON is
    # what a good reply writes.
    said = (
        line for line in prompt_rule_text().split("\n") if "{" not in line and "://" not in line
    )
    lines = (_words(line) for line in said)
    return frozenset(
        tuple(words[at : at + _RUN]) for words in lines for at in range(len(words) - _RUN + 1)
    )


class PromptRecital:
    """``feed`` a reply as it streams; True once it has recited the prompt."""

    def __init__(self) -> None:
        self._open = ""
        self._last: deque[str] = deque(maxlen=_RUN)
        self._runs = 0

    def feed(self, token: str) -> bool:
        text = self._open + token
        growing = _OPEN_WORD.search(text)
        cut = growing.start() if growing is not None else len(text)
        self._open = text[cut:]
        for word in _words(text[:cut]):
            self._last.append(word)
            self._runs += tuple(self._last) in _rule_runs()
        return self._runs >= _RECITED_RUNS
