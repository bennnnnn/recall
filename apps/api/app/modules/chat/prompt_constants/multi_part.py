"""The reply contract for a message that asks for more than one thing.

``turn_prep.intents`` decides what the requests are; this says how one reply answers
them all. Only a plan with two or more parts gets it: no other turn's prompt changes.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.modules.todos import TODO_CHANGE_RULE
from app.modules.turn_reading.plan import PartKind, TurnPart, TurnPlan
from app.services.stem.picture_copy import PICTURE_PLACEMENT_RULE

MULTI_PART_MARKER = "Answer every request in this message."

# What the app does with a part itself; the reply only makes room for it.
_KIND_NOTES: dict[PartKind, str] = {
    "settings": (
        "a settings change. The app adds a card under your reply that applies it when "
        "tapped: do not say it is done, and do not explain how to change it. No section."
    ),
    "image": (
        "a picture to draw. The app adds it to your reply, or a line saying it could not: "
        "do not describe it, promise it, or write a prompt for it. No section."
    ),
    "photo": (
        "a real photo. Open the reply with a ```photo fence holding a short image search "
        "for it on one line (the app swaps it for a real photo); never describe the photo. "
        "No section."
    ),
    "reminder": "a reminder or a to-do change. " + TODO_CHANGE_RULE + " No section.",
}
_NO_SECTION_KINDS: frozenset[PartKind] = frozenset({"settings", "image", "photo", "reminder"})
# The pictures a part may ask for.
_PICTURE_KINDS: frozenset[PartKind] = frozenset({"image", "photo"})
# The problem's own picture ("find the current and draw the circuit", "how far does it
# travel? Show the path."), when the turn's read calls the message a STEM question asking to
# see a graph, diagram or molecule: the app draws it, so no photo is looked up and nothing is
# painted (``chat.drawn_picture``). "Draw a cat … and also find the current" keeps its
# painting, and a photo of Marie Curie beside a molar mass its photo.
PROBLEM_PICTURE_NOTE = (
    "a picture of the problem. The app draws it from the worked answer when it can: write "
    "no fence, prompt or sketch for it, and do not describe it or promise it. No section."
)

_SECTIONS = (
    "Put each request that needs a written answer under its own `###` heading of a few "
    "words naming it, in the order asked, with no intro before the first heading, and a "
    "line `---` between two sections. Each heading is its request's title, in place of the "
    "layout note's `##` title and `###` subtitles: inside a section, its short answer and "
    "lists only. A calculation keeps its own working and its own Answer inside its section."
)
# Said of a worksheet's labelled questions.
_LABELS = (
    "These are a worksheet's questions. Open each heading with its question's own number or "
    'letter, as listed: `### 1. Speed of the car`, `### (a) Speed`. A question with parts of its own ("(a)", '
    '"(b)") answers each inside its section, under that part\'s letter. When every question is '
    "a fact answered in a line, write no headings: one numbered line per question instead."
)
PHOTO_QUESTIONS_NOTE = (
    "If the photo holds several separate questions and the user wants them answered (not "
    "translated, copied out or talked about, nor only one of them), answer "
    "them all in the page's order, each under a heading with its own number or letter and a "
    "short title: `### 1. Speed of the car`. Each section stands on its own: its own **Given**, "
    "working and answer, never one shared **Given** for the page. A question's own parts "
    '("(a)", "(b)") are answered inside its section, under their letters. A photo of one '
    "question, or of anything else, takes no such headings."
)
_ONE_ANSWER = (
    "Only one of them needs a written answer: answer it directly, with no heading or title, "
    "the layout note's short answer and lists only."
)
_RULES = (
    "Answer every request in this one reply. Give each the depth it needs: a longer or "
    "harder request must not crowd out a short one, and none may be skipped or folded "
    "into another. What the user said once (their situation, a place, a language, a "
    "level) applies to every request it fits. If one request is missing a detail that "
    "changes its answer, ask about it inside that request's section and still answer "
    "the others. Each request's length and layout are its own: a limit one sets does not "
    "apply to the others. Web results belong only to the request they answer."
)


# Said beside a verified problem whose questions the message asks without lettering them
# (``TurnPlan.one_problem``): "A rectangle has sides 3 and 4. What is the area? And what is
# the perimeter?" came back as two requests under ### headings, each with its own Given,
# where its lettered form came back as one question in parts (owner's chat, 2026-12-14).
QUESTION_IN_PARTS_NOTE = "Answer these questions about one problem as one question in parts"
# What a reply in parts never closes on: its parts named again, which says nothing.
NO_PARTS_RECAP = (
    "After the last part's answer, write no line that only names what each part found "
    '("Part (a) gives the area, part (b) the perimeter"); a closing line, if any, says '
    "something the cards do not."
)


def question_in_parts_note(questions: Sequence[str]) -> str:
    """The note naming one problem's questions as the parts of one question."""
    listed = "; ".join(
        f"({chr(ord('a') + index)}) {' '.join(words.split()).rstrip(' .;?')}"
        for index, words in enumerate(questions)
    )
    return (
        f"{QUESTION_IN_PARTS_NOTE}, lettered in this order: {listed}. One **Given** and one "
        "**Required** naming every part, then each part under a bold label with its letter and what it finds (`**(a) Area**`), its own "
        "working and its own **Answer (a)**, **Answer (b)**, …; no `###` headings and no "
        f"**Given** under a part. {NO_PARTS_RECAP}"
    )


