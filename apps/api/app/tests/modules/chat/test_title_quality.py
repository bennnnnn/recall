"""Subject selection, automatic title rejection and recovery on later turns."""

import json
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from app.core import validation
from app.core.config import Settings
from app.core.validation import normalize_chat_title, normalize_stored_chat_title
from app.gateways import litellm_gateway
from app.models.orm import Message
from app.modules.attachments.markers import image_marker
from app.modules.chat import title_quality, title_turns, titles

_FACTORIALS = (
    Path(__file__).resolve().parents[6] / "docs" / "fixtures" / "title_factorial_cases.json"
)
# Fixed ids: a test id built from a random one differs between pytest-xdist workers.
_PHOTO = image_marker(UUID(int=1))
_PDF = f"[File: /attachments/{UUID(int=2)}/file]\n[File (application/pdf)]\nChemistry Unit 4"


@pytest.mark.parametrize("opener", ["Hi!", "Thanks!", "How are you?", "ok"])
def test_only_a_topic_starts_title_generation(opener: str) -> None:
    assert titles.names_nothing(opener)
    assert not titles.names_nothing(f"{opener}\nExplain photosynthesis")
    assert not titles.names_nothing(f"{opener}\n{_PHOTO}")


# "Help me with my homework" in the app's languages: no word list of the server's reads them.
_SUBJECTLESS_ASKS = [
    "Help me with my homework",
    "Ayúdame con mi tarea",
    "Aide-moi avec mes devoirs",
    "Ajuda-me com o trabalho de casa",
    "Помоги с домашкой",
    "Ödevime yardım et",
    "मेरे होमवर्क में मदद करो",
    "የቤት ስራዬን እርዳኝ",
]


@pytest.mark.parametrize("ask", _SUBJECTLESS_ASKS)
def test_a_request_without_its_subject_is_the_title_models_call(ask: str) -> None:
    """The model names it Greeting, a placeholder the first turn with a subject replaces, in
    every language alike (review of #3201: only English ones were held for a topic)."""
    assert not titles.names_nothing(ask)
    named = titles.finalize_generated_title("Greeting", ask)
    assert named is not None and named.nothing_to_name


@pytest.mark.parametrize(
    "greeting", ["Hola\n¿cómo estás?", "Hello!\nGood morning", "Hi\n\nhow r u"]
)
def test_a_greeting_on_two_lines_is_still_the_models_greeting(greeting: str) -> None:
    """A newline once refused the model's Greeting, and the chat kept the user's words for
    good ("Hola ¿cómo estás"), with no placeholder note for a later turn to replace."""
    named = titles.finalize_generated_title("Greeting", greeting)
    assert named is not None and named.text == "Greeting" and named.nothing_to_name


@pytest.mark.parametrize(
    ("message", "label"),
    [
        (f"Can you help me with this?\n{_PHOTO}", "Photo"),
        (f"What is this\n{_PHOTO}", "Photo"),
        (f"Can you help me with this?\n{_PDF}", "File"),
    ],
)
def test_a_vague_caption_with_an_attachment_is_its_placeholder(message: str, label: str) -> None:
    """Titled "this" or "this? [File (application/pdf)] Chemistry Unit 4" before, a name no
    later turn could replace. The model's Greeting for it is the attachment's placeholder
    (``may_be_placeholder``), as a photo or file sent with no words falls back to."""
    named = titles.finalize_generated_title("Greeting", message)
    assert named is not None and named.text == label
    assert titles.may_be_placeholder(named.text)
    bare = _PHOTO if label == "Photo" else _PDF.split("\n", 1)[0]
    assert titles.fallback_title(bare).text == label


@pytest.mark.parametrize("message", [f"Solve 2x + 3 = 7\n{_PHOTO}", f"Solve 2x + 3 = 7\n{_PDF}"])
def test_a_caption_names_its_attachment_when_the_models_name_is_refused(message: str) -> None:
    """Refused ("x = 2", the reply's verdict), the model's name fell back to "Photo" or
    "File" whatever the caption said, and a one-turn chat kept it for good."""
    assert titles.finalize_generated_title("x = 2", message) is None
    assert titles.fallback_title(message).text.startswith("Solve 2x + 3 = 7")


