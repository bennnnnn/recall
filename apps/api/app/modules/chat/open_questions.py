# ruff: noqa: RUF001 -- the line is written in each reply language, Turkish too.
"""The line naming a worksheet's questions a reply leaves open, in each reply language."""

from __future__ import annotations

from collections.abc import Sequence

_LINES = {
    "en": "Still to answer: {}. Want me to do them now?",
    "es": "Quedan por responder: {}. ¿Quieres que las haga ahora?",
    "fr": "Il reste à répondre : {}. Tu veux que je les fasse maintenant ?",
    "pt": "Falta responder: {}. Quer que eu faça agora?",
    "ru": "Осталось ответить: {}. Сделать это сейчас?",
    "tr": "Kalan sorular: {}. Şimdi yapmamı ister misin?",
    "am": "ገና ያልተመለሱ፦ {}። አሁን ልሥራቸው?",
    "hi": "इनके जवाब बाकी हैं: {}। क्या अभी कर दूँ?",
}
# More labels than this in a row are said as a range, first to last.
_LISTED = 3


def _named(labels: Sequence[str]) -> str:
    plain = [label.rstrip(".") for label in labels]
    numbers = [int(label) for label in plain if label.isdecimal()]
    in_a_row = not numbers or numbers == list(range(numbers[0], numbers[0] + len(plain)))
    if len(plain) > _LISTED and in_a_row:
        return f"{plain[0]}\u2013{plain[-1]}"
    return ", ".join(plain)


def open_questions_line(
    unanswered: Sequence[str], left_over: Sequence[str], language: str
) -> str | None:
    """The line, or None when nothing is open. ``unanswered``: the questions this reply meant
    to answer; ``left_over``: those past the most one reply answers. Labels as shown."""
    named = [", ".join(label.rstrip(".") for label in unanswered)] if unanswered else []
    if left_over:
        named.append(_named(left_over))
    if not named:
        return None
    return _LINES.get(language, _LINES["en"]).format(", ".join(named))
