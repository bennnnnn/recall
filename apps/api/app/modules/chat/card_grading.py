"""An answer to a practice card graded against the server's own solve of its question; the
card's key, when nothing confirms it, as what stands unless the reply's working says otherwise.

The STEM chat (2026-12-03/04): a card keyed 5.35 m/s² for a block sliding down a 40° slope
with μk = 0.15 (5.18 is right) was answered "for the exercise i get 5.18 m/s², 9.81 x 0.5279.
thats not one of the options". Told "the right answer is 5.35 m/s²", the reply worked 5.18 out
itself, then wrote "I must follow this instruction" and graded the learner wrong (p-a#33).
Right answers were marked wrong four more times (p-a#10, #59, #78, #92; m-a#42).

So each card the message answers is solved by the checked solvers, as it was when it was shown
(``quiz_check``), for at most ``_WAIT_SECONDS``:

- the server's option is the key: the verdict is the app's, said as checked;
- the server's option is another: the answer is graded against the server's option, and the
  card's key named wrong (a lesson's retry follows the server's option too);
- the server finds no option right: the reply is told so and works the question out;
- the server has no word, or the card stands against it on its own working (the finalize
  pass keeps such a card: two readings, ``quiz_hold.judged``): the line says whether the
  answer is the option the card was keyed to, and that key stands unless the reply's own
  working of the question reaches another option or none (``KEY_STANDS``; kebede#21, #95,
  #141, 2026-12-05); a lesson's card is graded by that line too (its retry follows the key
  unless the reply's working reaches another option);
- a card with nothing to work out, on a turn the read calls everyday, has no working to
  overrule its key: it is graded by its key, as a confirmed card is (``_nothing_to_work``).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from app.modules.chat.decision.decider_read import OTHER_ANSWER
from app.modules.chat.prompt_constants.practice import quiz_verdict_note
from app.modules.chat.quiz_cards import PracticeCard, option_letter
from app.modules.chat.quiz_check import server_verdicts
from app.modules.chat.quiz_hold import judged
from app.modules.chat.quiz_values import Verdict

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)

# The longest the turn waits for the server's solves before the reply begins.
_WAIT_SECONDS = 2.0
# An option's words, cut to this many characters in a verdict.
OPTION_CHARS = 120
# An option that is a letter a learner could count to.
_LETTER_OPTION = re.compile(r"[A-Fa-f]")
# Maths in a card: a digit, a power, a sign, a dollar.
_MATHS_SIGN = re.compile(
    r"[\d$^=+*/<>%\u00b2\u00b3\u2070-\u2079\u2212\u00d7\u00f7\u221a\u03c0\u222b]"
)
# The letters a plain question shows, A to F (``lib/lesson/lessonFences.ts``).
_SHOWN_LETTERS = 6
# How a verdict line names the option the learner gave, read back by ``wrong_pick``.
ANSWER_GIVEN = "the answer given, "
# A verdict line that grades an answer says so in these words (``quiz_verdict_note`` lists
# every verdict on a "- " line).
_GRADES = "the answer given"
# A line the app graded wrong: "Exercise 4: the answer given, B (…), is wrong; the right …".
_GIVEN_WRONG = re.compile(re.escape(ANSWER_GIVEN) + r"([^\n]{1,140}?), is wrong; the right answer")


@dataclass(frozen=True)
class AnsweredCard:
    """A card the message answers, the option the read says it gives, and the server's word
    on the card (None when it has none)."""

    card: PracticeCard
    pick: str
    server: Verdict | None = None

    @property
    def checked(self) -> bool:
        """The server confirms the card's key, or the card has nothing to work out and is
        graded by it (``_nothing_to_work``)."""
        return self.server is not None and self.server.right == self.card.answer

    @property
    def keyed(self) -> PracticeCard:
        """The card keyed to the server's option, when the server names one."""
        right = self.server.right if self.server is not None else None
        if right is None or right == self.card.answer:
            return self.card
        return replace(self.card, answer=right)


def _as_card(card: PracticeCard) -> dict[str, Any]:
    return {
        "question": card.question,
        "options": list(card.options),
        "answer": card.answer,
        "code": card.code,
        "explanation": card.explanation,
    }


def _standing(card: PracticeCard, found: Verdict | None, subject: str | None) -> Verdict | None:
    """The server's word as grading takes it: none where the card stands on its own working
    against it (the server's value is never stamped over working it contradicts), and a
    card with nothing to work out keyed as it was shown (``_nothing_to_work``)."""
    if found is None:
        return Verdict(card.answer) if _nothing_to_work(card, subject) else None
    if found.right == card.answer:
        return found
    kept = judged(_as_card(card), found)
    return None if kept is not None and kept.get("answer") == card.answer else found