@pytest.mark.parametrize(
    ("message", "title"), [(f"Thanks!\n{_PHOTO}", "Photo"), (f"ok\n{_PDF}", "File")]
)
def test_a_small_talk_caption_leaves_its_attachments_placeholder(message: str, title: str) -> None:
    """The caption, not the file's text, says whether the turn names anything: "Thanks!" with
    a photo names nothing yet, and the next turn with a subject renames the placeholder."""
    fallback = titles.fallback_title(message)
    assert fallback.text == title and titles.may_be_placeholder(fallback.text)


@pytest.mark.parametrize(
    "message",
    [
        "In my log it says [File: config.yaml] not found, what does that mean?",
        "How do I parse [Image: /attachments/x/file] markers in Python?",
    ],
)
def test_marker_words_in_a_sentence_are_no_attachment(message: str) -> None:
    """Only a whole marker line is an attachment (``markers.has_attachment_refs``)."""
    assert titles.fallback_title(message).text not in {"Photo", "File"}
    named = titles.finalize_generated_title("Greeting", message)
    assert named is not None and named.text == "Greeting"


def test_a_files_header_is_no_word_of_the_title() -> None:
    prompt = titles.title_messages(_PDF, "A study guide.")[-1]["content"]
    assert "[File (" not in prompt and "Chemistry Unit 4" in prompt


def test_hindi_has_language_though_its_vowel_signs_part_its_letters() -> None:
    """Read as no language, "हिंदी सीखें" let an English title through in an English app."""
    assert title_quality.has_language("हिंदी सीखें")
    assert not title_quality.has_language("2x + 3 = 7")
    assert titles.finalize_generated_title("Learning Hindi", "हिंदी सीखें") is None
    assert titles.finalize_generated_title("हिंदी सीखना", "हिंदी सीखें") is not None
    prompt = titles.title_messages("हिंदी सीखें", "ठीक है", locale="en")[-1]["content"]
    assert "in English." not in prompt


def test_backfill_skips_social_turns_and_unanswered_questions() -> None:
    history = [
        Message(role="user", content="Hi!"),
        Message(role="assistant", content="Hello!"),
        Message(role="user", content="Cancelled"),
    ]
    assert title_turns.first_title_exchange(history) is None
    question = Message(role="user", content="Explain photosynthesis")
    reply = Message(role="assistant", content="Plants use sunlight.")
    assert title_turns.first_title_exchange([*history, question, reply]) == (question, reply)


@pytest.mark.parametrize(
    ("raw", "question"),
    [
        ("Photosynthesis\nHere's why", "Explain photosynthesis"),
        ("La fotosíntesis", "Explain photosynthesis"),
        ("x = 2", "Solve 2x=22"),
        ("التمثيل الضوئي", "ስለ ፎቶሲንተሲስ አስተምረኝ"),
        ("x = 2", "Solve 2x + 3 = 7"),
        ("A title that runs on for many more words than any history row needs", "Plan a trip"),
    ],
)
def test_rejects_automatic_labels_answers_and_wrong_languages(raw: str, question: str) -> None:
    assert titles.finalize_generated_title(raw, question) is None


@pytest.mark.parametrize(
    "topic",
    [
        "AI",
        "10!",
        "n!",
        "7!!",
        "Calculate (n + 1)!",
        "Python x**2 + y**3",
        "Python x ** 2",
        "x**-2",
        "(x+1)**2",
        "x**(n+1)",
        "__init__",
        "my__var",
    ],
)
def test_topic_survives_generation_and_storage(topic: str) -> None:
    assert normalize_chat_title(topic) == topic
    assert normalize_stored_chat_title(topic) == topic


