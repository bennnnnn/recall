"""A turn's plan: the separate requests one message holds (``turn_prep.intents`` makes it).

Only data, so the prompt sections, the tool loop and turn prep can all read a plan
without importing each other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PartKind = Literal["image", "photo", "reminder", "solve", "ask"]

# Requests the server carries out itself (a picture, a photo): the
# tool loop never takes them, and the reply only makes room for them.
HANDLED_KINDS: frozenset[PartKind] = frozenset({"image", "photo"})


def shown_label(label: str) -> str:
    """A question's label as a heading opens with it: "2.", "(b)"."""
    return f"{label}." if label[:1].isdigit() else f"({label})"


@dataclass(frozen=True)
class TurnPart:
    # The user's words for this request, without the "and also" before it.
    text: str
    # Read only on a multi-part plan; a one-part plan is the whole message.
    kind: PartKind = "ask"
    # The question's own label in a worksheet ("2", "b"), which heads its answer; "" for none.
    label: str = ""

    @property
    def shown_label(self) -> str:
        return shown_label(self.label)


@dataclass(frozen=True)
class TurnPlan:
    parts: tuple[TurnPart, ...]
    # What the user said about themselves before asking ("I'm a backend dev.").
    context: str = ""
    # The problem every part asks about, when they all ask about one: "A rectangle has sides 3
    # and 4. What is the area? And what is the perimeter?" is one question in parts, solved
    # part by part and answered as one, as its lettered form is. "" for separate requests.
    setup: str = ""
    # The labels of a worksheet's questions past the most one reply answers.
    left_over: tuple[str, ...] = ()
    # The facts a worksheet's questions were given above them: a part's text opens with them
    # while they still hold for it, never after a change or for a question on something else.
    facts: str = ""

    @property
    def multi(self) -> bool:
        """Two or more parts, each solved or carried out on its own."""
        return len(self.parts) > 1

    @property
    def one_problem(self) -> bool:
        """The parts are questions about one problem: one question in parts."""
        return self.multi and bool(self.setup)

    @property
    def several_requests(self) -> bool:
        """Separate requests, each answered in a section of its own (``multi_part``)."""
        return self.multi and not self.one_problem

    @property
    def worksheet(self) -> bool:
        """The parts are a worksheet's labelled questions, each answered under its label."""
        return self.several_requests and all(part.label for part in self.parts)

    @property
    def mixed_solve(self) -> str | None:
        """The one calculation beside other requests, such as a graph plus a lesson."""
        solves = self.of_kind("solve")
        if self.multi and len(solves) == 1 and not self.worksheet:
            return solves[0].text
        return None

    def questions(self) -> tuple[str, ...]:
        """Each part's own words, without the setup it carries: the parts of one problem;
        none for separate requests."""
        if not self.one_problem:
            return ()
        return tuple(part.text.removeprefix(self.setup).strip() for part in self.parts)

    def texts(self) -> tuple[str, ...]:
        return tuple(part.text for part in self.parts)

    def of_kind(self, *kinds: PartKind) -> tuple[TurnPart, ...]:
        return tuple(part for part in self.parts if part.kind in kinds)


def single_plan(text: str) -> TurnPlan:
    """The whole message as one request: every turn before plans existed."""
    return TurnPlan((TurnPart(text),))


def solved_parts(plan: TurnPlan) -> tuple[TurnPart, ...]:
    """The plan's parts when it holds two or more and a subject solves every one: separate
    questions about one problem, or separate problems ("A car goes 100 m in 5 s; find its
    speed. A train goes 300 m in 10 s; find its speed."). A message of them is its parts'
    subject's homework even when the whole line, read as one problem, is no subject's. A
    worksheet's are those a subject solves, whatever else it asks."""
    if plan.worksheet:
        return plan.of_kind("solve")
    if plan.multi and all(part.kind == "solve" for part in plan.parts):
        return plan.parts
    return ()
