"""A message plainly in the app's language is answered in it, whatever a memory says.

With "User prefers replies in Spanish" saved, an English app's "Teach me how to improve
recall" was answered in Spanish three times in three, though the language line ranked a
saved memory last (2026-10-24). The note beside the message names the app's language, and
only that: a misread message gets no note, never a wrong one.
"""

from __future__ import annotations

import pytest

from app.modules.chat.reply_language import (
    allows_english_lesson,
    message_reply_language,
    reply_language_hint,
)


@pytest.mark.parametrize(
    ("query", "locale", "language"),
    [
        ("Teach me how to improve recall", "en", "English"),
        ("What?", "en", "English"),
        ("What’s my name?", "en", "English"),  # the iPhone's apostrophe
        ("TypeError: NoneType object is not subscriptable", "en", "English"),
        ("Write a two-line email to my landlord saying the rent is late", "en", "English"),
        ("Explain `for i in range(10)` to me please", "en", "English"),
        ("¿Qué es la fotosíntesis? ¿Y cómo funciona en las plantas?", "es", "Spanish"),
        ("Привет, как дела?", "ru", "Russian"),
        ("मुझे पायथन के बारे में बताओ", "hi", "Hindi"),
        ("जर्मनी में मौसम कैसा है?", "hi", "Hindi"),  # in Germany, no language named
        # Another of the app's languages than the app's own: the message's, not the app's.
        ("¿Qué es la fotosíntesis? ¿Y cómo funciona en las plantas?", "en", "Spanish"),
        ("የኢትዮጵያ ዋና ከተማ ማን ናት? በዝርዝር ንገረኝ።", "en", "Amharic"),
        ("Расскажи подробно о Москве.", "en", "Russian"),
    ],
)
def test_a_message_plainly_in_an_app_language_is_answered_in_it(
    query: str, locale: str, language: str
) -> None:
    hint = reply_language_hint(query, [], None)
    assert hint is not None and hint.startswith(f"Write this reply in {language},")


@pytest.mark.parametrize(
    ("query", "locale"),
    [
        # One stray word is no language: names, places, a loanword.
        ("Los Angeles weather", "en"),
        ("MIT admission requirements", "en"),
        ("Des Moines restaurants", "en"),
        ("Hey, ¿qué tal?", "en"),
        ("Necesito help con mi tarea", "en"),
        # Words two languages share: German "was", Italian "i", Spanish "has".
        ("Was ist das?", "en"),
        ("Was ist das?", "de"),
        ("Quali sono i migliori libri?", "en"),
        ("¿Has visto la película?", "en"),
        # English titles, quotes and code inside another language, and languages the app
        # does not offer, whose "to" and "is" read as English.
        ("Quiero aprender sobre The Beatles y su historia", "en"),
        ("Hazme un resumen de la serie How I Met Your Mother", "en"),
        ('Mi jefe me dijo: "please send the report by Friday". ¿Cómo le respondo?', "en"),
        ("¿Por qué falla esta consulta? SELECT * FROM users WHERE id IS NOT NULL", "en"),
        ("Co to jest fotosynteza?", "en"),
        ("Wat is fotosynthese?", "en"),
        ("Ek het my sleutels verloor", "en"),
        ("El Paso to Los Angeles flights", "es"),
        # The dotless i of Turkish is not every English "i".
        ("Is my CV good? I'm applying in İstanbul", "en"),
        # A word in another script is not the message's language.
        ("Remind me to call Дмитрий tomorrow", "en"),
        ("remind me to call Getachew ነገ at 10am", "en"),
        # No language at all.
        ("Mi código: for i in range(10): print(i)", "es"),
        ("ok", "en"),
        ("17:00", "en"),
        ("👍", "en"),
    ],
)
def test_a_message_plainly_in_no_app_language_gets_no_note(query: str, locale: str) -> None:
    assert reply_language_hint(query, [], None) is None


