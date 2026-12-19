"""What an engagement push says, in every app language, and never a sensitive detail."""

from __future__ import annotations

from string import Formatter

import pytest

from app.modules.notifications.engagement_copy import (
    _COPY,
    DETAIL_MAX_CHARS,
    engagement_text,
    shows_on_lock_screen,
)
from app.services.text.locale import LOCALE_NAMES

KINDS = ("answer_ready", "pick_up", "follow_up", "lesson")


@pytest.mark.parametrize(
    "kind, detail, lesson, title, body",
    [
        ("answer_ready", "Trip to Lisbon", None, "Your answer is ready", "Trip to Lisbon"),
        ("pick_up", "Trip to Lisbon", None, "Pick up where you left off", "Trip to Lisbon"),
        ("follow_up", "What about trains?", None, "Want to know more?", "What about trains?"),
        ("lesson", "Python", 4, "Keep learning", "Ready for lesson 4 of Python?"),
        ("answer_ready", None, None, "Your answer is ready", "Open Raylem to read it."),
        ("pick_up", "  ", None, "Pick up where you left off", "Your last chat is waiting."),
        ("lesson", "Python", None, "Keep learning", "Ready for your next lesson?"),
    ],
)
def test_english_copy(kind, detail, lesson, title, body):
    assert engagement_text(kind, "en", detail=detail, lesson=lesson) == (title, body)


@pytest.mark.parametrize(
    "detail",
    [
        "Managing my diabetes diet",
        "Divorce lawyer questions",
        "My credit card debt plan",
        "Depression and therapy options",
        "STD test results",
    ],
)
@pytest.mark.parametrize("kind", KINDS)
def test_a_sensitive_detail_never_reaches_the_lock_screen(kind, detail):
    assert not shows_on_lock_screen(detail)
    _title, body = engagement_text(kind, "en", detail=detail, lesson=2)
    assert detail not in body
    assert body == _COPY["en"][kind].plain


@pytest.mark.parametrize(
    "reply, body",
    [
        ("Answer: $\\alpha = 30^\\circ$ is the angle at the base.", "α = 30° is the angle"),
        ("The speed is $v = 12 - 3t$, so it stops at $t = 4$ s.", "v = 12 - 3t"),
        ("Water is H₂O: two hydrogen atoms and one oxygen atom.", "H₂O"),
        ("The ticket costs £45 and the pass €30 for the week.", "£45"),
        ("The change is $\\Delta x = -2$ m.", "Δx"),
    ],
)
def test_a_stem_or_money_opening_reaches_the_lock_screen(reply, body):
    """Review of #3145: an opening with a Greek letter, a subscript or a pound sign was
    refused, so physics, chemistry and money answers all read "Open Raylem to read it." """
    from app.modules.notifications.reply_opening import reply_opening

    opening = reply_opening(reply, min_chars=DETAIL_MAX_CHARS)
    _title, shown = engagement_text("answer_ready", "en", detail=opening)
    assert body in shown


@pytest.mark.parametrize("detail", ["Καλημέρα, τι κάνεις;", "αβγ is a word"])
def test_a_word_of_greek_stays_off_the_lock_screen(detail):
    assert not shows_on_lock_screen(detail)


@pytest.mark.parametrize("locale", sorted(LOCALE_NAMES))
@pytest.mark.parametrize("kind", KINDS)
def test_every_app_language_has_its_own_copy(locale, kind):
    copy, english = _COPY[locale][kind], _COPY["en"][kind]
    fields = {name for _, name, _, _ in Formatter().parse(copy.named) if name}
    assert fields == {name for _, name, _, _ in Formatter().parse(english.named) if name}
    if locale != "en":
        assert copy.title != english.title and copy.plain != english.plain


@pytest.mark.parametrize(
    "locale, title",
    [("es", "Tu respuesta está lista"), ("fr", "Votre réponse est prête"), ("am", "መልስዎ ዝግጁ ነው")],
)
def test_the_users_language_is_used_and_an_unknown_one_reads_english(locale, title):
    assert engagement_text("answer_ready", locale, detail=None)[0] == title
    assert engagement_text("answer_ready", "xx", detail=None)[0] == "Your answer is ready"


def test_a_long_detail_is_cut_on_a_word():
    question = "How " + "much further could the train go " * 10
    _title, body = engagement_text("follow_up", "en", detail=question)
    assert len(body) <= DETAIL_MAX_CHARS + 1
    assert body.endswith("…") and not body[:-1].endswith(" ")


@pytest.mark.parametrize(
    "locale, detail",
    [
        # The sensitivity check reads English words only: another language's title, or a
        # title in a script it cannot read, is never put on the lock screen.
        ("es", "Mi depresión"),
        ("es", "Viaje a Lisboa"),
        ("ru", "Терапия и тревога"),
        ("am", "የጉዞ እቅድ"),
        ("en", "Терапия и тревога"),
        ("en", "Mi depresión"),
    ],
)
@pytest.mark.parametrize("kind", KINDS)
def test_a_detail_the_check_cannot_read_gets_the_plain_line(kind, locale, detail):
    assert not shows_on_lock_screen(detail, locale)
    _title, body = engagement_text(kind, locale, detail=detail, lesson=2)
    assert detail not in body


@pytest.mark.parametrize(
    "detail, shown",
    [
        ("Trip — Lisbon to Porto", True),  # a dash is no letter
        ("It’s 20°C", True),  # nor a curly apostrophe or a degree sign
        ("x² + 1 = 5", True),
        ("Mi depresión", False),  # a letter the English check cannot read
        ("¿Tienes depresion? Es normal sentirse asi", False),  # a sign no English writes
        ("Tienes depresion? Es normal sentirse asi a veces, y hablar ayuda", False),  # Spanish
        ("Plan de estudio para el examen", False),
        ("Yes, the night train to Porto runs daily from Lisbon", True),
    ],
)
def test_only_letters_the_check_cannot_read_keep_a_detail_off_the_lock_screen(detail, shown):
    assert shows_on_lock_screen(detail, "en") is shown
