"""What the title model reads, the names refused, and the user's words in their place."""

import time
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from app.core.config import Settings
from app.gateways import litellm_gateway
from app.modules.attachments.markers import image_marker
from app.modules.chat import title_quality, titles
from app.services.prompt_safety import PASTED_TEXT_HEADER

# Fixed ids: a test id built from a random one differs between pytest-xdist workers.
_PHOTO = image_marker(UUID(int=1))
_PDF = (
    f"[File: /attachments/{UUID(int=2)}/file]\n[File (application/pdf)]\n[page 1] Chemistry Unit 4"
)


@pytest.mark.parametrize("opener", ["Hi!", "Thanks!", "How are you?", "ok"])
def test_small_talk_names_nothing_but_a_subject_or_attachment_does(opener: str) -> None:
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
    """The model is told to name it Greeting, a placeholder the first turn with a subject
    replaces, in every language alike (review of #3201: only English ones were held for a
    topic)."""
    assert titles._NO_SUBJECT_RULE in titles.title_messages(ask, "Sure!")[0]["content"]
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
    # Saved with a placeholder note, as Greeting is (``titles._title_untitled``).
    assert named is not None and named.text == label and named.nothing_to_name
    assert titles.may_be_placeholder(named.text)
    bare = _PHOTO if label == "Photo" else _PDF.split("\n", 1)[0]
    assert titles.fallback_title(bare) == titles.ChatTitle(label, nothing_to_name=True)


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
    assert "[File (" not in prompt and "[page 1]" not in prompt and "Chemistry Unit 4" in prompt


def test_hindi_has_language_though_its_vowel_signs_part_its_letters() -> None:
    """Read as no language, "हिंदी सीखें" let an English title through in an English app."""
    assert title_quality.has_language("हिंदी सीखें")
    assert not title_quality.has_language("2x + 3 = 7")
    assert titles.finalize_generated_title("Learning Hindi", "हिंदी सीखें") is None
    assert titles.finalize_generated_title("हिंदी सीखना", "हिंदी सीखें") is not None
    prompt = titles.title_messages("हिंदी सीखें", "ठीक है", locale="en")[-1]["content"]
    assert "in English." not in prompt


@pytest.mark.parametrize(
    ("raw", "question"),
    [
        ("Photosynthesis\nHere's why", "Explain photosynthesis"),
        ("x = 2", "Solve 2x=22"),
        ("التمثيل الضوئي", "ስለ ፎቶሲንተሲስ አስተምረኝ"),
        ("Learning Hindi", "हिंदी सीखें"),
        ("x = 2", "Solve 2x + 3 = 7"),
        ("x = ±2", "Solve x^2 = 4"),
        ("x = 2, 3", "Solve x^2 - 5x + 6 = 0"),
        ("x = -2 or x = 2", "Solve x^2 = 4"),
        ("x = 2,5", "Résoudre 2x = 5"),
        ("v = 10 m/s", "How fast is a car that goes 50 m in 5 s?"),
        ("x = 1e3", "Solve x/100 = 10"),
        ("x=2,y=3", "Solve x+y=5 and x-y=-1"),
        ("x=2, y=3", "Solve x+y=5 and x-y=-1"),
        ("x = 2", "Graph x = 20"),
        ("x = 2", "Graph x = 2.5"),
        ("x = 2", "Graph x = 2 + y"),
        ("x = 2", "Graph 2x = 2"),
        ("x = 2", "Solve x = 2(y + 1) when y = 0"),
        ("x = 2", "Solve x = 2 (y + 1) when y = 0"),
        ("x = 2", "Solve x = 2 sin (y) when y = 0"),
        ("x = 2", "Solve x = 2 y when y = 1"),
        ("42 kg", "Convert 42 kg/m to ounces per inch"),
        ("a = 9.8 m/s²", "What is gravitational acceleration?"),
        ("3.2E−4 kg", "Convert 0.32 g to kg"),
        ("A title that runs on for many more words than any history row needs", "Plan a trip"),
        ("Document", "Summarize my essay"),
        ("Photo", "What breed is this dog?"),
    ],
)
def test_rejects_automatic_labels_answers_and_wrong_languages(raw: str, question: str) -> None:
    assert titles.finalize_generated_title(raw, question) is None