@pytest.mark.parametrize(
    "query",
    [
        "Write an email in Spanish to my landlord",
        "Answer in French: what is a verb?",
        "translate good morning to Spanish",
        "Reply in Spanish from now on",
        "जर्मन में जवाब दो",
        "इसका अनुवाद करो",
        # "English" with the dotted ज़ as a letter and its dot, and as one sign (U+095B).
        "अंग्रेज\u093cी में जवाब दो",
        "अंग्रे\u095bी में जवाब दो",
    ],
)
def test_a_message_that_names_a_language_chooses_it(query: str) -> None:
    assert reply_language_hint(query, [], None) is None


@pytest.mark.parametrize("earlier", ["reply in Spanish from now on", "Teach me Spanish"])
def test_a_language_named_earlier_in_the_chat_stays_theirs(earlier: str) -> None:
    """Only as a language: "Best Italian restaurants near me?" names none."""
    prior = [("user", earlier), ("assistant", "¡Claro!")]
    assert reply_language_hint("Teach me how to improve recall", prior, None) is None


@pytest.mark.parametrize(
    "earlier", ["Contéstame en inglés a partir de ahora", "Back to English, please."]
)
def test_a_line_in_the_language_the_chat_named_last_is_held_to_it(earlier: str) -> None:
    """Their choice, then a line in it: the note holds the reply to it (an English follow-up
    after "Back to English" got the earlier Amharic turns' headings, 2026-12-17)."""
    prior = [("user", earlier), ("assistant", "Sure!")]
    hint = reply_language_hint("Teach me how to improve recall", prior, None)
    assert hint is not None and hint.startswith("Write this reply in English")


@pytest.mark.parametrize(
    "query",
    [
        "I have English class tomorrow, can you help me prepare for it?",
        "What are some English words that come from Spanish?",
    ],
)
def test_a_language_named_as_a_subject_leaves_the_standing_choice(query: str) -> None:
    """Review of #3106: after "Reply in Spanish from now on", these got an English note."""
    prior = [("user", "Reply in Spanish from now on."), ("assistant", "¡Claro!")]
    assert reply_language_hint(query, prior, None) is None


@pytest.mark.parametrize(
    "instructions",
    ["Always answer in Amharic.", "Responde siempre en inglés.", "Antworte immer auf Englisch."],
)
def test_custom_instructions_naming_a_language_win(instructions: str) -> None:
    query = "Teach me how to improve recall"
    assert reply_language_hint(query, [], instructions) is None


def test_other_custom_instructions_leave_the_note() -> None:
    assert reply_language_hint("Teach me how to improve recall", [], "Be brief.")


@pytest.mark.parametrize(
    "earlier", ["Best Italian restaurants near me?", "How do I make French toast?"]
)
def test_a_language_word_as_an_adjective_names_no_language(earlier: str) -> None:
    prior = [("user", earlier), ("assistant", "Here you go.")]
    assert reply_language_hint("Teach me how to improve recall", prior, None)


# Round 2 (2026-12-06): an English app, a Spanish chat. "yes" after a Spanish problem got the
# English note and an English reply (sofia#150).
_SPANISH_PROBLEM = (
    "check my work porfa: me piden preparar 500 mL de una solución 0,5 M de glucosa "
    "(180 g/mol), he calculado 45 g, está bien?"
)


# "ok thanks", "Lol" and "Bet" were never read as English: guards that they stay noteless.
@pytest.mark.parametrize("query", ["yes", "thanks", "ok thanks", "yes please", "Lol", "Bet"])
def test_a_short_line_after_another_language_gets_no_app_language_note(query: str) -> None:
    prior = [("user", _SPANISH_PROBLEM), ("assistant", "Sí, está bien. ¿Quieres otro?")]
    assert reply_language_hint(query, prior, None) is None


@pytest.mark.parametrize("query", ["yes", "thanks"])
def test_a_short_line_after_the_app_s_language_keeps_the_note(query: str) -> None:
    prior = [("user", "What is the derivative of x^2?"), ("assistant", "It is 2x.")]
    assert reply_language_hint(query, prior, None)


