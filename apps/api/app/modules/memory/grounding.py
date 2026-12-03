"""Hold every learned fact to the user's own words in the message it came from.

The memory model quotes the words that state each fact and says how the user said them
(``MemoryFactOp.quote`` / ``stated_as``). Its reading is the model's; these checks are the
server's, no IO:

- the quote is in one of the user lines the pass read, so a fact the model made up has
  no line to stand on, and that line's message becomes the fact's source;
- the fact shares a word with the quote where the two can be compared, so "Lawer" (a
  typo of "lawyer?") never becomes "User is a lawyer";
- the quote gives the fact's answer, not only its question: "my name" shares "name" with
  "User's name is Binne" and states no name (``slots.frame_words``);
- a gender, age, religion or relationship is said by the user about themselves, in a line
  that speaks in the first person: "With female", picking a voice, is no gender;
- only what the user stated about their own life is kept, unless they asked to remember it;
- never what a request for writing hands over ("write my landlord an email about the
  broken heater in my flat"): the words after the line asks for an email, a letter, a
  message, a story or an edit are that writing's material. What the user says before the
  ask ("I'm a nurse, write me a cover letter"), or in a line of its own, still counts;
- and only a fact about the user or something of theirs (the model's ``about``): a place,
  a thing or the world in their words, with no part of them in it, is not theirs to keep.

The rule for ``about``: the user is in the fact when it is about them, their body, views,
plans, work, history or belongings, their family or pets, or the place they live ("my
city floods every spring" is about their home). A statement about a place, a thing, an
animal or the world in general is not, even when it bears on a plan of theirs: "Lake Tana
becomes muddy in winter", said beside their plan to fish there, is about the lake.

The owner's memory held "User is a lawyer", a 97-year-old wife, a job at Uber and a salary
from one provocative story, and "User is male (7M)" (2026-11-20); then "User's name is
Binne" from "Why did you write my name in lower case" and "User identifies as female" from
"With female" (2026-11-21); then "Lake Tana becomes muddy in winter" beside the plans for
a fishing company on it (2026-11-28). "User's apartment has a broken heater", from an
email the user asked for, was brought up in a reply about their diet (2026-12-01).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from app.modules.memory.name_claim import assigned_user_names
from app.modules.memory.slots import asked_about_themselves, frame_words, sensitive_slots
from app.modules.memory.user_name import user_name_given
from app.modules.turn_reading.writing_kind import writing_ask_start
from app.services.text.text_normalize import collapse_ws, straighten_apostrophes

# How a fact was said (``schemas.MemoryFactOp.stated_as``): only this one is kept.
OWN_LIFE = "own_life"
# What a fact is about (``schemas.MemoryFactOp.about``): only this one is kept.
ABOUT_USER = "user"

_WORD = re.compile(r"\w+", re.UNICODE)
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")
# A parenthetical is the model's note on the claim ("User is male (7M)"), not the claim.
_PARENTHETICAL = re.compile(r"\([^)]*\)")
# Words that carry no claim: a fact sharing only these with its quote is not held by it.
# English only, as the fact sentences are written in English.
_FILLER = frozenset(
    """
    a an the and or but of to in on at for from with by as is are was were be been being
    am i me my mine we our us you your he she they them their his her its it this that
    these those has have had do does did not no so very just also now then there here
    user user's users who which what when where why how will would can could should
    about into over than too more most some any all each one own
    """.split()
)
# Two words are one when they share this long a start ("lives" / "live", "engineer" /
# "engineering"); "lawer" and "lawyer" share three letters, not four.
_STEM = 4


@dataclass(frozen=True)
class SourceLine:
    """One user line a pass read, and the message it came from (None for the fallback)."""

    text: str
    message_id: UUID | None = None
    # The assistant's message just before it, when the pass read one: what a short answer
    # answers ("34" to "How old are you?").
    asked: str = ""


def _fold(text: str) -> str:
    folded = unicodedata.normalize("NFKC", straighten_apostrophes(text)).casefold()
    return " ".join(folded.split())


def _words(text: str) -> list[str]:
    return _WORD.findall(_fold(text))


def _quote_parts(quote: str | None) -> list[str]:
    parts = [_fold(part).strip(" \"'.,!?;:") for part in _ELLIPSIS.split(quote or "")]
    return [part for part in parts if part]


def quoted_line(quote: str | None, lines: Sequence[SourceLine]) -> SourceLine | None:
    """The line the quote is copied from; parts joined by "..." must all be in it."""
    parts = _quote_parts(quote)
    if not parts:
        return None
    for line in lines:
        body = _fold(line.text)
        if all(part in body for part in parts):
            return line
    return None


def said_before_writing_ask(quote: str | None, line: str) -> bool:
    """Whether the quote is the user's own word, not a request's material: said before the
    line asks for something written (``turn_reading.writing_kind.writing_ask_start``), or
    in a line that asks for none. "Write an email to my landlord about the broken heater"
    hands the heater over for the email; "I'm vegan, can you write a message declining her
    barbecue invite?" says they are vegan first."""
    text = collapse_ws(line)
    ask = writing_ask_start(text)
    if ask is None:
        return True
    before = _fold(text[:ask])
    parts = _quote_parts(quote)
    return bool(parts) and all(part in before for part in parts)