@pytest.mark.asyncio
async def test_a_plus_or_minus_result_falls_back_to_the_question() -> None:
    """ "x = ±2" for "Solve x^2 = 4" is the reply's answer, not the chat's subject."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch.object(litellm_gateway, "complete_text", AsyncMock(return_value="x = ±2")):
        title = await titles.generate_title(settings, "Solve x^2 = 4", "x = ±2")
    assert title == titles.ChatTitle("Solve x^2 = 4", fallback=True)


# Asserts on the wall clock: CI runs it alone (``test_wall_clock_marks``).
@pytest.mark.wall_clock
def test_a_long_text_is_never_read_for_small_talk() -> None:
    """Small talk is short: past its length a text is never read for it (the padding after
    "hi" is never collapsed), so no pattern runs over a long paste on the loop."""
    padded = "hi" + " " * 250
    assert not titles.is_casual_opener(padded)
    assert not titles.names_nothing(padded)
    started = time.perf_counter()
    assert not titles.names_nothing("__!" + "**!" * 1400)
    assert time.perf_counter() - started < 0.05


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
    Spanish)": its Spanish name was refused."""
    words = "Explain photosynthesis please"
    assert titles.finalize_generated_title("Explicación de la fotosíntesis", words, locale="es")


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("Crème brûlée recipe", "Explain how to make creme brulee"),
        ("Crème brûlée recipe", "How do I make French burnt cream?"),
        ("Crème brûlée", "what's that french dessert with burnt sugar on top"),
        ("Día de los Muertos", "what is the mexican day of the dead holiday"),
        ("Pão de queijo recipe", "how do I make brazilian cheese bread"),
        ("Le Chatelier's Principle", "explain chatelier's principle"),
    ],
)
def test_a_loanword_or_a_name_in_latin_letters_is_kept(title: str, words: str) -> None:
    """Read as French, Spanish or Portuguese, these English titles were refused and the chat
    was named from the user's first words ("What's that french dessert with burnt")."""
    for locale in ("en", "es", None):
        assert titles.finalize_generated_title(title, words, locale=locale) is not None


@pytest.mark.parametrize("words", ["OK", "NO", "HI"])
def test_small_talk_in_capitals_falls_back_to_a_placeholder(words: str) -> None:
    assert titles.fallback_title(words).nothing_to_name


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


def test_a_long_captions_question_reaches_the_model_beside_its_file() -> None:
    """Kept in the queued job, the question ending a long caption was cut from the prompt,
    which read only the caption's opening and the file's ending."""
    caption = "Here are three proposals from our vendors. " * 40 + "Compare the costs of these?"
    message = f"{caption}\n[File: /attachments/{UUID(int=3)}/file]\n" + "Line item 12 USD. " * 400
    job = titles.title_job_payload(
        chat_id=uuid4(), user_id=uuid4(), user_message=message, assistant_message="Sure."
    )
    prompt = titles.title_messages(job["user_message"], "Sure.")[-1]["content"]
    assert "Compare the costs of these?" in prompt
    assert "Here are three proposals" in prompt and "Line item 12 USD." in prompt
    assert "/attachments/" not in prompt


def test_a_long_pastes_trailing_question_names_the_fallback() -> None:
    """The question after a pasted chapter names the chat, not the chapter's opening."""
    queued = titles.title_job_payload(
        chat_id=uuid4(),
        user_id=uuid4(),
        user_message="Chapter 5. " * 1000 + "Explain entropy?",
        assistant_message="Entropy is…",
    )["user_message"]
    assert titles.fallback_title(queued).text == "Explain entropy"


_RUSSIAN_PDF = f"[File: /attachments/{UUID(int=4)}/file]\n[File (application/pdf)]\n" + (
    "Квантовая механика изучает поведение частиц. " * 20
)
_HINDI_PDF = f"[File: /attachments/{UUID(int=5)}/file]\n[File (application/pdf)]\n" + (
    "यह एक कविता है। " * 20
)


@pytest.mark.parametrize(
    ("message", "title"),
    [
        (f"Summarize this\n{_RUSSIAN_PDF}", "Quantum mechanics summary"),
        (f"Translate this Hindi poem into English\n{_HINDI_PDF}", "Translate Hindi poem"),
    ],
)
def test_a_title_is_held_to_the_users_words_not_the_files(message: str, title: str) -> None:
    """The file's Cyrillic or Devanagari refused an English title for an English caption, and
    the chat was named "Summarize this"."""
    assert titles.finalize_generated_title(title, message, locale="en") == titles.ChatTitle(title)
    assert "in English." in titles.title_messages(message, "Sure.", locale="en")[-1]["content"]