def test_a_short_first_line_keeps_the_note() -> None:
    assert reply_language_hint("thanks", [], None)


def test_a_full_english_line_after_spanish_keeps_the_note() -> None:
    """Only a word or two is the chat's: a whole English question is English."""
    prior = [("user", _SPANISH_PROBLEM), ("assistant", "Sí, está bien.")]
    query = "What is the molar mass of glucose and how do you work it out?"
    assert reply_language_hint(query, prior, None)


def test_a_window_ending_on_the_turn_s_own_line_reads_the_line_before_it() -> None:
    """``layout_language`` passes the chat's recent rows, which end on the turn's own line:
    the line before it is the one that holds the language (review of #2873)."""
    prior = [("user", _SPANISH_PROBLEM), ("assistant", "Sí, está bien."), ("user", "yes")]
    assert message_reply_language("yes", prior, None) is None


def test_a_short_line_after_a_short_line_reads_the_conversation() -> None:
    """A Spanish problem, "yes", a Spanish card, then "thanks": "yes" holds no language, so
    the Spanish problem is the conversation's (review of #2873)."""
    prior = [
        ("user", _SPANISH_PROBLEM),
        ("assistant", "Sí, está bien. ¿Quieres otro?"),
        ("user", "yes"),
        ("assistant", "Necesitas preparar 250 mL de una disolución 0,2 M…"),
    ]
    assert reply_language_hint("thanks", prior, None) is None


def test_a_short_line_after_a_plainly_other_language_gets_no_note() -> None:
    prior = [
        ("user", "Hola, ¿me puedes explicar por qué el cielo es azul durante el día?"),
        ("assistant", "Claro: la luz azul se dispersa más."),
    ]
    assert reply_language_hint("yes", prior, None) is None


@pytest.mark.parametrize(
    "query", ["What is entropy?", "why is that so?", "Explain it again", "I don’t know"]
)
def test_three_words_of_english_are_english(query: str) -> None:
    """A question of its own is no word any chat uses, curly apostrophe or not (review of
    #2873)."""
    prior = [("user", _SPANISH_PROBLEM), ("assistant", "Sí, está bien.")]
    assert reply_language_hint(query, prior, None)


@pytest.mark.parametrize("query", ["What?", "what?"])
def test_saying_the_reply_was_missed_in_english_asks_for_english(query: str) -> None:
    """The reply-missed note asks for English, and so does this one: no two orders."""
    prior = [("user", _SPANISH_PROBLEM), ("assistant", "Sí, está bien.")]
    assert reply_language_hint(query, prior, None)


@pytest.mark.parametrize(
    "earlier",
    [
        "Can you help me rewrite my résumé summary for a nurse job?",
        "How do I make a good café latte at home?",
        "I need a plan for my trip to Los Angeles and San Diego",
    ],
)
def test_an_english_line_with_a_foreign_word_keeps_the_note(earlier: str) -> None:
    """One accented or borrowed word is no other language (review of #2873)."""
    prior = [("user", earlier), ("assistant", "Sure.")]
    assert reply_language_hint("thanks", prior, None)


def test_a_hindi_word_is_one_word() -> None:
    """ "धन्यवाद" after an English line, on a Hindi app: a word any chat uses (review of
    #2873)."""
    prior = [("user", "What is the derivative of x squared and why?"), ("assistant", "2x.")]
    assert reply_language_hint("धन्यवाद", prior, None) is None


def test_english_only_lesson_defers_to_reply_language() -> None:
    french = "Explique 2+3 avec des objets"
    assert not allows_english_lesson(french, [], None, "en")
    assert not allows_english_lesson("ok", [("user", french)], None, "en")
    assert not allows_english_lesson("Show 2+3 in Spanish", [], None, "en")
    assert not allows_english_lesson("animate 2+3", [], None, "fr")
    assert allows_english_lesson("animate 2+3", [], None, "en")