@pytest.mark.parametrize(
    ("raw", "title"),
    [
        ("**Simplify x**-2**", "Simplify x**-2"),
        ("**Simplify x**n**", "Simplify x**n"),
        ("**Simplify x**−n**", "Simplify x**−n"),
        ("**Document Summaries**", "Document Summaries"),
        ("**D**ocument** Summaries", "Document Summaries"),
        ("**f**(x) = x**2", "f(x) = x**2"),
        ("**H**2O vs x**2", "H2O vs x**2"),
        ("**COVID**-19/**Flu**", "COVID-19/Flu"),
        ("**AC**-**DC** differences", "AC-DC differences"),
        ("**Sodium**+**chloride**", "Sodium+chloride"),
        ("**COVID**-19 and **Flu**", "COVID-19 and Flu"),
        ("**COVID**-19 Vaccine", "COVID-19 Vaccine"),
        ("**Python**-based scraper", "Python-based scraper"),
        ("Re:**Budget**", "Re:Budget"),
        ("__Bold__ title", "Bold title"),
        ("**H**2O", "H2O"),
        ("**f**(x) = 2x", "f(x) = 2x"),
        ("__init__()", "__init__()"),
        ("** Document Summaries **", "Document Summaries"),
        ("**Budget **", "Budget"),
        ("** **", None),
        ("?!", None),
        ("- - -", None),
    ],
)
def test_bold_goes_both_markers_at_once(raw: str, title: str | None) -> None:
    """Bold beside punctuation kept one marker ("COVID**-19 Vaccine")."""
    assert normalize_chat_title(raw) == title
    if title and title.startswith("Simplify"):
        named = titles.finalize_generated_title(raw, title)
        assert named is not None and normalize_stored_chat_title(named.text) == title


def test_a_factorial_keeps_its_bang_and_a_sentence_loses_it_as_on_the_phone() -> None:
    """One rule with ``title.ts``: the phone's test reads the same fixture. A title the user
    wrote (a rename) keeps its "!" ("Evaluate 6/3!" is theirs to mean)."""
    for case in json.loads(_FACTORIALS.read_text())["cases"]:
        assert validation.unwrap_chat_title(case["title"]) == case["kept"], case
        assert normalize_stored_chat_title(case["title"]) == case.get("stored", case["kept"]), case


# Asserts on the wall clock: CI runs it alone (``test_wall_clock_marks``).
@pytest.mark.wall_clock
def test_a_long_text_is_never_unwrapped_or_read_for_small_talk() -> None:
    """CodeQL py/polynomial-redos: the bold pattern grew with the square of a message
    ("__!" + "**!" * 1400 took 0.4 s on the loop, once per history row). Small talk and a
    title are short: past their length a text is read by neither (the padding after "hi"
    is never collapsed, and the bold around the long title never stripped)."""
    long_title = "**" + "word " * 60 + "**"
    assert validation.unwrap_chat_title(long_title) == long_title.strip()
    padded = "hi" + " " * 250
    assert not titles.is_casual_opener(padded)
    assert not titles.names_nothing(padded)
    started = time.perf_counter()
    assert not titles.names_nothing("__!" + "**!" * 1400)
    assert time.perf_counter() - started < 0.05


# Asserts on the wall clock: CI runs it alone (``test_wall_clock_marks``).
@pytest.mark.wall_clock
def test_bold_stripping_reads_its_text_once() -> None:
    """Linear: four times the text takes about four times as long, never sixteen."""

    def best(text: str) -> float:
        times = []
        for _ in range(3):
            start = time.perf_counter()
            validation._strip_bold(text)
            times.append(time.perf_counter() - start)
        return min(times)

    short, long = "__!" + "**!" * 5_000, "__!" + "**!" * 20_000
    assert best(long) < 8 * best(short) + 0.01


def test_fallback_preserves_a_spaced_equation() -> None:
    assert titles.fallback_title("Solve for x: 2x + 3 = 7").text == "Solve for x: 2x + 3 = 7"


def test_photo_or_math_can_be_named_in_the_app_script() -> None:
    assert titles.finalize_generated_title("የሂሳብ ቀመር", "2x + 3 = 7") is not None