@pytest.mark.parametrize("label", ["Photo", "Image", "File", "Document"])
def test_the_models_label_for_an_attachment_is_its_placeholder(label: str) -> None:
    """ "Photo" for "What is this?" with a photo was refused, and the fallback "What is this"
    was a name no later turn replaced."""
    named = titles.finalize_generated_title(label, f"What is this?\n{_PHOTO}")
    assert named == titles.ChatTitle("Photo", nothing_to_name=True)
    assert titles.finalize_generated_title(label, "What is this?") is None


def test_pasted_text_is_the_users_own_words() -> None:
    """The composer stores a long paste as a file (its link, then ``PASTED_TEXT_HEADER``):
    read as an attachment's text, the request in it was dropped for the File placeholder."""
    paste = (
        f"[File: /attachments/{UUID(int=6)}/file]\n{PASTED_TEXT_HEADER}\n"
        "Rewrite this cover letter for a nursing job. Dear hiring manager, I am writing to apply."
    )
    assert titles.fallback_title(paste).text.startswith("Rewrite this cover letter")
    assert titles.finalize_generated_title("Greeting", paste) == titles.ChatTitle(
        "Greeting", nothing_to_name=True
    )


def test_a_long_paste_beside_a_file_never_exposes_a_path() -> None:
    paste = f"[File: /attachments/{UUID(int=7)}/file]\n{PASTED_TEXT_HEADER}\n" + "Notes. " * 900
    message = f"{paste}\n{_PDF}\n" + "Unit text. " * 400
    job = titles.title_job_payload(
        chat_id=uuid4(), user_id=uuid4(), user_message=message, assistant_message="Sure."
    )
    assert len(job["user_message"]) <= titles.TITLE_SOURCE_CHARS
    prompt = titles.title_messages(job["user_message"], "Sure.")[-1]["content"]
    assert "/attachments/" not in prompt and "[File" not in prompt
    assert titles.fallback_title(job["user_message"]).text.startswith("Notes.")


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("Finding y when x = 3", "If x = 3, find y"),
        ("Finding y when x = 2", "Given x = 2. Find y in y = 3x + 1."),
        ("Graphing y = 2 sin(x)", "Graph y = 2sin(x)"),
        ("Translate Hindi greeting", "Translate नमस्ते into English"),
        ("Solve 2x = 8", "Solve 2x = 8"),
        ("v = 10 m/s", "v = 10 m/s"),
        ("Graph of x = 2", "Graph x=2."),
        ("42 kg", "Convert 42 kg to pounds"),
        ("42 kg", "Convert 42kg to pounds"),
        ("42kg", "Convert 42 kg to pounds"),
        ("a = 9.8 m/s²", "Explain a=9.8m/s²"),
        ("Ball of mass m = 2 kg thrown upward", "A ball of mass m=2kg is thrown upward"),
        ("Solving 2x + 3y = 7 and x - y = 1", "Solve 2x + 3y = 7 and x - y = 1"),
        ("User interface guidelines summary", f"Summarize this\n{_PDF}\nUser interface rules"),
        ("Finding y when x = 3", f"Solve this\n{_PDF}\nGiven x = 3, find y"),
    ],
)
def test_the_users_own_values_and_latin_prose_name_a_chat(title: str, words: str) -> None:
    """A value the user gave is no verdict, and Latin prose around another script is the
    request's language: "Translate Hindi greeting" was refused for the Devanagari."""
    assert titles.finalize_generated_title(title, words, locale="en") == titles.ChatTitle(title)


def test_a_paste_link_at_the_cut_never_reaches_the_model() -> None:
    """A paste is no attachment, so the queued copy was cut as plain text, through its link."""
    caption = "Please look at this. " + " " * 1930
    paste = f"[File: /attachments/{UUID(int=8)}/file]\n{PASTED_TEXT_HEADER}\n" + "Notes. " * 900
    for at in range(-40, 41, 8):
        message = caption[: len(caption) + at] + "\n" + paste
        job = titles.title_job_payload(
            chat_id=uuid4(), user_id=uuid4(), user_message=message, assistant_message="Sure."
        )
        assert "/attachments/" not in job["user_message"]
        assert (
            "/attachments/"
            not in titles.title_messages(job["user_message"], "Sure.")[-1]["content"]
        )


