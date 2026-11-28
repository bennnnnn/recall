"""A to-do change asked in chat, in any language, gets the To-do button from the server.

Chat only reads to-dos (owner, 2026-11-27): it never asks when, never saves, never claims.
"""

from __future__ import annotations

import pytest

from app.modules.todos.chat_language import todo_screen_answer
from app.modules.todos.write_asks import asks_to_change_todos, todo_screen_reply

_BUTTON = "Puedes añadirlo o cambiarlo en **Tareas**.\n\n```todo_link\n```"
_EN_BUTTON = "You can add or change it in **To-do**.\n\n```todo_link\n```"


@pytest.mark.parametrize(
    "text",
    [
        "remind me to call mom",
        "Remind me tomorrow at 6pm to call mom",
        "ok can you remind me to water the plants",
        "please remind me in 20 minutes to check the oven",
        "can you set a reminder for my dentist on Friday",
        "set a reminder to pay rent",
        "add a reminder for the gym at 7am",
        "create a to-do: renew my passport",
        "set an alarm for 7",
        "Set alarm 6:30am",
        "add milk to my list",
        "put eggs on the shopping list",
        "add call the plumber to my to-do list",
        "remimd me to call mom",
        # An English verb in an English sentence, whatever script its object is in.
        "remind me to buy молоко хлеб сыр",
    ],
)
def test_an_english_ask_for_a_reminder_is_read_as_one(text: str) -> None:
    assert asks_to_change_todos(text) is True
    assert todo_screen_reply(text) == _EN_BUTTON


@pytest.mark.parametrize(
    "text",
    [
        # Reading the list, and memory.
        "what's on my list today?",
        "when is my dentist appointment?",
        "can you remember my dentist is Friday",
        "remember that I like tea",
        # Asked to be told or taught again, and talk about reminders.
        "remind me how to convert Celsius to Fahrenheit",
        "remind me what the yellow fever thing was",
        "you forgot to remind me yesterday",
        "how do I set a reminder on my iPhone?",
        "what's the best to-do list app?",
        # Edits to what the assistant wrote, and code.
        "add a line saying the rent is paid",
        "add two more examples",
        "add error handling to the reminder service",
        "how do I remove a to-do item in React",
        "Can you add 3 + 4 using the same method?",
        "my list of reasons to move is long",
        # Review of #2619: told something, or code.
        "remind me the steps to solve a quadratic",
        "remind me the rules to chess",
        "remind me the answer to question 2",
        "create a task queue with celery",
        "make a task scheduler in python",
        "add dark mode to my todo list app",
        "Reminder: I'm allergic to peanuts. What snacks can I bring?",
        "make a to-do list for my move",
        "remind me about the dentist tomorrow",
    ],
)
def test_an_english_lookalike_is_not_a_to_do_change(text: str) -> None:
    assert asks_to_change_todos(text) is False
    assert todo_screen_reply(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "recuérdame mañana a las 9 llamar a mamá",
        "añade comprar leche a mis tareas",
        "agrega pan a mi lista",
        "¿puedes añadir leche a mi lista?",
        "pon un recordatorio para el lunes",
        "rappelle-moi demain d'appeler ma mère",
        "ajoute du lait à ma liste",
        "erinnere mich morgen um 9 Uhr an den Zahnarzt",
        "füge Milch zu meiner Liste hinzu",
        "lösche den Zahnarzt aus meinen Aufgaben",
        "ricordami domani alle 9 di chiamare la mamma",
        "aggiungi il latte alla mia lista",
        "lembra-me amanhã às 9 de ligar para a minha mãe",
        "adiciona leite à minha lista",
        "yarın saat 9'da annemi aramayı hatırlat",
        "süt almayı listeme ekle",
        "напомни завтра в 9 позвонить маме",
        "добавь молоко в список",
        "ነገ 9 ሰዓት እናቴን እንድደውል አስታውሰኝ",
        "ወተት ወደ ዝርዝሬ ጨምር",
        "मुझे कल सुबह 9 बजे दवाई लेने की याद दिलाना",
        "कल माँ को फ़ोन करने की याद दिलाओ",
        "दूध मेरी सूची में जोड़ो",
        "मेरे टू-डू से डेंटिस्ट हटा दो",
        "शुक्रवार के लिए रिमाइंडर लगा दो",
        "कल सुबह 9 बजे remind करना",
        "कल 5 बजे याद दिलाइएगा",
        "शुक्रवार के लिए रिमाइंडर लगा देना",
        "मुझे कल याद दिला देना।",
        # Dotted letters typed as one sign (ड़ U+095C): the same request.
        "दूध मेरी सूची में जो\u095cो",
    ],
)
def test_a_to_do_change_in_another_language_is_read_as_one(text: str) -> None:
    assert asks_to_change_todos(text) is True


