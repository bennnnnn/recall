"""User locale → human-readable language hints for LLM system prompts."""

from __future__ import annotations

from app.core.validation import LOCALE_NAMES as LOCALE_NAMES
from app.core.validation import normalize_locale_code as normalize_locale_code


def locale_display_name(locale: str | None) -> str:
    code = normalize_locale_code(locale)
    return LOCALE_NAMES.get(code, locale or "English")


# An English app got no language line, so a saved "replies in Spanish" and then the Spanish
# reply above it decided: "Teach me how to improve recall" was answered in Spanish, and the
# English messages after it too (2026-10-24).
# The 590-turn live test (2026-12-03): an English chemistry reply went on in Chinese after its
# first sentence (aisha#80, smart-chat), and lines for a card to English-speaking neighbours,
# explained in Spanish for a mother-in-law to forward, were translated into Spanish with the
# explanation (daniel#157). Round 2 (2026-12-06): a Spanish chat's "yes", "Lol" and "Bet" were
# each answered in English (sofia#150, #69, #163).
REPLY_LANGUAGE_ORDER = (
    "A reply language in their custom instructions wins. Otherwise use the language of "
    "their latest message; one with no language of its own (a number, 'ok', code, a photo) "
    "keeps the language of their message before it, and so does a word or two any chat "
    "uses ('yes', 'lol', a greeting, a tapped suggestion). A saved memory, an earlier chat "
    "or an earlier reply never sets it. Write the whole reply in it, never switching partway; "
    "words to be said or read in another language (a translation, a phrase to learn, lines "
    "for someone else) stay in that language."
)


def locale_system_hint(locale: str | None) -> str:
    """The reply language: their instructions, then their message, then the app's."""
    code = normalize_locale_code(locale)
    name = locale_display_name(code)
    return (
        f"Reply in {name}, the app language ({code}), unless they write in or ask for "
        f"another language; when they change the app language, follow it at once. "
        + REPLY_LANGUAGE_ORDER
    )
