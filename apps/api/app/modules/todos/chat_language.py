# ruff: noqa: RUF001 - the Turkish dotless i and the typographic apostrophe are matched words
"""Which language a chat message is in, and the line that sends a to-do change to To-do.

Chat only reads to-dos, in every language: adding or changing one happens in the To-do
screen, which the reply offers as a button (a ```todo_link fence) under one line in the
user's language (``todo_screen_answer``).

A message counts as another language on positive evidence: letters of another
script (Cyrillic, Ethiopic, Devanagari, …), or at least two words that only the app's
other Latin-script languages use. An English to-do word keeps it English, so "remind me
to call Getachew ነገ at 10am" and "remind me to buy молоко хлеб сыр яйца" are answered in
English. Only an English verb with no English grammar around it, in a message mostly of
another script, is that language: "कल सुबह 9 बजे remind करना" is Hindi. A message with no
language of its own ("a las 5", "17:00", "sí") follows the chat: the user's previous
message, then their app language.
"""

from __future__ import annotations

import re
import unicodedata

from app.core.validation import normalize_locale_code

TODO_LINK_FENCE = "todo_link"

_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
# Words that put a to-do request in English, whatever else the message holds.
_ENGLISH_TODO = frozenset(
    {
        "remind",
        "reminder",
        "reminders",
        "alarm",
        "alarms",
        "todo",
        "todos",
        "to-do",
        "to-dos",
        "task",
        "tasks",
        "tomorrow",
        "today",
        "tonight",
        "add",
        "delete",
        "remove",
        "mark",
        "done",
        "schedule",
        "reschedule",
        "cancel",
        "uncheck",
        "complete",
        "move",
        "list",
        "every",
    }
)
# Words of Spanish, French, Portuguese and Turkish, and of German and Italian (no app
# language, but still written to it), that English does not use: articles, pronouns,
# days, and the to-do and time words.
_OTHER_LATIN_BY_LANGUAGE: dict[str, frozenset[str]] = {
    "es": frozenset({
        "el", "los", "las", "del", "que", "qué", "mañana", "manana", "hoy", "recuérdame",
        "recuerdame", "recordatorio", "recordatorios", "añade", "anade", "agrega", "agregar",
        "borra", "borrar", "elimina", "eliminar", "quita", "mis", "lista", "tarea", "tareas",
        "llamar", "tengo", "pendientes", "lunes", "martes", "miércoles", "jueves", "viernes",
        "sábado",
    }),
    "fr": frozenset({
        "les", "des", "une", "demain", "aujourd'hui", "rappelle-moi", "rappelle", "rappel",
        "rappels", "ajoute", "ajouter", "supprime", "supprimer", "mes", "pour", "avec",
        "tâche", "tâches", "liste", "appeler", "lundi", "mardi", "mercredi", "jeudi",
        "vendredi", "samedi", "dimanche",
    }),
    "de": frozenset({
        "der", "das", "und", "eine", "morgen", "heute", "erinnere", "erinnerung",
        "erinnerungen", "füge", "hinzu", "lösche", "entferne", "mich", "meine", "für", "mit",
        "uhr", "aufgabe", "aufgaben", "anrufen", "montag", "dienstag", "mittwoch",
        "donnerstag", "freitag", "samstag", "sonntag",
    }),
    "it": frozenset({
        "il", "gli", "della", "che", "domani", "oggi", "ricordami", "promemoria", "aggiungi",
        "cancella", "mia", "mie", "mio", "miei", "alle", "attività", "chiamare", "lunedì",
        "martedì", "mercoledì", "giovedì", "venerdì", "domenica",
    }),
    "pt": frozenset({
        "uma", "amanhã", "amanha", "hoje", "lembra-me", "lembre-me", "lembrete", "lembretes",
        "adiciona", "adicione", "apaga", "apague", "minha", "minhas", "meu", "meus", "às",
        "tarefa", "tarefas", "ligar", "terça", "quarta", "quinta", "sexta",
    }),
    "tr": frozenset({
        "yarın", "bugün", "hatırlat", "hatirlat", "hatırlatıcı", "hatırlatma", "ekle", "sil",
        "benim", "için", "saat", "görev", "görevler", "görevlerim", "listeme", "listeye",
        "beni", "bana", "pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi",
    }),
}  # fmt: skip
_OTHER_LATIN: frozenset[str] = frozenset().union(*_OTHER_LATIN_BY_LANGUAGE.values())
_OTHER_LATIN_WORDS = 2


def _other_script(text: str) -> bool:
    return any(char.isalpha() and not _is_latin(char) for char in text)


# English words that build a request around its object: "remind me to …", "add … to my list".
_ENGLISH_GRAMMAR = frozenset(
    "to my me the at on for a an in and from with of it this that please i".split()
)


def _mostly_other_script(text: str) -> bool:
    """More letters of another script than Latin ones: with no English grammar around its
    English to-do word, the message is in that language. A script's vowel signs count as
    its letters: "मुझे remind करना" is 8 Devanagari letters and signs to 6 Latin letters
    (a review, 2026-11-21: counting letters alone made it 5 to 6, and English)."""
    other = latin = 0
    for char in text:
        if char.isalpha():
            if _is_latin(char):
                latin += 1
            else:
                other += 1
        elif _script_sign(char):
            other += 1
    return other > latin


