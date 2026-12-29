"""Shared helpers for chat title validation, display, and LLM generation."""

import asyncio
import logging
import re
from dataclasses import dataclass
from uuid import UUID

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.db import SessionLocal
from app.core.validation import BORING_CHAT_TITLES as BORING_CHAT_TITLES
from app.core.validation import normalize_chat_title as normalize_chat_title
from app.core.validation import (
    normalize_locale_code,
    unwrap_chat_title,
)
from app.gateways import litellm_gateway, mock_llm
from app.models.routing_lanes import ROUTING
from app.modules.attachments.markers import (
    has_attachment_refs,
    image_attachment_ids_from_text,
    image_marker,
    without_attachment_refs,
)
from app.modules.chat import title_maths, title_placeholder, title_quality
from app.modules.chat.title_event import announce_title
from app.modules.conversation import service as conversation_service
from app.modules.turn_reading.conversation import is_social_opener
from app.modules.turn_reading.reactions import is_reaction_turn
from app.modules.turn_reading.readable import (
    has_english_word,
    has_other_language_word,
)
from app.modules.turn_reading.routing import is_lightweight_chat_turn
from app.services.prompt_safety import PASTED_TEXT_HEADER
from app.services.stem.symbolic_text import fold_braced_powers, fold_latex_marks
from app.services.subject_scan import words_after_scanner_caption
from app.services.text.glyphs import TO_SUPERSCRIPT
from app.services.text.locale import locale_display_name
from app.services.text.text_normalize import cap_text_head_tail, collapse_ws

GREETING_CHAT_TITLE = "Greeting"


@dataclass(frozen=True)
class ChatTitle:
    """A generated name, and whether the turn it was made from had nothing to name (a
    greeting, thanks, small talk): then a later turn with a subject names the chat again
    (``title_placeholder``)."""

    text: str
    nothing_to_name: bool = False
    # The user's own first words, the model's name rejected: never good enough to replace a
    # placeholder ("Ok thanks" over "Greeting" left the real question unnamed).
    fallback: bool = False


def title_job_key(chat_id: UUID) -> str:
    """The ``topic`` job's dedupe key: one title per chat, however many ask for it."""
    return f"topic:{chat_id}"


def title_job_payload(
    *,
    chat_id: UUID,
    user_id: UUID,
    user_message: str,
    assistant_message: str,
    locale: str | None = None,
) -> dict[str, str]:
    """Keep both ends of a paste. The actual question often follows the source text."""
    payload = {
        "chat_id": str(chat_id),
        "user_id": str(user_id),
        "user_message": _bounded_source(user_message),
        "assistant_message": cap_text_head_tail(assistant_message, TITLE_SOURCE_CHARS),
    }
    if isinstance(locale, str) and locale:
        payload["locale"] = locale
    return payload


# Exact whole-message openers after unwrap + casefold. Longer first messages
# still go to title-model (e.g. "good morning, help me with physics").
_CASUAL_OPENERS = frozenset(
    {
        "hi",
        "hii",
        "hello",
        "hello hello",
        "hey",
        "hey there",
        "hi there",
        "hello there",
        "yo",
        "hiya",
        "howdy",
        "sup",
        "gm",
        "good morning",
        "good afternoon",
        "good evening",
        "good night",
        "morning",
        "evening",
        "thanks",
        "thank you",
        "what's up",
        "whats up",
        "how are you",
        "how's it going",
        "hows it going",
        "hey raylem",
        "hi raylem",
    }
)

_logger = logging.getLogger(__name__)

# Maths the keypad sends as LaTeX ("$3x^{2}-2x=8$"). Read raw, the title model dropped the
# braces and the caret and titled it "3x2-2x=8", another expression; folded to "3x^2-2x=8"
# first, it keeps the power. Only a dollar span with LaTeX in it is unwrapped: "$25,000" is money.
_DOLLAR_SPAN = re.compile(r"(\${1,2})([^$\n]+?)\1")
_LATEX_INSIDE = re.compile(r"[\\^_{}]")
# A whole-number power, as the title model writes it ("3x^2", "10^{-3}"); "x^2.5" and
# "x^25.5" stay as they are (the digits never back off to make a whole number).
# Not in a tower: "2^3^2" raised is 2³², another number.
_CARET_POWER = re.compile(
    r"(?<!\^\d)(?<!\^\d\d)\^(?:\{(-?[0-9]+)\}|(-?[0-9]+))(?!\d|[.,]\d|\s?\^|!)"
)
# Bound the queued content and the work of cleaning it.
TITLE_SOURCE_CHARS = 4000
_NO_WORDS = "(a photo or file, sent with no words)"