def _nothing_to_work(card: PracticeCard, subject: str | None) -> bool:
    """A card no working settles: on a turn the read calls everyday (no maths, physics,
    chemistry, money or code), with no code and no maths sign in its question or options.
    Its key, which its explanation was held to when it was shown (``quiz_hold``), is the
    verdict. Told that its own working could overrule a key, a reply graded the learner's
    right "B" (Pyruvate, keyed B) to "What is the end product of glycolysis that enters the
    Krebs cycle after further steps?" "Not quite", reasoning that acetyl-CoA enters the
    cycle (live chat, 2026-12-09). "Factor x² - y²" or "What is seven times eight?" is
    maths the reply may work, and keeps its key as the card's claim (review of #2965)."""
    if subject != "everyday" or card.answer is None or card.code:
        return False
    return not any(_MATHS_SIGN.search(text) for text in (card.question, *card.options))


async def answered_cards(
    answered: Sequence[tuple[PracticeCard, str]], settings: Settings, *, subject: str | None = None
) -> list[AnsweredCard]:
    """Each answered card with the server's word on it; ``subject`` is the turn's read's."""
    if not answered or not settings.quiz_check_enabled:
        # No solver runs; a card with nothing to work out still has its key (review of #2965).
        return [AnsweredCard(card, pick, _standing(card, None, subject)) for card, pick in answered]
    wait = min(settings.quiz_check_wait_seconds, _WAIT_SECONDS)
    quick = settings.model_copy(update={"quiz_check_wait_seconds": wait})
    try:
        verdicts = await server_verdicts([_as_card(card) for card, _ in answered], quick)
    except Exception as exc:  # a key is a help: with none, the card's note grades by its key
        logger.info("card grading: not solved (%s)", type(exc).__name__)
        verdicts = [None] * len(answered)
    return [
        AnsweredCard(card, pick, _standing(card, found, subject))
        for (card, pick), found in zip(answered, verdicts, strict=True)
    ]


def asks_which(answered: Sequence[AnsweredCard]) -> bool:
    """One answer the read places on several cards ("B" after three): which is it for? Not
    when they ask one question and the message names at most one option: "278.5" after two
    cards of the same patient's osmolality got "¿ejercicio 1 o 2?" back, not its grade
    (sofia#53, round-2 live chat, 2026-12-05); a "B" there is still asked about, since B is
    another value on each (review of #2877)."""
    questions = {(item.card.question, item.card.code) for item in answered}
    # The options' words, not their letters: "278.5" on two cards that both list it, at B
    # and C, is one answer (review of #2877).
    named = {_said(item) for item in answered if item.pick != OTHER_ANSWER}
    return len(answered) > 1 and (len(questions) > 1 or len(named) > 1)


def _said(item: AnsweredCard) -> str:
    """The words of the option ``item``'s pick names, or the pick when it names none."""
    index = ord(item.pick[:1].lower() or "?") - ord("a")
    options = item.card.options
    return options[index].strip().casefold() if 0 <= index < len(options) else item.pick


def graded_wrong(item: AnsweredCard) -> bool:
    """The answer picks an option, and not the right one (the server's, else the card's key)."""
    index = ord(item.pick[:1].lower() or "?") - ord("a")
    if item.pick == OTHER_ANSWER or not 0 <= index < len(item.card.options):
        return False
    if item.server is not None and item.server.right is None:
        # The server found no option right: the verdict calls this pick wrong too.
        return True
    right = item.server.right if item.server is not None else None
    right = item.card.answer if right is None else right
    return right is not None and index != right


def grading_note(
    answered: Sequence[AnsweredCard], message: str = "", recent: Sequence[Any] = ()
) -> str | None:
    """The note beside the message, its verdict on each card: the app's, or the key's claim
    beside the app's lines on what it did work out. None when no card has a line. A
    ``message`` that writes no number beyond the options it gives is an answer alone, and
    the note says so (``ANSWER_ALONE``). ``recent``: the chat before the message, oldest first;
    when its last reply set a practice problem after a worked answer, one answered wrong is
    worked again as that answer was (``WORK_AS_BEFORE``)."""
    lined = [(item, found) for item in answered if (found := verdict_line(item))]
    if not lined:
        return None
    if message and answer_alone(message, [item for item, _ in lined]):
        # A line saying what the option works out to keeps its fix: the rule against naming
        # a slip of theirs says so (review 2 of #2969).
        alone = ANSWER_ALONE_OPTION if any(SLIP_LEAD in line for _, line in lined) else ANSWER_ALONE
        lined[-1] = (lined[-1][0], f"{lined[-1][1]} {alone}")
    # The app's lines alone, a key it found wrong among them, are graded as it checked them
    # (m-a#42: "A ($7$) is wrong" beside "the keyed option is right", review of #2877).
    unsolved = any(item.server is None for item, _ in lined)
    solved = any(item.server is not None for item, _ in lined)
    verdicts = [line for _, line in lined]
    rework = _reworks(recent) and any(graded_wrong(item) for item, _ in lined)
    return quiz_verdict_note(verdicts, checked=not unsolved, solved=solved, rework=rework)