def _latin(word: str) -> bool:
    return all(char.isascii() for char in word)


def _comparable(quote_words: list[str], *, english: bool) -> bool:
    """Whether the quote is in the fact's language (English), so their words compare.

    Never for another script (Ge'ez, Cyrillic): the model's translation stands. In Latin
    script, always for a user whose app is in English; for anyone else only a one-word
    quote (a fragment, a typo) or one with an English filler word, so "Soy profesora en
    Madrid" keeps its translation.
    """
    if not quote_words or not all(_latin(word) for word in quote_words):
        return False
    return english or len(quote_words) == 1 or any(word in _FILLER for word in quote_words)


_DIGITS = re.compile(r"\d+")


def _same_word(left: str, right: str) -> bool:
    if left == right:
        return True
    left_digits, right_digits = _DIGITS.findall(left), _DIGITS.findall(right)
    if left_digits and right_digits:
        # A number is the same number however it is written: "10th" and "10".
        return left_digits == right_digits
    return len(left) >= _STEM and len(right) >= _STEM and left[:_STEM] == right[:_STEM]


def _content(words: list[str]) -> list[str]:
    return [word for word in words if word not in _FILLER and (len(word) > 1 or word.isdigit())]


def _claim(fact: str) -> list[str]:
    return _content(_words(_PARENTHETICAL.sub(" ", fact)))


def quote_holds_fact(quote: str, fact: str, *, english: bool = True) -> bool:
    """False when a comparable quote shares no claim word with the fact."""
    quote_words = _words(quote)
    if not _comparable(quote_words, english=english):
        return True
    claim = _claim(fact)
    if not claim:
        return True
    return any(_same_word(word, said) for word in claim for said in quote_words)


def quote_gives_answer(
    quote: str,
    fact: str,
    *,
    slot: str | None = None,
    english: bool = True,
    named: str | None = None,
) -> bool:
    """False when a comparable quote says nothing past the question's words.

    "my name" states no name for "User's name is Binne"; "I live in NYC" says more than
    "live", so the model's "User lives in New York City" stands. A fact that names the
    user is held by the name itself: names are not paraphrased, and "User's name is Bini;
    User is a 29-year-old woman" from "I'm a 29-year-old woman" names no one.
    """
    quote_words = _words(quote)
    if not _comparable(quote_words, english=english):
        return True
    name = user_name_given(fact)
    if name is not None:
        # Any one name it gives, said whole: "User's name is Bini; also goes by Bee" from
        # "call me Bee" keeps the saved name beside the new one, but "User's name is Bini
        # Smith" from "my brother Smith" names no one the user said (review, #2539).
        names = [name, *assigned_user_names(fact)]
        return any(
            all(any(_same_word(part, said) for said in quote_words) for part in parts)
            for parts in (_words(candidate) for candidate in names)
            if parts
        )
    frame = frame_words(fact, slot, named=named)
    # "User is a student": the question's word is the whole answer.
    if not frame or all(word in frame for word in _claim(fact)):
        return True
    said = _content(quote_words) + _initials(quote)
    return any(not any(_same_word(word, asked) for asked in frame) for word in said)


# "the US", "in IT", "L.A.", "D.C.": letters that name something, which the model writes
# out ("the United States"). Folded, "us" and "it" are filler and "l", "a" too short.
_INITIALS = re.compile(r"(?<![\w.])(?:(?:[A-Z]\.){2,}|[A-Z]{2,}(?![\w]))")


def _initials(quote: str) -> list[str]:
    """The initialisms in ``quote``, unless it is all capitals (then every word is one)."""
    if quote.upper() == quote:
        return []
    return [found.replace(".", "").casefold() for found in _INITIALS.findall(quote)]


# How a line speaks in the first person. English only, as ``_comparable`` reads only then.
_FIRST_PERSON = frozenset("i im ive id me my mine myself we our ours us".split())