@pytest.mark.parametrize(
    ("words", "locale", "title"),
    [
        ("sin x = 0.5", "ru", "Уравнение синуса"),
        ("sin(x) = 0", "am", "የሳይን እኩልታ"),
        ("xy = 12", "am", "የማባዛት እኩልታ"),
        ("Recommend me a laptop", "ru", "Выбор ноутбука"),
    ],
)
def test_a_title_in_the_apps_script_answers_what_the_prompt_asked(
    words: str, locale: str, title: str
) -> None:
    """The prompt asks for "the language the user wrote it in (their app is in Russian)" when
    the words hold letters ("sin"): the model's Russian name was refused for holding no
    Latin, a wasted call and the fallback "Sin x = 0.5"."""
    assert titles.finalize_generated_title(title, words, locale=locale) is not None
    if title_quality.has_language(words):
        # Prose: another script than the app's is still refused, and so is any in an
        # English app. Maths' own words ("sin", "xy") are no language, as "2x + 3 = 7" is.
        assert titles.finalize_generated_title("التمثيل الضوئي", words, locale=locale) is None
        assert titles.finalize_generated_title(title, words, locale="en") is None


def test_a_title_in_a_latin_apps_language_answers_what_the_prompt_asked() -> None:
    """A Spanish app's prompt asks for "the language the user wrote it in (their app is in
    Spanish)": its Spanish name was refused, and a Russian app's Russian one was not."""
    words = "Explain photosynthesis please"
    assert titles.finalize_generated_title("Explicación de la fotosíntesis", words, locale="es")
    assert titles.finalize_generated_title("La fotosíntesis", words, locale="en") is None


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("Crème brûlée recipe", "Explain how to make creme brulee"),
        ("Crème brûlée recipe", "How do I make crème brûlée?"),
    ],
)
def test_the_users_own_words_are_no_other_language(title: str, words: str) -> None:
    """Two accented words the user wrote read as French, and the name was refused."""
    assert titles.finalize_generated_title(title, words) is not None


@pytest.mark.parametrize(
    ("title", "words", "kept"),
    [
        ("Receta de crème brûlée", "Explain how to make creme brulee", False),
        ("Receta de tacos", "how do I make tacos", False),
        ("Wavelength of de Broglie", "what is a matter wavelength", True),
        ("Vincent de Paul", "tell me about saint vincent", True),
        # A particle before a capital is a name's, the user's word or not.
        ("Le Chatelier's Principle", "explain chatelier's principle", True),
        ("De Broglie wavelength", "how do I find the broglie wavelength", True),
        ("La Niña effects", "what are the effects of nina", True),
        ("Making crème de menthe", "how do I make creme de menthe", True),
        # A loan phrase of the title's own frames none of the user's words.
        ("De novo purine synthesis", "how does purine synthesis work from scratch in cells", True),
        ("Tour de force novels", "recommend some brilliant novels", True),
        ("Smith et al. paper summary", "summarize this paper by Smith and colleagues", True),
        ("Da capo in music", "what does the repeat sign mean in sheet music", True),
    ],
)
def test_the_rest_of_a_title_is_still_judged(title: str, words: str, kept: bool) -> None:
    """With the user's own words left out, "Receta de" was too little to call Spanish: a
    particle the user did not write before a word they did frames theirs in another
    language, and a loan phrase ("de novo") frames nothing of theirs."""
    assert (titles.finalize_generated_title(title, words) is not None) is kept


@pytest.mark.parametrize(
    ("title", "words", "kept"),
    [
        ("OK", "Explain photosynthesis", False),
        ("HI", "Solve 2x + 3 = 7", False),
        # Written, but small talk beside the question: still no subject.
        ("OK", "ok so explain photosynthesis", False),
        ("AI", "what is ai", True),
        ("AI", "what is A.I.?", True),
        ("AI", "how does genAI work", True),
        # Longer, the model's own call, whatever small-talk word it is ("Hello" in Spanish).
        ("Hello", "how do you say hello in spanish", True),
        ("Nice", "tell me about the city of nice", True),
    ],
)
def test_two_capitals_name_a_chat_only_as_the_users_own(title: str, words: str, kept: bool) -> None:
    assert (titles.finalize_generated_title(title, words) is not None) is kept