def _reworks(recent: Sequence[Any]) -> bool:
    """The last reply set a practice problem, and the reply that problem followed (the
    nearest before it that sets none) worked an answer out: a wrong pick is worked again the
    way that answer was. A plain card under an explanation ("What is the end product of
    glycolysis?") has no working to follow, though "solve 2x = 8" was worked further back
    (review of #3043)."""
    from app.modules.chat.practice_asked_for import works_an_answer
    from app.modules.chat.practice_question import sets_practice_card

    replies = [
        content
        for row in recent
        if getattr(row, "role", None) == "assistant"
        and isinstance(content := getattr(row, "content", None), str)
    ]
    if not replies or not sets_practice_card(replies[-1]):
        return False
    followed = next((text for text in reversed(replies) if not sets_practice_card(text)), None)
    return followed is not None and works_an_answer(followed)


# Beside a verdict on an answer given alone: "8.20" was told "the subtraction slipped: 41 - 6
# = 35, not 47", "9 ft" "Recheck the subtraction … not the value you took under the root",
# and "20 km" "comes from dividing by 1,000 instead of 100,000", which gives 200 (ravi#14,
# #26, #86; STEM round, 2026-12-06), beside a rule against just that (``THEIR_SLIPS_ONLY``).
# Told that this message holds no working, a reply has none of theirs to name a slip in.
ANSWER_ALONE = (
    "The message gives the answer alone, no working: say nothing of how they reached it and "
    "name no slip of theirs; a fix is the right working."
)


# The same, beside a line that says what the picked option works out to: that is the fix.
ANSWER_ALONE_OPTION = (
    "The message gives the answer alone, no working: say nothing of how they reached it; the "
    "fix is what their option works out to, as the line says."
)


def answer_alone(message: str, answered: Sequence[AnsweredCard]) -> bool:
    """The message is the options it gives and little else ("8.20", "C", "I think it's B",
    "IMA 4 effort 320 N" for "IMA = 4, effort = 320 N", "1. b 2. c"): an answer, and no
    working. Each picked option's values come out, by value ("8.2" for "$8.20"), and its
    words; a value none of the options is comes out when it is the message's one number
    ("5.18"). Any digit, bracket, operator or "=" left is working ("(x-3)(x+2) so B"), and so
    are more than a few words of its own ("A because the slope is twice the intercept")."""
    picked = [
        item.card.options[index]
        for item in answered
        if item.pick != OTHER_ANSWER
        and 0 <= (index := ord(item.pick[:1].lower() or "?") - ord("a")) < len(item.card.options)
    ]
    values = {_value(number) for option in picked for number in _NUMBER.findall(option)}
    rest = _LIST_LABEL.sub(" ", message)
    numbers = _NUMBER.findall(rest)
    if len(numbers) == 1 and len(picked) < len(answered):
        values.add(_value(numbers[0]))
    rest = _NUMBER.sub(
        lambda found: " " if _value(found.group()) in values else found.group(), rest
    )
    if _WORKING.search(rest):
        return False
    own = {word.casefold() for option in picked for word in _WORD.findall(option)}
    words = [word for word in _WORD.findall(rest) if word.casefold() not in own and len(word) > 1]
    return len(words) <= _ALONE_WORDS


# Words an answer alone may carry beside its option: "I think it's C", "B obviously".
_ALONE_WORDS = 4
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
# A number, signed: "-1", "$8.20"'s 8.20, "5.18".
_NUMBER = re.compile(r"[-\u2212]?\d+(?:[.,]\d+)?")
# What working writes and an answer alone does not: a digit, a bracket, an operator, "=".
_WORKING = re.compile(r"[\d()=+*/\u00d7\u00f7^\u221a]|(?<=\w)\s*[-\u2212]\s*(?=\w)")
# A list's label before each answer: "1. b 2. c", "1) B".
_LIST_LABEL = re.compile(r"(?:^|(?<=\s))\d{1,2}[.)](?=\s)")


def _value(number: str) -> float | None:
    try:
        return float(number.replace("\u2212", "-").replace(",", "."))
    except ValueError:
        return None