@pytest.mark.parametrize(("caption", "title"), [("Summarize this", None), ("Thanks!", "Photo")])
def test_a_photo_before_a_long_paste_keeps_its_caption(caption: str, title: str | None) -> None:
    """The queued copy put its photo marker right above the paste header, which read as a
    paste: the caption's split was lost, and the Russian paste refused an English title."""
    paste = f"[File: /attachments/{UUID(int=9)}/file]\n{PASTED_TEXT_HEADER}\n" + (
        "Квантовая механика изучает поведение частиц. " * 120
    )
    message = f"{caption}\n{_PHOTO}\n{paste}"
    queued = titles.title_job_payload(
        chat_id=uuid4(), user_id=uuid4(), user_message=message, assistant_message="Sure."
    )["user_message"]
    assert len(queued) <= titles.TITLE_SOURCE_CHARS
    if title is None:
        named = titles.finalize_generated_title("Quantum mechanics summary", queued, locale="en")
        assert named == titles.ChatTitle("Quantum mechanics summary")
    else:
        assert titles.fallback_title(queued) == titles.ChatTitle(title, nothing_to_name=True)


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("Installing Python on Windows", "Как установить Python на Windows?"),
        ("Learning Python", "Научи меня Python"),
        ("Learning Python", "Python सीखें"),
        ("How React works", "Объясни, как работает React"),
        ("DNA lesson", "ስለ DNA አስተምረኝ"),
    ],
)
def test_a_latin_name_in_another_scripts_request_keeps_it_to_that_script(
    title: str, words: str
) -> None:
    """One Latin name ("Python", "DNA") counted as Latin prose and let an English title
    through for a Russian, Hindi or Amharic request."""
    for locale in ("en", "ru"):
        assert titles.finalize_generated_title(title, words, locale=locale) is None


@pytest.mark.asyncio
async def test_a_title_in_the_apps_script_is_kept_through_generation() -> None:
    """``generate_title`` hands the app's language to the check: without it a Russian app's
    "Выбор ноутбука" for "Recommend me a laptop" was refused for the user's first words."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    model = AsyncMock(return_value="Выбор ноутбука")
    with patch.object(litellm_gateway, "complete_text", model):
        title = await titles.generate_title(
            settings, "Recommend me a laptop", "Here are three.", locale="ru"
        )
    assert title == titles.ChatTitle("Выбор ноутбука")


@pytest.mark.asyncio
async def test_rejected_title_uses_the_users_words_after_one_call() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    question = "Solve 2x + 3 = 7"
    # The reply's verdict, not the ask: refused, and no second call is paid for.
    with patch.object(litellm_gateway, "complete_text", AsyncMock(return_value="x = 2")) as model:
        title = await titles.generate_title(settings, question, "So x = 2.")
    model.assert_awaited_once()
    assert title == titles.ChatTitle("Solve 2x + 3 = 7", fallback=True)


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
    ("note", "words"),
    [
        ("[No response generated]", "Tell me one joke"),
        ("(No subject)", "Tell me one joke"),
        ("[Joke]", "Tell me one joke"),
        ("<Essay>", "Suggest a title for my essay"),
        ("【sin título】", "cuéntame un chiste"),
        ("（笑话）", "讲个笑话"),
    ],
)
def test_a_note_in_brackets_is_no_name(note: str, words: str) -> None:
    assert titles.finalize_generated_title(note, words) is None
    assert titles.finalize_generated_title(note[1:-1], words) is not None


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("[OH-] in Mg(OH)2", "find [OH-] in a saturated solution of Mg(OH)2"),
        ("[OH-]", "what is [OH-]?"),
        ("Expanding (x+1)(x-2)", "expand (x+1)(x-2)"),
        ("(f∘g)(5)", "Find (f∘g)(5)"),
    ],
)
def test_brackets_that_are_the_users_stay(title: str, words: str) -> None:
    assert titles.finalize_generated_title(title, words) == titles.ChatTitle(title)


def test_japanese_titles_can_switch_scripts() -> None:
    assert titles.finalize_generated_title("平仮名学習", "ひらがなをおしえて") == titles.ChatTitle(
        "平仮名学習"
    )


def test_pdf_fallback_uses_the_subject_across_pages_without_generated_labels() -> None:
    from app.modules.attachments.text_extract import pdf_excerpt

    excerpt = pdf_excerpt(
        {1: "Chemistry", 12: "Unit 4 Study Guide"}, set(), 12, 500, page_capped=False
    )
    header = _PDF.rsplit("\n", 1)[0]
    message = f"{header}\n{excerpt.text}"
    assert titles.fallback_title(message).text == "Chemistry Unit 4 Study Guide"
    assert titles.fallback_title(f"[page 3] notes\n{message}").text == "[page 3] notes"
    assert titles.fallback_title("[page 3] notes").text == "[page 3] notes"