@pytest.mark.parametrize("words", ["OK", "NO", "HI"])
def test_small_talk_in_capitals_falls_back_to_a_placeholder(words: str) -> None:
    assert titles.fallback_title(words).nothing_to_name


@pytest.mark.parametrize(
    ("title", "kept"),
    [("IA", True), ("KI", True), ("ИИ", True), ("Ab", False), ("x²", True), ("²²", False)],
)
def test_two_capitals_name_a_chat_in_any_language(title: str, kept: bool) -> None:
    """Only English acronyms ("AI", "ML") were kept: "IA", "KI" and "ИИ" fell back."""
    assert (normalize_chat_title(title) == title) is kept


@pytest.mark.parametrize(
    ("question", "named"),
    [("x^2", "x²"), ("2^3", "2³"), ("x^{10}", "x¹⁰"), ("Simplify x^२ + 1", "Simplify x^२ + 1")],
)
def test_a_bare_power_falls_back_to_its_own_name(question: str, named: str) -> None:
    """Printed "x²" before it was checked, two characters read as too short: Greeting."""
    assert titles.fallback_title(question) == titles.ChatTitle(named, fallback=True)


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\u2028"])
def test_a_long_files_caption_is_named_as_a_short_ones(newline: str) -> None:
    """Bounded for the job, the file's text moved before its marker and read as the caption:
    "What is this? Chemistry unit four…" named the chat. Any line break splits them, and the
    file's text starts after its marker, never inside the caption."""
    short = f"Hi there{newline}What is this?{newline}[File: unit4.pdf]{newline}Chemistry unit four."
    long = short + " Atoms bond." * 1000
    queued = titles.title_job_payload(
        chat_id=uuid4(), user_id=uuid4(), user_message=long, assistant_message="It's…", locale=None
    )["user_message"]
    assert len(queued) <= titles.TITLE_SOURCE_CHARS
    assert titles.fallback_title(queued) == titles.fallback_title(short)
    assert queued.splitlines()[3].startswith("Chemistry unit four.")


def test_a_long_caption_beside_a_short_file_keeps_its_room() -> None:
    """The caption was cut to half the source whatever the file left it."""
    caption = "Q" * (titles.TITLE_SOURCE_CHARS - 100)
    queued = titles.title_job_payload(
        chat_id=uuid4(),
        user_id=uuid4(),
        user_message=f"{caption}\n[File: unit4.pdf]\n" + "Unit four. " * 50,
        assistant_message="It's…",
        locale=None,
    )["user_message"]
    assert len(queued) <= titles.TITLE_SOURCE_CHARS
    assert queued.count("Q") > titles.TITLE_SOURCE_CHARS * 3 // 4
    assert queued.rstrip().endswith("Unit four.")


@pytest.mark.parametrize("question", ["Simplify x^2^3", "Solve 2^3^2 = y"])
def test_a_chained_power_keeps_its_carets(question: str) -> None:
    """Raised digits side by side ("x²³") read as one power, x to the 23rd."""
    assert titles.fallback_title(question).text == question
    named = titles.finalize_generated_title(question, question)
    assert named is not None and named.text == question
    assert titles.fallback_title("Simplify x^2 + y^3").text == "Simplify x² + y³"


def test_long_attachment_never_exposes_path_to_model() -> None:
    marker = image_marker(uuid4())
    body = "a" * 1980 + "\n" + marker + "\n" + "b" * 3000 + "\nExplain entropy?"
    job = titles.title_job_payload(
        chat_id=uuid4(), user_id=uuid4(), user_message=body, assistant_message="Context"
    )
    assert len(job["user_message"]) <= titles.TITLE_SOURCE_CHARS
    prompt = titles.title_messages(job["user_message"], "Context")[-1]["content"]
    assert "Explain entropy?" in prompt and "(with a photo)" in prompt
    assert "/attachments/" not in prompt and marker.split("/")[2] not in prompt