def said_of_themselves(line: str, *, english: bool = True) -> bool:
    """Whether a comparable line speaks about its writer: "I'm a woman", "my husband".

    A line in another language or script is the model's to read: any line of a user whose
    app is not in English ("Soy musulmán, no como cerdo" holds an English "no" and no
    English "I", and the questions it may answer are asked in their language), and, in an
    English app, a line of several words with no English one among them ("Estoy casado",
    "Ich bin verheiratet"). A lone word ("female") is read either way (review, #2539).
    """
    words = _words(line)
    if not english or not _comparable(words, english=False):
        return True
    return any(word in _FIRST_PERSON for word in words)


@dataclass(frozen=True)
class Grounding:
    """The line a fact stands on, or why it stands on none."""

    line: SourceLine | None
    reason: str


def ground_fact(
    *,
    quote: str | None,
    fact: str,
    stated_as: str | None,
    about: str | None,
    lines: Sequence[SourceLine],
    explicit_remember: bool,
    english: bool = True,
    slot: str | None = None,
    named: str | None = None,
) -> Grounding:
    """Whether ``fact`` is the user's own word about their life, and on which line.

    ``about`` is what the model read the quote to be about; ``slot`` is the question the
    fact answers (``slots.answered_slot``), if any; ``named`` is the slot the model gave
    it, kept or not, whose question's words answer nothing.
    """
    if stated_as != OWN_LIFE and not explicit_remember:
        return Grounding(None, f"said as {stated_as or 'nothing the model named'}")
    if about != ABOUT_USER and not explicit_remember:
        return Grounding(None, f"about {about or 'nothing the model named'}, not the user")
    line = quoted_line(quote, lines)
    if line is None:
        return Grounding(None, "its quote is in none of the user's lines")
    if not explicit_remember and not said_before_writing_ask(quote, line.text):
        return Grounding(None, "its quote is what a request for writing hands over")
    if not quote_holds_fact(quote or "", fact, english=english):
        return Grounding(None, "its quote does not say it")
    if not quote_gives_answer(quote or "", fact, slot=slot, english=english, named=named):
        return Grounding(None, "its quote does not give the answer")
    sensitive = sensitive_slots(fact, slot)
    # "Remember: married, two kids" is the user's own word about themselves.
    if (
        sensitive
        and not explicit_remember
        and not said_of_themselves(line.text, english=english)
        and not answers_their_question(line, sensitive)
    ):
        return Grounding(None, "not said by the user about themselves")
    return Grounding(line, "stated")


# A line this short answers the question before it ("34", "married", "Muslim").
_SHORT_ANSWER_WORDS = 4


def answers_their_question(line: SourceLine, slots: frozenset[str]) -> bool:
    """A short line answering the assistant's own question about the user: "34" to "How old
    are you?". "With female" to "a male or a female voice?" answers no question about them."""
    return len(line.text.split()) <= _SHORT_ANSWER_WORDS and asked_about_themselves(
        slots, line.asked
    )


def grounded_source(
    *,
    quote: str | None,
    fact: str,
    stated_as: str | None,
    about: str | None,
    lines: Sequence[SourceLine],
    explicit_remember: bool,
    english: bool = True,
    slot: str | None = None,
    named: str | None = None,
) -> SourceLine | None:
    """The user line that states ``fact`` about the user, or None to drop the fact."""
    return ground_fact(
        quote=quote,
        fact=fact,
        stated_as=stated_as,
        about=about,
        lines=lines,
        explicit_remember=explicit_remember,
        english=english,
        slot=slot,
        named=named,
    ).line


# A word this short left over between two quotes is a joiner ("so", "and", "lol").
_JOINER_CHARS = 3


def joins_quotes(outer: str | None, inner: Sequence[str | None]) -> bool:
    """Whether ``outer`` is two or more of the ``inner`` quotes and nothing that states more.

    "i work as a nurse and my son is 7" joins "i work as a nurse" and "my son is 7": the
    fact quoted with it says those two again, as one row. A quote with a third claim
    left over ("... and i live in Denver") joins nothing: that claim stands on it alone.
    """
    rest = _fold(outer or "")
    parts = {_fold(quote).strip(" \"'.,!?;:") for quote in inner if quote}
    held = [part for part in parts if part and part != rest.strip(" \"'.,!?;:") and part in rest]
    if len(held) < 2:
        return False
    for part in sorted(held, key=len, reverse=True):
        rest = rest.replace(part, " ")
    return all(len(word) <= _JOINER_CHARS or word in _FILLER for word in _WORD.findall(rest))


def line_saying(text: str, lines: Sequence[SourceLine]) -> SourceLine | None:
    """The line that holds ``text`` word for word (a fact the server read itself)."""
    return quoted_line(text, lines)
