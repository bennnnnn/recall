"""The practice offer's one line, in the app's languages, and reading it back.

Below ``practice_offer`` (which says it after a worked answer) and the passes that ask whether
the last reply ended on it (``practice_asked_for``, ``practice_sections``).
"""

from __future__ import annotations

from app.services.text.text_normalize import collapse_ws

OFFERS: dict[str, str] = {
    "en": "Want to try a similar problem?",
    "es": "¿Quieres intentar un problema parecido?",
    "fr": "Tu veux essayer un problème similaire ?",
    "pt": "Quer tentar um problema parecido?",
    "tr": "Benzer bir problem denemek ister misin?",
    "ru": "Хочешь попробовать похожую задачу?",
    "am": "ተመሳሳይ ጥያቄ መሞከር ትፈልጋለህ?",
    "hi": "क्या आप एक मिलता-जुलता सवाल हल करना चाहेंगे?",
}
_KNOWN = frozenset(collapse_ws(line) for line in OFFERS.values())


def practice_offer(language: str) -> str:
    """The offer in ``language`` (English for one the app lacks)."""
    return OFFERS.get(language, OFFERS["en"])


def ends_on_practice_offer(reply: str | None) -> bool:
    """The reply's last line is the server's offer of a similar problem, in any language."""
    if not reply:
        return False
    lines = [line for line in reply.strip().splitlines() if line.strip()]
    return bool(lines) and collapse_ws(lines[-1]) in _KNOWN