@pytest.mark.asyncio
async def test_rejected_title_uses_the_users_words_after_one_call() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    question = "Solve 2x + 3 = 7"
    # The reply's verdict, not the ask: refused, and no second call is paid for.
    with patch.object(litellm_gateway, "complete_text", AsyncMock(return_value="x = 2")) as model:
        title = await titles.generate_title(settings, question, "So x = 2.")
    model.assert_awaited_once()
    assert title == titles.ChatTitle("Solve 2x + 3 = 7", fallback=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("model_title", ["x^2", "**"])
async def test_a_bare_power_is_stored_as_the_drawer_prints_it(model_title: str) -> None:
    """ "x^2" named the chat "x²", which the job's own check refused again: no title was
    stored (review of #3201). The model's "x^2", or its refused name, both store "x²"."""
    from app.tests.fakes import FakeSessionCM

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    set_title = AsyncMock(return_value=True)
    with (
        patch.object(litellm_gateway, "complete_text", AsyncMock(return_value=model_title)),
        patch.object(titles, "SessionLocal", side_effect=lambda: FakeSessionCM(AsyncMock())),
        patch("app.modules.conversation.chats_repository.set_title_if_empty", set_title),
    ):
        applied = await titles.generate_chat_title(
            settings, uuid4(), "x^2", "x squared is x times x.", user_id=uuid4()
        )
    assert applied is True
    assert set_title.await_args is not None
    assert set_title.await_args.args[2] == "x²"


@pytest.mark.parametrize(
    "source", ["sin(x) = 0", "log(x) = 2", "xy = 12", "sin x = 0.5", "lim x → 0"]
)
def test_function_notation_uses_the_app_language(source):
    assert "in Russian." in titles.title_messages(source, "answer", locale="ru")[-1]["content"]
    assert titles.finalize_generated_title("Уравнение синуса", source) is not None


def test_fallback_preserves_captions():
    for attachment in (_PHOTO, _PDF):
        assert titles.fallback_title(f"Solve 2x + 3 = 7\n{attachment}").text == "Solve 2x + 3 = 7"
    assert titles.fallback_title(_PDF).text == "Chemistry Unit 4"
    for literal in ("How do I parse [Image: ...] markers?", "Error [File: config.yaml] not found"):
        assert titles.fallback_title(literal).text.startswith(literal.split()[0])
        assert titles.finalize_generated_title("Greeting", literal).text == "Greeting"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("__init__()", "__init__()"),
        ("**H**2O", "H2O"),
        ("**f**(x) = 2x", "f(x) = 2x"),
        ("** Document Summaries **", "Document Summaries"),
        ("**Budget **", "Budget"),
        ("** **", None),
    ],
)
def test_emphasis_boundaries(raw, expected):
    assert normalize_chat_title(raw) == expected
    assert normalize_stored_chat_title(raw) == expected


@pytest.mark.parametrize("name", ['"Bob"!', 'Learn "Python"!'])
def test_manual_title_keeps_quotes_before_an_exclamation(name: str) -> None:
    from app.core.validation import normalize_stored_chat_title

    assert normalize_stored_chat_title(name) == name


def test_japanese_titles_can_switch_scripts() -> None:
    assert titles.finalize_generated_title("平仮名学習", "ひらがなをおしえて") == titles.ChatTitle(
        "平仮名学習"
    )


def test_power_factorial_survives_both_title_normalizations() -> None:
    from app.core.validation import normalize_chat_title

    title = titles.finalize_generated_title("Simplify x^2!", "Simplify x^2!")
    assert title is not None
    assert normalize_chat_title(title.text) == "Simplify x²!"


@pytest.mark.parametrize(
    "name", ['Meeting with "Bob"', '"A" and "B"', "Meeting with ‘Bob’", 'Bob\'s "Trip"']
)
def test_balanced_quotes_inside_a_rename_survive(name: str) -> None:
    assert normalize_stored_chat_title(name) == name


@pytest.mark.parametrize("raw", ["Simplify 2 + α!", "Simplify (x - 1)!", "Simplify 2 * 3 * 4"])
def test_operators_survive_generation_and_save(raw: str) -> None:
    title = titles.finalize_generated_title(raw, raw)
    assert title is not None
    assert normalize_stored_chat_title(title.text) == raw