def multi_part_contract(
    plan: TurnPlan, shapes: Sequence[Sequence[str]], *, problem_pictures: bool = False
) -> str:
    """The contract for ``plan``; ``shapes[i]`` is the layout hints request ``i`` asks for.
    ``problem_pictures``: the turn's read calls the message a STEM question asking to see a
    graph, diagram or molecule, so its picture or photo part is the problem's."""
    lines = [f"{MULTI_PART_MARKER} The {len(plan.parts)} requests:"]
    for number, part in enumerate(plan.parts, start=1):
        note = _note(part, problem_pictures=problem_pictures)
        name = part.shown_label if part.label else f"{number}."
        lines.append(f'{name} "{part.text}"' + (f": {note}" if note else ""))
    if plan.context:
        lines.append(f'Before asking they said: "{plan.context}".')
    several = len(answered_parts(plan)) > 1
    lines.append(_SECTIONS if several else _ONE_ANSWER)
    if plan.worksheet and several:
        lines.append(_LABELS)
    if plan.left_over:
        lines.append(
            f"This reply answers only the {len(plan.parts)} listed. Do not answer or mention the "
            "message's later questions: the app offers them under your reply."
        )
    lines.append(_RULES)
    if plan.of_kind(*_PICTURE_KINDS):
        lines.append(PICTURE_PLACEMENT_RULE)
    for number, hints in enumerate(shapes, start=1):
        part = plan.parts[number - 1]
        label = part.shown_label if part.label else str(number)
        lines.extend(f"For request {label} only: {hint}" for hint in hints)
    return "\n".join(lines)


def missing_answers_note(parts: Sequence[TurnPart]) -> str:
    """What the reply's model is asked when its reply left a worksheet's questions out."""
    listed = "\n".join(f'{part.shown_label} "{part.text}"' for part in parts)
    return (
        "Your reply above does not answer these questions yet:\n"
        f"{listed}\n"
        "Write the answers to these questions only, each complete, in the reply's language and "
        "laid out as the answers above are: the same kind of heading or numbered line, opening "
        "with the question's own number or letter. No word before the first or after the last. "
        "Leave out a question the reply above already answers. One that cannot be answered "
        "as written gets its heading and what is missing."
    )


def answered_parts(plan: TurnPlan) -> tuple[int, ...]:
    """Which of the plan's parts the reply answers in a section of its own."""
    return tuple(
        index for index, part in enumerate(plan.parts) if part.kind not in _NO_SECTION_KINDS
    )


def _note(part: TurnPart, *, problem_pictures: bool) -> str | None:
    """What the app does with ``part`` itself; the problem's own picture is the app's to draw."""
    if problem_pictures and part.kind in _PICTURE_KINDS:
        return PROBLEM_PICTURE_NOTE
    return _KIND_NOTES.get(part.kind)