def _script_sign(char: str) -> bool:
    """A vowel sign or mark of a script's own (Devanagari, Ethiopic …): never an accent
    over a Latin letter or an emoji's variation selector."""
    if not unicodedata.category(char).startswith("M"):
        return False
    name = unicodedata.name(char, "")
    return not name.startswith(("COMBINING", "VARIATION SELECTOR"))


def _is_latin(char: str) -> bool:
    try:
        return unicodedata.name(char).startswith("LATIN")
    except ValueError:
        return False


def answer_language(
    text: str | None, *, prior_user: str | None = None, locale: str | None = None
) -> str | None:
    """The language the To-do line answers ``text`` in.

    ``prior_user`` is the user's previous message and ``locale`` their app language:
    a message with no language of its own takes the first of them that has one.
    """
    for said in (text, prior_user):
        other = _is_other_language(said)
        if other is False:
            return "en"
        if other:
            return message_language(said) or locale
    return locale


def reads_as_english(text: str | None) -> bool:
    """True when an English to-do word puts ``text`` in English (see the module doc)."""
    return _is_other_language(text) is False


def _is_other_language(text: str | None) -> bool | None:
    """True for another language, False for English, None when ``text`` can't tell."""
    if not text or not text.strip():
        return None
    words = [word.casefold() for word in _WORD.findall(text)]
    if any(word in _ENGLISH_TODO for word in words):
        # English grammar around the request keeps it English whatever script its object
        # is in ("remind me to buy молоко хлеб сыр"); an English verb alone in another
        # script's sentence does not ("कल सुबह 9 बजे remind करना").
        if any(word in _ENGLISH_GRAMMAR for word in words) or not _mostly_other_script(text):
            return False
        return True
    if _other_script(text):
        return True
    if len({word for word in words if word in _OTHER_LATIN}) >= _OTHER_LATIN_WORDS:
        return True
    return None


# The app's languages written in another script, by the Unicode name of their letters.
_SCRIPT_LANGUAGE = (("CYRILLIC", "ru"), ("ETHIOPIC", "am"), ("DEVANAGARI", "hi"))
# The line above the To-do button when a reply wrote none of its own. The screen is
# named as the app names it in that language (mobile i18n ``todos.open_from_chat``).
_TODO_SCREEN_LINE = {
    "en": "You can add or change it in **To-do**.",
    "es": "Puedes añadirlo o cambiarlo en **Tareas**.",
    "fr": "Vous pouvez l'ajouter ou le modifier dans **Tâches**.",
    "pt": "Você pode adicionar ou alterar isso em **Tarefas**.",
    "tr": "**Yapılacaklar** bölümünden ekleyebilir veya değiştirebilirsiniz.",
    "ru": "Добавить или изменить это можно в разделе **Задачи**.",
    "am": "በ**የሚደረጉ** ውስጥ ማከል ወይም መቀየር ይችላሉ።",
    "hi": "आप इसे **टू-डू** में जोड़ या बदल सकते हैं।",
}


def message_language(text: str | None) -> str | None:
    """Which of the app's other languages ``text`` is written in; None when it can't tell."""
    if not text:
        return None
    for char in text:
        if char.isalpha() and not _is_latin(char):
            name = unicodedata.name(char, "")
            return next((code for script, code in _SCRIPT_LANGUAGE if script in name), None)
    words = {word.casefold() for word in _WORD.findall(text)}
    counts = {code: len(words & vocab) for code, vocab in _OTHER_LATIN_BY_LANGUAGE.items()}
    code, count = max(counts.items(), key=lambda item: item[1])
    return code if count else None


def language_evidence(text: str | None) -> dict[str, int]:
    """How much of each app language ``text`` holds: letters of its script (Cyrillic,
    Ethiopic), or words only it uses. English is the reader's default, not counted here;
    the chat's reply language weighs these against English words."""
    counts: dict[str, int] = {}
    if not text:
        return counts
    for char in text:
        if char.isalpha() and not _is_latin(char):
            name = unicodedata.name(char, "")
            code = next((code for script, code in _SCRIPT_LANGUAGE if script in name), None)
            if code:
                counts[code] = counts.get(code, 0) + 1
    words = {word.casefold() for word in _WORD.findall(text)}
    for code, vocab in _OTHER_LATIN_BY_LANGUAGE.items():
        if found := len(words & vocab):
            counts[code] = found
    return counts


def todo_screen_line(language: str | None) -> str:
    """One line saying the change is made in To-do, in ``language`` (English otherwise)."""
    return _TODO_SCREEN_LINE.get(normalize_locale_code(language), _TODO_SCREEN_LINE["en"])


def todo_screen_answer(language: str | None) -> str:
    """The whole reply to a to-do change chat can't make: the line, then the button."""
    return f"{todo_screen_line(language)}\n\n```{TODO_LINK_FENCE}\n```"