def _named(card: PracticeCard, index: int) -> str:
    """An option by its letter, counted from A, and its words: "D (4, 3, 2)". A model told the
    words alone matched the learner's "D" against the card's 0-based index and wrote "Option
    3" (kebede#36, 2026-12-05), and graded a "B" that was the keyed 2.0 "Not quite"
    (kebede#95). A lesson's card shows no letters, so the reply names one only when the
    message did (``NAMED_OPTION``). Options that are letters themselves (blood types O, AB, A,
    B), and any past F, the last a plain question shows, go by their words alone."""
    words = card.options[index][:OPTION_CHARS]
    if index >= _SHOWN_LETTERS:
        return words
    if any(_LETTER_OPTION.fullmatch(option.strip()) for option in card.options):
        return words
    return f"{option_letter(index)} ({words})"


def verdict_line(item: AnsweredCard) -> str | None:
    """One answer's grade in words the reply may repeat as they stand, or None for a card
    with no right option named. Each option goes by its letter and words, and each line says
    whose answer it grades. A key the app has not confirmed is the card's claim, and the line
    says whether the answer is that option: told only "the answer picks 4, 3, 2" beside "keyed
    to 4, 3, 2", replies graded the learner's right D "Not quite" (kebede#21, #95, #97)."""
    card, pick, server = item.card, item.pick, item.server
    if card.right is None or card.answer is None:
        return None
    name = card.label or card.question[:60]
    index = ord(pick[:1] or "?") - ord("a")
    chosen = None
    if pick != OTHER_ANSWER and 0 <= index < len(card.options):
        chosen = _named(card, index)
    key = _named(card, card.answer)
    if server is None:
        unsolved = "the app has not worked this question out"
        if chosen is None:
            return (
                f"{name}: the answer given is none of the options; the card's answer as "
                f"written is {key}, and {unsolved}."
            )
        if index == card.answer:
            return f"{name}: {ANSWER_GIVEN}{chosen}, is the card's answer as written; {unsolved}."
        return (
            f"{name}: {ANSWER_GIVEN}{chosen}, is not the card's answer as written, "
            f"{key}; {unsolved}."
        )
    if server.right is None:
        # A lesson's card graded by this line alone: the right value is the reply's own
        # working, which grades a right answer none of the options is (p-a#33; review).
        return (
            f"{name}: the app worked this question out and none of the card's options is "
            f"right, so the card's answer, {key}, is wrong; work the question out from its own "
            "numbers and grade the answer against that value."
        )
    right = _named(card, server.right)
    wrong_key = "" if server.right == card.answer else f" The card's answer, {key}, is wrong."
    if chosen is None:
        none = "the answer given is none of the options"
        return f"{name}: {none}; the right answer is {right}.{wrong_key}"
    if index == server.right:
        return f"{name}: {ANSWER_GIVEN}{chosen}, is right.{wrong_key}"
    slip = _slip(server, index, chosen)
    return (
        f"{name}: {ANSWER_GIVEN}{chosen}, is wrong; the right answer is {right}.{wrong_key}{slip}"
    )


def _slip(server: Verdict, index: int, chosen: str) -> str:
    """What a wrong pick works out to, when its subject says (``Verdict.worked``), as a fact
    about the option, never how the learner got it: the one fix names it. Told only that "D"
    was wrong, a reply said the signs inside the brackets must be opposite of (4x + 7)(x - 7),
    whose signs are (live chat, 2026-12-09)."""
    worked = server.worked[index] if 0 <= index < len(server.worked) else None
    return f" {SLIP_LEAD}{chosen} {worked}: name that as the fix." if worked else ""


# How a verdict line says what the wrong option works out to (``grading_note`` reads it).
SLIP_LEAD = "Option "


def wrong_pick(prompt_messages: Sequence[dict[str, Any]]) -> str | None:
    """The option the grading note beside the message names as the learner's and grades
    wrong, as its line names it ("B ((2x + 6)(x - 3))", or its words alone), when the note
    grades that one answer and no other; None otherwise."""
    # The note's verdicts, one a "- " line, whatever each says (review of #2964).
    verdicts = [
        line
        for message in prompt_messages
        if message.get("role") == "system" and _GRADES in str(message.get("content"))
        for line in str(message["content"]).splitlines()
        if line.startswith("- ")
    ]
    if len(verdicts) != 1 or (found := _GIVEN_WRONG.search(verdicts[0])) is None:
        return None
    return found.group(1)


def named_option(given: str, options: Sequence[str]) -> str | None:
    """The option a verdict line's ``given`` names, by its words and any letter before them
    (``_named``), or None."""
    for index, option in enumerate(options):
        words = option[:OPTION_CHARS]
        if given == words or given == f"{option_letter(index)} ({words})":
            return option
    return None