@pytest.mark.parametrize(
    "text",
    [
        # Reading the list.
        "¿qué tengo hoy?",
        "qu'est-ce que j'ai aujourd'hui ?",
        "was habe ich heute?",
        "cosa ho oggi?",
        "o que tenho hoje?",
        "bugün neler var?",
        "что у меня сегодня?",
        "ዛሬ ምን አለኝ?",
        # Everyday words the to-do ones share: homework, a recipe, a maths problem,
        # "I remember", a playlist, a brand, "details".
        "ayúdame con mi tarea de matemáticas",
        "añade un ejemplo a mi tarea",
        "añade sal a la receta",
        "añade todo a la mezcla",
        "pon música de mi lista",
        "¿qué marca de leche está en mi lista?",
        "elimina los errores de este texto",
        "recuerdo cuando era niño",
        "je me rappelle de mon enfance",
        "ajoute du sel à la sauce",
        "ich erinnere mich an meine Kindheit",
        "füge einen Absatz hinzu",
        "mi ricordo di te",
        "aggiungi sale alla pasta",
        "você lembra de mim?",
        "adiciona sal à receita",
        "çaya biraz şeker ekle",
        "добавь условие в задачу",
        "реши задачу про поезд",
        "ዝርዝር መረጃ ጨምር",
        # Hindi: reading the list, "it reminds me of", work, any list, a word inside another.
        "आज मेरे पास क्या है?",
        "यह गाना मुझे बचपन की याद दिलाता है",
        "इस कोड में एक फ़ंक्शन जोड़ो जो काम करे",
        "इस सूची में दूध जोड़ो",
        "कला के बारे में बताओ",
        # An infinitive inside a statement, a question, a word that only starts like one.
        "माँ को दवा याद दिलाना मेरी ज़िम्मेदारी है",
        "मैं उसे remind करना भूल गया",
        "मुझे हर बार उसे याद दिलाना पड़ता है",
        "आईफ़ोन पर रिमाइंडर कैसे हटाएं?",
        "क्या मेरी सूची में दूध जोड़ें",
        "मेरी लिस्टिंग का टाइटल बदलो",
        "",
        None,
    ],
)
def test_reading_or_an_everyday_ask_is_not_a_to_do_change(text: str | None) -> None:
    assert asks_to_change_todos(text) is False


@pytest.mark.parametrize(
    ("text", "after_button", "asks"),
    [
        # After the button, a time or a yes is the same request again.
        ("a las 5", True, True),
        ("17:00", True, True),
        ("sí, mañana", True, True),
        # A question is a new one; without the button, a time is just a time.
        ("¿cuánto es 2+2?", True, False),
        ("¿a qué hora es mi cita?", True, False),
        ("a las 5", False, False),
        ("gracias", True, False),
        ("हाँ, कल", True, True),
        ("ठीक है", True, True),
        ("शुक्रवार", True, True),
        ("कला", True, False),
        ("धन्यवाद", True, False),
    ],
)
def test_a_time_after_the_button_asks_again(text: str, after_button: bool, asks: bool) -> None:
    prior = _BUTTON if after_button else "Hola."
    assert asks_to_change_todos(text, prior_assistant=prior) is asks


def test_the_server_answers_a_spanish_ask_with_the_button() -> None:
    assert todo_screen_reply("añade comprar leche a mis tareas") == _BUTTON
    assert todo_screen_reply("напомни позвонить маме") == todo_screen_answer("ru")


def test_the_server_answers_a_hindi_ask_with_the_button() -> None:
    reply = todo_screen_reply("मुझे कल सुबह 9 बजे दवाई लेने की याद दिलाना", locale="hi")
    assert reply == todo_screen_answer("hi")


@pytest.mark.parametrize(
    ("text", "prior_user", "locale", "line"),
    [
        # An English message is answered in English, whatever the app language.
        ("remind me to call mom at 9", None, "es", "en"),
        # A message with no language of its own follows the chat, then the app language.
        ("17:00", "añade leche a mis tareas", "en", "es"),
        ("ነገ 9 ሰዓት እናቴን እንድደውል አስታውሰኝ", None, "en", "am"),
    ],
)
def test_the_line_is_in_the_users_language(
    text: str, prior_user: str | None, locale: str, line: str
) -> None:
    reply = todo_screen_reply(text, prior_user=prior_user, prior_assistant=_BUTTON, locale=locale)
    assert reply == todo_screen_answer(line)


@pytest.mark.parametrize(
    ("text", "asks"),
    [
        # After the button, an English reply that only says when asks again.
        ("6pm", True),
        ("tomorrow at 6", True),
        ("in 20 minutes", True),
        # Anything else is a new message.
        ("what is 17 * 3", False),
        ("thanks", False),
        ("ok", False),
    ],
)
def test_a_time_after_the_button_in_english_asks_again(text: str, asks: bool) -> None:
    assert asks_to_change_todos(text, prior_assistant=_EN_BUTTON) is asks


def test_a_time_after_the_button_in_a_spanish_chat_gets_it_again() -> None:
    reply = todo_screen_reply(
        "a las 5", prior_user="añade leche a mis tareas", prior_assistant=_BUTTON, locale="en"
    )
    assert reply == _BUTTON


@pytest.mark.parametrize(
    ("text", "prior", "asks"),
    [
        # A yes to an old reply's offer of a reminder is that reminder: the To-do button.
        ("yes", "Pack layers.\n\nWant me to set a reminder to check in online?", True),
        ("sure", "Sure. When should I remind you?", True),
        ("tomorrow at 6", "Sure. When should I remind you?", True),
        # A yes to anything else is the model's.
        ("yes", "Want a practice problem?", False),
        ("ok", _EN_BUTTON, False),
    ],
)
def test_a_yes_to_an_offered_reminder_asks_for_it(text: str, prior: str, asks: bool) -> None:
    assert asks_to_change_todos(text, prior_assistant=prior) is asks


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2619: text to work on, quoted, or a message with more than the request.
        'Fix the grammar: "I\'m late. Remind me to call you tomorrow."',
        "translate to Spanish: remind me to call mom",
        "rewrite this: remind me to water the plants at 6",
        "proofread: set a reminder to pay rent",
        "I'm busy today. Remind me to call mom at 6",
        "corrige esto: «recuérdame llamar a mamá»",
    ],
)
def test_only_a_whole_message_request_gets_the_instant_reply(text: str) -> None:
    assert todo_screen_reply(text) is None


def test_an_alarm_asked_in_english_is_answered_in_english() -> None:
    assert todo_screen_reply("set an alarm for 7", locale="es") == _EN_BUTTON