def _at_attachment(text: str) -> tuple[str, str] | None:
    """The user's words before a message's first attachment, and that attachment on; None for
    a message with none. Text the composer turned into a file (its link, then
    ``PASTED_TEXT_HEADER``) is the user's own words, never an attachment's."""
    lines = text.splitlines(keepends=True)
    for at, line in enumerate(lines):
        pasted = at + 1 < len(lines) and lines[at + 1].strip() == PASTED_TEXT_HEADER
        if has_attachment_refs(line) and not pasted:
            return "".join(lines[:at]), "".join(lines[at:])
    return None


def _subject_words(user_message: str) -> str:
    """The words a title is held to: the user's own before an attachment when they wrote any
    (a file's text may be in any language), else the message's."""
    split = _at_attachment(user_message)
    return (_own_words(split[0]) if split else "") or _own_words(user_message)


def _share(caption: str, body: str, room: int) -> tuple[str, str]:
    """``room`` shared by a caption and the file's text after it, each cut in its middle: the
    caption keeps what the body leaves it (a long one beside a short file loses none), and
    the question that ends it."""
    caption = cap_text_head_tail(caption, room - min(len(body), room // 2)) if caption else ""
    return caption, cap_text_head_tail(body, room - len(caption))


def _without_links(text: str) -> str:
    """``text`` without its attachment links and the paste header: a cut through one would
    leave half a storage path to read as prose. A paste's text stays, the user's own words."""
    lines = without_attachment_refs(text).splitlines()
    return "\n".join(line for line in lines if line.strip() != PASTED_TEXT_HEADER)


def _bounded_source(text: str) -> str:
    if len(text) <= TITLE_SOURCE_CHARS:
        return text
    # One marker line for the attachments, whole, and the caption before it, which
    # ``fallback_title`` tells from the file's text by that boundary.
    split = _at_attachment(text)
    if split is None:
        return cap_text_head_tail(_without_links(text), TITLE_SOURCE_CHARS)
    ids = image_attachment_ids_from_text(text)
    marker = image_marker(ids[0]) if ids else "[File: attached]"
    room = TITLE_SOURCE_CHARS - len(marker) - 2
    caption, body = _share(_without_links(split[0]), _without_links(split[1]), room)
    return "\n".join(part for part in (caption, marker, body) if part)


def _prompt_words(user_message: str) -> str:
    """What the title model reads of the message, both ends of it: a caption and its file's
    text each keep theirs, so the question that ends a long caption is read."""
    split = _at_attachment(user_message)
    caption = _own_words(split[0]) if split else ""
    if not split or not caption:
        return cap_text_head_tail(_title_source(user_message), _MESSAGE_CHARS)
    caption, body = _share(caption, _own_words(split[1]), _MESSAGE_CHARS - 1)
    return f"{caption} {body}".strip()


def _without_file_headers(text: str) -> str:
    """A file's ``[File (application/pdf)]`` line is the server's label, never the user's:
    read as words it named a chat "this? [File (application/pdf)] Chemistry Unit 4"."""
    lines = []
    pdf = False
    for line in text.splitlines():
        if line.lstrip().startswith("[File (") and line.rstrip().endswith("]"):
            pdf = line.strip() == "[File (application/pdf)]"
            continue
        # Only the PDF excerpt has generated page prefixes. Keep the same
        # notation in a caption, a pasted question or another kind of file.
        if line.strip() == PASTED_TEXT_HEADER:
            pdf = False
        lines.append(re.sub(r"^\[(?:PDF )?page [0-9]+\] ", "", line) if pdf else line)
    return "\n".join(lines)


def _own_words(user_message: str) -> str:
    """The user's message as the title model reads it: keypad LaTeX folded to plain powers.

    A shared PDF's text comes padded with runs of spaces, behind a storage-path line: the
    model's first characters held "Make me 3 quiz questions from this", a path and blanks, and
    it titled the chat with the user's words. Without the path and the padding, the file's
    own words ("Chemistry Unit 4 Study Guide") fit.

    The scanner's caption ("Solve the math problem in this image step by step.") is the
    app's words, not the student's: read as the ask, a screenshot sent with it was titled
    "No Math Problem Found". Without it, a bare scan is a photo with no words, named by what
    the reply says it shows.
    """
    unwrapped = _DOLLAR_SPAN.sub(
        lambda span: (
            title_maths.keyed(span.group(2))
            if _LATEX_INSIDE.search(span.group(2))
            else span.group(0)
        ),
        words_after_scanner_caption(_bounded_source(user_message)),
    )
    readable = collapse_ws(_without_file_headers(without_attachment_refs(unwrapped)))
    # Only the keypad's braces: a raised character stays as typed, prose or maths. Folded
    # as maths, "Kʷak̓ʷala" was titled from "K^(w)ak̓ʷala" and "nᵗʰ" from "n^(th)".
    return fold_braced_powers(fold_latex_marks(readable))


def _title_source(user_message: str) -> str:
    """The user's words; a photo sent alone is nothing but its path: the reply says what it
    shows, and an empty turn is one a provider may refuse."""
    return _own_words(user_message) or _NO_WORDS


# The name is what the user asked, never what the reply concluded: given the reply as the
# chat's last turn, the title model named chats by their verdict ("Equation No Solution",
# "Arsenal beats Chelsea 2-1") or in stacked nouns ("User Name Inquiry"), and answered
# Spanish and Amharic chats in English. The reply now comes as context inside one turn.
# Bound the prompt even for long pastes and extracted files.
# "Remind me to submit my essay…" was titled "Reminder to submit essay…" and "Remember that
# I'm allergic to penicillin" "Penicillin allergy reminder", though no reminder was made and
# the home card offered the chat back as one (QA walk, 2026-12-02).
REMIND_BY_SUBJECT = (
    "A remind or remember request is named by its subject, never as a reminder or a note: "
    "'Essay due Friday 3pm', 'Penicillin allergy'.\n"
)
# Whether a message names its subject yet is the model's call, in any language: the server
# reads no request's words for it, and this answer is the placeholder a later turn renames.
_NO_SUBJECT_RULE = (
    "A message that names no subject yet, in any language (hi, how are you, help me with "
    f"my homework) is named {GREETING_CHAT_TITLE}, in English whatever its language."
)
_TITLE_RULES = (
    "Name this chat for a history list. Reply with only the name: 2 to 6 words, sentence "
    "case, plain text.\n"
    "Name what the user asks or is doing, in the language of their message, never the answer "
    "or result. The reply only shows what a photo or file holds. A long message often asks at "
    "its end.\n"
    "Write maths, times, dates and numbers as symbols and figures (Solving 2x + 5 = 17, "
    "4:14 AM).\n" + REMIND_BY_SUBJECT + _NO_SUBJECT_RULE
)
# Room for six words in any script: a four-word Amharic title is 24 tokens; an unused
# budget costs nothing.
_TITLE_MAX_TOKENS = 64
# What the model reads of the chat: the user's message, and the reply only as context.
_MESSAGE_CHARS = 1000
_REPLY_CHARS = 500
# Worked examples the model reads before the chat: a small model follows a shown answer
# more closely than a rule (with rules alone, a photo of an equation was still named
# "Equation with no solution" in half the runs). Each is (message, sent with a photo,
# reply, title): a photo's maths not named by its verdict, a photo named by what it shows
# rather than what it lacked, and a question named without its winner. In English, all: after a
# Spanish one, "Derivada de x³" named an English chat (2026-12-28).
_TITLE_EXAMPLES: tuple[tuple[str, bool, str, str], ...] = (
    (
        _NO_WORDS,
        True,
        "**There is no real solution.** The discriminant of x² + x + 2 = 0 is negative.",
        "Solving x² + x + 2 = 0",
    ),
    (
        _NO_WORDS,
        True,
        "I don't see a math problem here. It's a photo of a cat asleep on a laptop.",
        "Cat asleep on a laptop",
    ),
    (
        "who won the 2022 world cup final?",
        False,
        "Argentina beat France on penalties.",
        "2022 World Cup final",
    ),
)


def _title_turn(source: str, *, photo: bool, reply: str) -> str:
    """One chat as the title model reads it: the user's words, then the reply as context."""
    return f"User{' (with a photo)' if photo else ''}: {source}\nReply (context only): {reply}"


def title_messages(
    user_message: str, assistant_message: str, *, locale: str | None = None
) -> list[dict[str, str]]:
    """The title model's prompt: the rules, the worked examples, then this chat."""
    messages = [{"role": "system", "content": _TITLE_RULES}]
    for source, photo, reply, title in _TITLE_EXAMPLES:
        messages.append({"role": "user", "content": _title_turn(source, photo=photo, reply=reply)})
        messages.append({"role": "assistant", "content": title})
    chat = _title_turn(
        _prompt_words(user_message).replace("\n", " "),
        photo=bool(image_attachment_ids_from_text(user_message)),
        reply=cap_text_head_tail(collapse_ws(assistant_message), _REPLY_CHARS).replace("\n", " "),
    )
    # The rule again where a small model reads last, naming English outright: told only "the
    # message's language", it named one English chat in seven in Spanish, after the example.
    # English only on evidence: an English-language user's words with an English word and none
    # of another language ("Draw a cat"). "Quiero aprender guitarra", "2x + 3 = 7", another app
    # language and a photo with no words need a language hint from the app.
    words = _subject_words(user_message)
    english_user = normalize_locale_code(locale or "en") == "en"
    english = english_user and has_english_word(words) and not has_other_language_word(words)
    # An English user's words that show neither ("Recommend me a laptop", "Quiero aprender
    # guitarra") are named in the language the user wrote: told "the message's language and
    # script", the model titled "Recommend me a laptop" in Spanish three times in three,
    # after the Spanish example; told "English, unless …" it put "Quiero aprender guitarra"
    # and "Erkläre mir die Photosynthese" in English; told only "the language the user wrote
    # it in", it still chose Spanish 3 times in 6. Told the app's language too, it named the
    # laptop chat in English 12 times in 12 and kept the Spanish and German ones in theirs
    # (QA walk, 2026-12-02).
    if not title_quality.has_language(words) or title_maths.only_maths(words):
        language = locale_display_name(locale)
    elif english:
        language = "English"
    elif english_user and words and not has_other_language_word(words):
        language = "the language the user wrote it in (their app is in English)"
    elif not english_user:
        language = (
            f"the language the user wrote it in (their app is in {locale_display_name(locale)})"
        )
    else:
        language = "the message's language and script"
    messages.append(
        {"role": "user", "content": f"{chat}\nName what was asked or sent, in {language}."}
    )
    return messages


def _superscript_powers(title: str) -> str:
    """Powers as a book prints them, in the drawer: "3x^2 - 2x = 8" → "3x² - 2x = 8"."""
    return _CARET_POWER.sub(
        lambda power: (power.group(1) or power.group(2)).translate(TO_SUPERSCRIPT), title
    )


def needs_generated_title(title: str | None) -> bool:
    """True when the chat still needs the topic job (empty or a placeholder)."""
    cleaned = unwrap_chat_title(title or "")
    if not cleaned:
        return True
    return cleaned.casefold() in BORING_CHAT_TITLES


# Small talk is short: past this a message names something, and the readers below never
# run over a long paste.
_OPENER_MAX_CHARS = 40
_SMALL_TALK_MAX_CHARS = 200


def is_casual_opener(user_message: str) -> bool:
    if len(user_message) > _OPENER_MAX_CHARS:
        return False
    line = unwrap_chat_title(collapse_ws(user_message)).casefold()
    return bool(line) and line in _CASUAL_OPENERS


def names_nothing(user_message: str) -> bool:
    """Small talk with nothing to name, read before any model call by structure: a greeting,
    thanks, a bare "ok" or a reaction ("oh really?"). A photo or file names something, and
    whether a request names its subject yet ("Ayúdame con mi tarea") is the title model's
    call, in any language (its Greeting answer, ``finalize_generated_title``)."""
    if len(user_message) > _SMALL_TALK_MAX_CHARS or has_attachment_refs(user_message):
        return False
    words = _own_words(user_message)
    if not words or title_maths.only_maths(words):
        return False
    return (
        is_casual_opener(words)
        or is_social_opener(words)
        or is_reaction_turn(words)
        or is_lightweight_chat_turn(words)
    )


def _without_open_mark(title: str) -> str:
    """A model's "¿Qué tal?" loses its "?" in the unwrap; its "¿" goes with it. A pair still
    closed inside ("¿Qué es Python? Guía") stays whole. Only for a model's title: a user's
    own rename keeps what they typed."""
    for opening, closing in ("¿?", "¡!"):
        if title.startswith(opening) and closing not in title:
            title = title[1:].strip()
    return title


# "User" opening a title the user never wrote that word in: the chat in the third person, as a
# profile note ("User is vegetarian" for "Remember that I am vegetarian"). The rules say
# never "user", and the title model wrote it every time it was told to remember something.
# A message about users keeps it ("User interface design", "User is not defined error").
_USER_FIRST = re.compile(r"^(?:the\s+)?users?\b", re.IGNORECASE)
_USER_WORD = re.compile(r"\busers?\b", re.IGNORECASE)


def _speaks_of_the_user(title: str, words: str) -> bool:
    return bool(_USER_FIRST.match(title)) and not _USER_WORD.search(words)


_SMALL_TALK = ChatTitle(GREETING_CHAT_TITLE, nothing_to_name=True)
# What a photo or file is, never what it shows: no chat's name.
_LABELS = frozenset({"photo", "file", "image", "document"})


def _attachment_title(user_message: str) -> ChatTitle:
    """Photo or File: a placeholder (``may_be_placeholder``) a later turn's subject renames."""
    label = "Photo" if image_attachment_ids_from_text(user_message) else "File"
    return ChatTitle(label, nothing_to_name=True)


def may_be_placeholder(title: str | None) -> bool:
    """Whether a chat's title could be the one a turn with nothing to name gets: only then
    is the job's note (``title_placeholder``) worth a read. The note decides, not the
    title: a chat the user named "Greeting" has none."""
    return title in {_SMALL_TALK.text, "Photo", "File"}


def finalize_generated_title(
    raw: str | None, user_message: str, *, locale: str | None = None
) -> ChatTitle | None:
    """Greetings get a topic label; otherwise keep a normalized model title in the message's
    language (another is rejected: the user's own words name the chat instead).

    The rules have the model answer a message with nothing to name with one fixed name
    (``_TITLE_RULES``): that answer is its verdict, so the title is a placeholder."""
    if is_casual_opener(user_message):
        return _SMALL_TALK
    if raw and len(raw.strip().splitlines()) > 1:
        return None
    title = normalize_chat_title(title_maths.starless(raw)) if raw else None
    title = normalize_chat_title(_without_open_mark(title)) if title else None
    if title is None:
        return None
    # In English whatever the message's language, as the rules say: the model's verdict that
    # the words name nothing yet ("Hola\n¿cómo estás?", "Ayúdame con mi tarea"). A photo or
    # file sent with them is its placeholder instead, which a later turn names too, and so
    # is the model's bare label for it ("Photo" for "What is this?" with a photo).
    greeting = title.casefold() == GREETING_CHAT_TITLE.casefold()
    if greeting or title.casefold() in _LABELS:
        if _at_attachment(user_message) is not None:
            return _attachment_title(user_message)
        return _SMALL_TALK if greeting else None
    words = _own_words(user_message)
    language = _subject_words(user_message)
    if _speaks_of_the_user(title, words) or title_quality.poor_title(
        title, words, locale, language_words=language
    ):
        return None
    if title_maths.is_drawn(title):
        return None
    if "$" in title:  # "Derivative of $x^{3}$"
        title = title_maths.undrawn(title)
    if title_maths.only_maths(title):
        # Maths alone says what was sent, not what is asked: it gets its verb, unless the
        # user's own words hold that maths and theirs ("Graph x = 2").
        if not words or title_maths.only_maths(words):
            return _maths_title(words or title, title, locale)
        # A verb read from the maths is a guess beside words ("find the derivative of x³ + 2x"
        # was "Simplifying x³ + 2x"), in the app's language and not theirs. Only a photo's
        # maths, which the caption does not hold, still gets one.
        split = _at_attachment(user_message)
        words = title_maths.undrawn(_own_words(split[0]) if split else words)
        maths = title_maths.without_answer(words, title)
        if split and not title_maths.holds(words, maths):
            return _maths_title(maths, maths, locale)
        # The user's own ask is a name: it replaces a "Greeting", as the model's title would.
        named = ChatTitle(_superscript_powers(fallback_title(user_message, locale).text))
        if title_maths.holds(named.text, maths):
            return named
        return _ask_beside(words, maths) or named
    return ChatTitle(_superscript_powers(title))


def _maths_title(maths: str, title: str | None, locale: str | None) -> ChatTitle:
    return ChatTitle(_superscript_powers(title_maths.maths_title(maths, title, locale)))


# A fallback name is the user's first words, as many as a title holds.
_FALLBACK_WORDS = 6
_FALLBACK_CHARS = 60
# The words kept before a long message's maths.
_ASK_WORDS = 4


def fallback_title(user_message: str, locale: str | None = None) -> ChatTitle:
    """The name a chat gets when the model's is rejected (empty, a label like "Title", too
    short or too long): the user's own first words. Left unnamed, the chat was read again
    and titled again every 5 minutes (the message-page backfill), paying a call each time.

    Small talk ("OK", "HI") or words too few to name anything ("Sí") are Greeting. A photo or file
    with no words is Photo or File, a placeholder a later turn's subject renames; with a
    caption, its words name it ("Solve 2x + 3 = 7" with a photo).
    """
    # ``generate_title`` answers small talk before any call; the fallback holds the same rule
    # on its own, so no caller can name a chat "OK" from it.
    if names_nothing(user_message):
        return _SMALL_TALK
    text = _own_words(user_message)
    split = _at_attachment(user_message)
    if split is not None:
        # The caption names it, not the file's text after it; with none, the text may. A
        # caption with nothing to name ("thanks") is the placeholder's, and whether one names
        # its subject ("help me with this") was the title model's call (Greeting).
        caption = _own_words(split[0])
        if not text or (caption and names_nothing(caption)):
            return _attachment_title(user_message)
        text = caption or text
    if title_maths.only_maths(text):
        return _maths_title(text, None, locale)
    text = title_maths.undrawn(text)
    if title_maths.is_drawn(text):
        return _maths_title(title_maths.maths_in(text), None, locale)
    if len(text) > _MESSAGE_CHARS:
        # A trailing question after a pasted article is a better label than its opening.
        last = re.split(r"(?<=[.!?…]) +", text)[-1]
        if last.endswith("?"):
            text = last
    words = text.split()
    if not words:
        return _SMALL_TALK
    head = words[0]
    # Spaces in a short equation are formatting. A word cutoff can drop the RHS.
    # So are those in a sum: "x^3 + 2x" counts as no words.
    whole = "=" in text and len(text) <= _FALLBACK_CHARS
    prose = 1
    for word in words[1:]:
        prose += title_quality.is_prose(word)
        if (prose > _FALLBACK_WORDS and not whole) or len(head) + 1 + len(word) > _FALLBACK_CHARS:
            break
        head = f"{head} {word}"
    head = head[:_FALLBACK_CHARS]
    if words[0].isalpha() and words[0].islower():
        head = head[0].upper() + head[1:]
    named = normalize_chat_title(head)
    return ChatTitle(named, fallback=True) if named else _SMALL_TALK


def _ask_beside(words: str, maths: str) -> ChatTitle | None:
    """The last words of a long message up to its maths: "find the derivative of x^3+2x"."""
    parts = words.split()
    ends = (n for n in range(1, len(parts) + 1) if title_maths.holds(" ".join(parts[:n]), maths))
    end = next(ends, 0)
    begins = (n for n in range(end - 1, -1, -1) if title_maths.holds(" ".join(parts[n:end]), maths))
    begin = next(begins, 0)
    for start in range(begin + 1 if end else 0):
        prose = sum(map(title_quality.is_prose, parts[start:begin]))
        tail = " ".join(parts[start:end])
        if prose <= _ASK_WORDS and len(tail) <= _FALLBACK_CHARS:
            named = normalize_chat_title(tail)
            return ChatTitle(_superscript_powers(named[0].upper() + named[1:])) if named else None
    return None


async def generate_title(
    settings: Settings,
    user_message: str,
    assistant_message: str,
    *,
    locale: str | None = None,
) -> ChatTitle | None:
    if names_nothing(user_message):
        return _SMALL_TALK

    if mock_llm.should_mock_llm(settings):
        return finalize_generated_title(
            await mock_llm.mock_title(_own_words(user_message) or assistant_message),
            user_message,
            locale=locale,
        ) or fallback_title(user_message, locale)

    raw = await litellm_gateway.complete_text(
        settings=settings,
        model_alias=ROUTING.titles,
        messages=title_messages(user_message, assistant_message, locale=locale),
        max_tokens=_TITLE_MAX_TOKENS,
    )
    if raw is None:
        # The provider failed: a later request may ask again.
        return None
    # One call per ask: a rejected name falls back to the user's words, never another call.
    return finalize_generated_title(raw, user_message, locale=locale) or fallback_title(
        user_message, locale
    )


async def generate_chat_title(
    settings: Settings,
    chat_id: UUID,
    user_message: str,
    assistant_message: str,
    *,
    user_id: UUID,
    locale: str | None = None,
    redis: Redis | None = None,
    replaces: str | None = None,
) -> bool:
    """Title the chat from an exchange (the ``topic`` job); True when one applied.

    The chat's first exchange titles an untitled chat. With ``replaces``, a later one
    replaces that placeholder, made from a turn with nothing to name
    (``title_placeholder``), and only a title that names something does. False (nothing
    usable, or the chat already has a title) leaves the job not done, so a later request
    may try again; the caller says so to the queue. An applied title is announced on
    ``redis`` for the phone waiting on it (``title_event``).
    """
    if not user_message.strip() or not assistant_message.strip():
        return False
    # "ok" or an emoji names nothing and asks no model, so it is no try either: three of them
    # left the maths that came next under "Greeting".
    if replaces is not None and names_nothing(user_message):
        return False
    # A retitle queued before the user renamed the chat, or before another turn named it:
    # nothing is left to replace, and no model call is paid for it.
    if replaces is not None and redis is not None:
        if await title_placeholder.placeholder_title(redis, chat_id) != replaces:
            return False
    try:
        title = await asyncio.wait_for(
            generate_title(settings, user_message, assistant_message, locale=locale),
            timeout=15.0,
        )
        text = normalize_chat_title(title.text) if title is not None else None
        if title is None or not text:
            return False
        named = ChatTitle(text, title.nothing_to_name, title.fallback)
        if replaces is not None:
            applied = await _replace_placeholder(chat_id, replaces, named, user_id, redis)
        else:
            applied = await _title_untitled(chat_id, named, user_id, redis)
        if applied and redis is not None:
            await announce_title(redis, chat_id, text)
        return applied
    except Exception:
        _logger.exception("Topic generation failed for chat_id=%s", chat_id)
        raise


async def _title_untitled(
    chat_id: UUID, title: ChatTitle, user_id: UUID, redis: Redis | None
) -> bool:
    async with SessionLocal() as session:
        applied = await conversation_service.set_title_if_empty(
            session, chat_id, title.text, user_id=user_id, commit=False
        )
        await session.commit()
    if applied and title.nothing_to_name and redis is not None:
        await title_placeholder.remember_placeholder(redis, chat_id, title.text)
    return applied


async def _replace_placeholder(
    chat_id: UUID, placeholder: str, title: ChatTitle, user_id: UUID, redis: Redis | None
) -> bool:
    """A later turn's name over the placeholder; one that names nothing again, or only
    repeats the user's words because the model's name was rejected, is a try."""
    if title.nothing_to_name or title.fallback:
        if redis is not None:
            await title_placeholder.count_try(redis, chat_id)
        return False
    async with SessionLocal() as session:
        applied = await conversation_service.replace_title(
            session, chat_id, placeholder, title.text, user_id=user_id, commit=False
        )
        await session.commit()
    # Named now, or renamed by the user in between: either way nothing is left to replace.
    if redis is not None:
        await title_placeholder.forget_placeholder(redis, chat_id)
    return applied
