"""The subjects a turn is solved by, each plugged in through one adapter (structure ticket ST-07).

A subject (maths, physics, chemistry) owns one ``SubjectAdapter`` in its public ``subject``
file, and ``SUBJECTS`` below names it in one entry, as ``process_bootstrap`` registers the
model's tools. The dispatcher (``services/subjects/dispatch``) asks a subject through its
adapter, never through the subject's own files. Which subject a line is belongs to the subject order
(``services/subjects/order``), the one place precedence between subjects is written: the order
of ``SUBJECTS`` decides nothing.

An adapter has what the dispatcher and chat ask of every subject:

- ``name``: the subject, one of ``SubjectName``;
- ``enabled``: whether its settings switch is on, so chat solves its lines;
- ``status_phase``: the status line its solve shows (one of chat's ``StreamStatusPhase``,
  each of which the phone has a label for);
- ``solve``: the turn's verified block for a line, the prompt note when nothing verified it,
  and whether the subject tried and declined (``SubjectAugmentation``);
- ``direct_reply``: the reply a verified block may show without a model, or None. It runs in
  the SymPy pool (its checks parse with SymPy);
- ``hints``: its prompt copy, and where chat states it (``SubjectHints``);
- ``asks``: whether a line asks something of the subject (its cue), solved or not;
- ``reads``: whether the subject reads a request out of the line (its intent);
- ``fast_lane``: the model lane its own read of a line suggests to Auto routing, for a line
  the subject order gave it and for one no subject claimed;
- ``instant_reply``: a reply the subject writes for a line with no model and no solve;
- ``warm``: what a fresh SymPy pool worker runs first, so a turn pays no imports;
- ``solve_timeouts``: the solves of the subject that ran out of time inside a block;
- ``photo``: how it reads its problem off a turn's photo (``SubjectPhoto``), or None;
- ``tool``: how the tool loop checks calls to the model tool it owns (``SubjectTool``), or
  None;
- ``figure``: the picture it draws for a question that asks to see one, from the question's
  own values (``SubjectFigure``), or None;
- ``formal``: its answers to a question its solvers did not read, worked out by the server
  from a model's setup, and the relations the question's values break (``SubjectFormal``),
  or None;
- ``graph_facts``: its reader of a question's words for the graph a reply draws (a
  particle's v(t) and s(t), ``services.stem.graph_facts``), handed to maths' plot, or None;
- ``followups``: how it reads a line that goes back to its last problem
  (``SubjectFollowups``);
- ``fence``: which verified blocks it finishes, how it holds a finished reply's fences to
  its block, and the notes, drawings and clean-up it adds (``SubjectFence``).

A subject with nothing to offer for a member answers None or False, or returns the text as it is;
a member that raises answers the same way, logged once (``services/subjects/guard``).

Money is registered beside them as a peer (``MONEY``, a ``MoneyPeer``): a loan, card or
savings question is worked before the prompt and gets its calculator card after the reply,
and a money turn has no subject solve (chat's ``turn_prep``).

A new subject is a module with its own ``subject`` adapter, its name in ``SubjectName`` (in
``services/solving``, beside the verified block every subject's solve names itself in), its
entry in ``SUBJECTS`` and its step in the subject order; chat asks it through the adapter
from there. ``tests/services/test_subject_registry.py`` holds the names to each other and
``test_subject_completeness.py`` each adapter to what chat asks of it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, TypeGuard

from app.modules.chemistry.subject import CHEMISTRY_SUBJECT

# What maths read off a photo: chat holds it for the turn and hands it back (``photo``).
from app.modules.math.schemas import MathImageExtract as MathImageExtract
from app.modules.math.subject import MATH_SUBJECT
from app.modules.math.subject import checked_equations as checked_equations
from app.modules.math.subject import equation_check_request as equation_check_request
from app.modules.math.subject import independent_calculation as independent_calculation
from app.modules.math.subject import number_line_request as number_line_request
from app.modules.money.subject import MONEY_PEER
from app.modules.physics.subject import PHYSICS_SUBJECT

# What a subject read off a photo (``photo``).
from app.services.formal.answer import FormalAnswer
from app.services.solving import PhotoReading as PhotoReading
from app.services.solving import SubjectName as SubjectName
from app.services.stem.graph_facts import GraphFactReader
from app.services.subjects.guard import GuardedMoney, GuardedSubject

if TYPE_CHECKING:
    from redis.asyncio import Redis

    from app.core.config import Settings
    from app.gateways.mcp.base import TavilyBudget
    from app.models.orm import User

    # A money turn, from its prompt to its finalize; chat holds it for the turn.
    from app.modules.money.service import MoneyTurn as MoneyTurn
    from app.services.solving import SubjectAugmentation, VerifiedSolveBlock
    from app.services.stem.rounding_rule import Precision
    from app.services.subject_hints import SubjectHints


@dataclass(frozen=True, kw_only=True)
class SubjectRequest:
    """One line a subject is asked to solve, and what the turn knows beside it."""

    # The line the subject reads: the message, its solve part, or a follow-up's problem.
    text: str
    # The line maths reads: a maths follow-up's earlier problem, otherwise ``text``.
    math_text: str
    has_image_attachment: bool = False
    # What maths read off a photo, when the turn has one.
    image_math_extract: MathImageExtract | None = None
    prior_user_messages: list[str] | None = None
    # The follow-up whose wording asks for the answer's shape ("how?", "graph it").
    response_intent_text: str | None = None
    redis: Redis | None = None


class SubjectFollowups(Protocol):
    """How a subject reads a line that goes back to its last problem."""

    def problem(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> str | None:
        """The earlier problem this line asks again about ("how?", "what about 2 moles?").

        ``blocked`` names a line maths must not replay (a physics or chemistry problem).
        """
        ...

    def continues(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> bool:
        """The line only continues the subject's last exchange: its follow-up hints apply."""
        ...

    def previous_result(self, reply: str) -> str | None:
        """The last reply as the prompt shows it to a follow-up, or None to keep it as is."""
        ...

    def continues_alone(self, line: str) -> bool:
        """The line alone continues the subject's last problem ("graph it"), no exchange read."""
        ...

    def borrows_earlier(self, line: str) -> bool:
        """The subject may solve the line from the user's earlier lines ("graph it", or a
        fragment such as "5" that continues an open equation): a gate on what the readers
        read (``chat/whole_question``) holds those lines to it too."""
        ...

    def asks_to_see(self, line: str, recent: Sequence[Any] | None = None) -> bool:
        """A cheap look, on the loop: the line asks to see what the subject's card draws,
        and, given the chat's recent lines, one of them could be the problem it draws."""
        ...

    def shown_problem(
        self, line: str, recent: Sequence[Any], referent: str | None = None, *, asked: bool = False
    ) -> str | None:
        """The problem whose card draws what the line asks to see, read in the pool.
        ``referent``: the earlier message a model read as the "it" the line asks to see
        (``chat.decision.referent_read``), when the turn read one. ``asked``: the turn's read says
        the line asks to see it, whatever its words ("can u show me a picture")."""
        ...

    def changed_problem(
        self, problem: str, changes: Sequence[tuple[str | None, str]]
    ) -> str | None:
        """``problem`` with each change ``(given, new)`` put in place: ``new`` the value a
        line changes it to ("what if it took 10 s?" is "10 s"), ``given`` which, as a model
        read it (``chat.decision.posed_read``), each found in the problem as stated. None when the
        subject cannot put every one in place exactly. Read in the pool."""
        ...

    def restates(self, problem: str, line: str) -> bool:
        """A line the subject claims states a value of a kind ``problem`` gives, with its
        unit, so it may change the problem ("take the charges as 3.0 pC and 2.0 μC"):
        the cheap structural look before a model reads which changes it makes. Read in the
        pool."""
        ...

    def states_new(self, problem: str, line: str) -> bool:
        """``line`` states a value, read with its unit, that ``problem`` does not ("20
        minutes" after "20 seconds"), never an item number ("Solve 1"). Read in the pool."""
        ...

    def takes_every_change(
        self, problem: str, rewritten: str, line: str, new: Sequence[str]
    ) -> bool:
        """The rewrite made of the ``new`` values stands for all of ``line``: no value the
        line states is left out, and the line asks nothing of its own or what the rewrite
        asks. Read in the pool."""
        ...


class SubjectFence(Protocol):
    """How a subject finishes a reply: chat's finalize passes ask it, in their order.

    ``check`` and ``draw`` take positional arguments: the SymPy pool runs them.
    """

    def owns(self, verified: VerifiedSolveBlock | None) -> bool:
        """Whether this subject finishes a reply whose turn ``verified`` stands for: a block
        of its own. Maths also finishes every reply no subject verified (None)."""
        ...

    def needs_check(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        """Whether ``check`` has anything to do, before the pool is asked."""
        ...

    def samples(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        """Whether ``check`` would run SymPy on ``text`` (maths resamples a curve too sparse
        to draw): a check the turn would run in process goes to the pool instead."""
        ...

    def check(
        self, text: str, verified: VerifiedSolveBlock | None, correct: bool, user_text: str
    ) -> str:
        """The reply's fences held to the verified block. ``correct`` adds a correction
        line when model prose states a different value; the server never corrects its own."""
        ...

    def recover(self, text: str, verified: VerifiedSolveBlock | None) -> str:
        """``check`` failed or ran out of time: the fences closed and made safe, no solver."""
        ...

    def cards(self, verified: VerifiedSolveBlock) -> tuple[str, ...]:
        """The fences the subject writes for the block's result: its answer card and its
        pictures. A question in parts keeps the fences that are one of its parts' own."""
        ...

    def drop_unverified_note(self, text: str) -> str:
        """The reply without the note that says the subject could not verify its answer
        (the note stays in the prompt). Maths' also tidies every reply's text."""
        ...

    def draws(self, text: str, settings: Settings) -> bool:
        """The reply holds fences the subject draws from its own data (``draw``)."""
        ...

    async def named(self, text: str, settings: Settings) -> dict[str, str]:
        """What those fences are labelled, each checked against the app's own data: a
        molecule's name and the structure it names (``draw`` keeps a name on its own
        structure only). Before ``draw``, off the pool: it may look a name up."""
        ...

    def draw(self, text: str, settings: Settings, named: Mapping[str, str] | None = None) -> str:
        """Those fences drawn, in the pool: a chart's formula sampled, a molecule's data."""
        ...

    def tidy(self, text: str, user_text: str, verified: VerifiedSolveBlock | None) -> str:
        """What the subject's prompt forbids and a reply still wrote, taken out."""
        ...

    def card_precision(
        self, question: str, value: float, places: int, unit: str
    ) -> Precision | None:
        """How the model's own card of ``value`` (written to ``places`` decimal places, in
        ``unit``) rounds on this subject's turn when the question asks for no precision; None
        for the one rule's (chemistry's is the data's figures)."""
        ...

    def option_holding(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> int | None:
        """The one option of a practice card asking ``question`` that says ``verified``'s
        answer where a value's numbers cannot tell (an antiderivative up to its constant, a
        balance's coefficients); ``SEVERAL_HOLD`` when several do and the subject is sure each
        is right (a factorisation's factors in two orders); or None: no option, several it
        cannot tell apart, or one the subject cannot read.
        Runs in the SymPy pool, beside chat's comparison of values (``quiz_values``)."""
        ...

    def option_workings(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> tuple[str | None, ...]:
        """What each option of a practice card asking ``question`` works out to, in words a
        graded reply may quote where a wrong pick's slip shows (a factorisation multiplied
        out); None for an option with nothing to say, () for a card the subject reads none
        of. Runs in the SymPy pool, beside ``option_holding``."""
        ...


class SubjectPhoto(Protocol):
    """How a subject reads its problem off a turn's photo."""

    async def read(
        self,
        content: str,
        *,
        image_attachments: list[tuple[str, str]],
        load_image: Callable[[str], Awaitable[tuple[str, bytes] | None]],
        settings: Settings,
        on_status: Callable[[str], Awaitable[None]] | None,
    ) -> PhotoReading:
        """What it read, and ``content`` with the line the prompt states it in.

        ``load_image`` gives a photo by its storage key as a reader should see it: upright,
        with its content type.
        """
        ...


class SubjectTool(Protocol):
    """How the tool loop checks calls to the model tool a subject owns.

    ``call_matches`` and ``asks_for_earlier_curve`` take positional arguments: the SymPy
    pool runs them.
    """

    def refuses(self, name: str, raw_args: Any, user_text: str) -> bool:
        """A call that must not run for this problem (a solve that drops its domain)."""
        ...

    def call_matches(self, raw_args: Any, user_texts: list[str]) -> str | None:
        """The user's line (``user_texts`` newest first) whose problem the call works on, or
        None: chat holds that line to what the readers read (``turn_reading.readable``)."""
        ...

    def draws_curve(self, fence: dict[str, Any] | None) -> bool:
        """The call's fence is a sampled curve, not an answer or a diagram."""
        ...

    def asks_for_earlier_curve(self, text: str) -> bool:
        """A graph ask whose own words hold no formula: its curve is from earlier in the chat."""
        ...


class SubjectFigure(Protocol):
    """The picture a subject draws for a question that asks to see one (a figure, a graph,
    a number line), from the question's own values; started beside the reply and added
    after it when the reply holds no picture of the server's."""

    async def draw(
        self, question: str, earlier: Sequence[str], settings: Settings, *, asked: bool = True
    ) -> str | None:
        """The picture's fence, or None when nothing is drawn. ``earlier``: the user's
        earlier messages, newest first, for a request to draw "it". ``asked``: the message
        asks to see a picture; otherwise only one that helps teach the question is drawn."""
        ...

    def shown(self, verified: VerifiedSolveBlock | None) -> bool:
        """The turn's verified block already draws the whole picture."""
        ...

    def whole(self, text: str) -> bool:
        """The reply already holds a picture no figure adds to (a graph, a scene)."""
        ...

    def adds_to(self, text: str, fence: str) -> bool:
        """``fence`` shows what the reply's own pictures do not."""
        ...

    def without_substitutes(self, text: str, fence: str, user_text: str = "") -> str:
        """``text`` without the pictures ``fence`` stands in for: the model's own picture of
        it drawn in characters, and a solve's plain picture of the same shape. ``user_text``:
        the user's message, whose own asks (a Mermaid flowchart) are no stand-ins."""
        ...

    def contract_for(self, question: str, asked: bool, *, graph: bool = False) -> str:
        """The prompt rule that asks the reply to describe its picture (a ```draw block)
        for ``question``, or "" for none. ``asked``: the message asks to see a picture;
        otherwise only the picture of a problem's setup is described. ``graph``: the
        picture asked is a graph, so only a graph's rule (never a scene's or a field's)."""
        ...

    async def described(
        self,
        descriptions: Sequence[str],
        texts: Sequence[str],
        reply: str,
        settings: Settings,
        facts: GraphFactReader | None = None,
        problem: str | None = None,
        asked: bool = True,
    ) -> list[str]:
        """The pictures the reply described, checked against ``texts`` (the user's last
        message first): one of each kind (a figure, a graph), each from the first
        description of its kind that holds; none when none does. ``reply``: the reply's
        text, whose working names its letters; ``facts``: the turn's subject's reader of
        the question's words (``graph_facts``); ``problem``: the earlier problem a
        follow-up points back to, whose setup a picture of it shows; ``asked``: whether the
        message asks to see a picture, without which only a problem's setup is drawn."""
        ...

    def without_drawn_substitutes(self, text: str, user_text: str = "") -> str:
        """``text``, its described pictures in it, without what stood in for them: a sketch
        in characters, a Mermaid diagram (unless ``user_text``, the user's message, asks
        for one), a function graph of a curve a drawn graph draws."""
        ...


class SubjectFormal(Protocol):
    """The subject's answer to a question its solvers did not read: a model writes it down as
    maths, the server solves it (``services.formal``): each part whose setup answer agrees
    with the server's, and the relations its values break; None with neither. ``model_alias``
    is the model that writes the question down (the subject's own lane when None); the
    answer names it (``FormalAnswer.reader``)."""

    async def answer(
        self, question: str, settings: Settings, *, model_alias: str | None = None
    ) -> FormalAnswer | None: ...

    async def second(
        self, question: str, settings: Settings, *, model_alias: str, wait: float
    ) -> FormalAnswer | None:
        """The same, read by ``model_alias``, a reader of a company neither the reply's nor
        the first reader's (``services.formal.readers``), within ``wait`` seconds; None with
        none in time. Asked only when the first reading and a worked reply disagree."""
        ...


class SubjectAdapter(Protocol):
    """One subject, as the dispatcher and chat ask it."""

    @property
    def name(self) -> SubjectName: ...

    @property
    def hints(self) -> SubjectHints: ...

    @property
    def status_phase(self) -> str: ...

    def enabled(self, settings: Settings) -> bool:
        """The subject's switch: chat solves its lines only while it is on."""
        ...

    @property
    def followups(self) -> SubjectFollowups: ...

    @property
    def fence(self) -> SubjectFence: ...

    def asks(self, text: str, *, has_image_attachment: bool = False) -> bool: ...

    def reads(self, text: str) -> bool: ...

    def asks_of(self, setup: str, question: str) -> bool:
        """The question asks something of the problem ``setup`` states, so it is read with
        it: "How long does it take to land?" after "A ball is dropped from 20 m", not "Who
        won the Arsenal game last night?"."""
        ...

    def fast_lane(self, text: str, *, tools_on: bool, claimed: bool = True) -> bool | None:
        """True keeps the line on the fast model (the verified answer needs no reasoning),
        False sends it to the strong one, None when the subject has no say. ``claimed``:
        the subject order gave the line to this subject; False asks whether the subject's
        own cues claim a line no subject did ("a pendulum's period" goes to the strong
        model)."""
        ...

    def instant_reply(self, text: str, *, prior_reply: str | None) -> str | None: ...

    def warm(self) -> None: ...

    def solve_timeouts(self) -> AbstractContextManager[list[str]]: ...

    @property
    def photo(self) -> SubjectPhoto | None: ...

    @property
    def tool(self) -> SubjectTool | None: ...

    @property
    def figure(self) -> SubjectFigure | None: ...

    @property
    def formal(self) -> SubjectFormal | None: ...

    @property
    def graph_facts(self) -> GraphFactReader | None: ...

    async def solve(self, request: SubjectRequest, settings: Settings) -> SubjectAugmentation: ...

    def direct_reply(
        self,
        verified: VerifiedSolveBlock,
        user_text: str,
        *,
        has_image_attachment: bool,
        verified_request_text: str | None,
    ) -> str | None: ...

    def answers_part(
        self, verified: VerifiedSolveBlock, asked: int
    ) -> tuple[VerifiedSolveBlock, str] | None:
        """The message asks for ``asked`` separate results (the turn's read counts them, four
        standing for four or more): when ``verified`` answers fewer, the block as answering
        part of the question and the prompt rule its reply answers the rest by, the model then
        writing around the same card (``chat.asks_turn``). None when it answers them all, or
        the subject's instant reply already answers whole questions only."""
        ...


class MoneyPeer(Protocol):
    """Money as chat asks it: worked before the prompt, carded after the reply."""

    async def prepare(
        self,
        text: str,
        settings: Settings,
        redis: Redis | None,
        *,
        user: User | None,
        location: str | None,
        earlier: Sequence[str | Sequence[str]],
        last_reply: str,
        search_budget: TavilyBudget | None = None,
    ) -> MoneyTurn | None:
        """The money turn ``text`` asks for, or None when it is not one."""
        ...

    async def prepare_standing(
        self,
        text: str,
        settings: Settings,
        redis: Redis | None,
        *,
        user: User | None,
        location: str | None,
        earlier: Sequence[str | Sequence[str]],
        last_reply: str,
        search_budget: TavilyBudget | None = None,
    ) -> MoneyTurn | None:
        """The chat's earlier loan, for a message about it that is no money request itself."""
        ...

    async def prepare_read(
        self,
        text: str,
        settings: Settings,
        redis: Redis | None,
        *,
        user: User | None,
        location: str | None,
        conversation: Sequence[tuple[str, str]],
        search_budget: TavilyBudget | None = None,
    ) -> MoneyTurn | None:
        """The money turn the chat's request makes, read by a model and held to the chat's
        words: for a turn the read calls money that no word rule read."""
        ...

    async def finish(
        self,
        turn: MoneyTurn,
        text: str,
        settings: Settings,
        *,
        english: bool,
        earlier: Sequence[str] = (),
    ) -> str:
        """The reply with the market note and the calculator card under it; ``earlier`` is
        the chat's earlier replies, whose reference note is not said again."""
        ...

    def read_requests(self, texts: Sequence[str], earlier: Sequence[str | Sequence[str]]) -> None:
        """Read in the turn's pool read the money requests ``prepare`` and
        ``prepare_standing`` will ask, so they never read the user's words on the loop."""
        ...

    def reads(self, text: str) -> bool:
        """``text`` is a money request the peer works: routing leaves it to the money card."""
        ...

    def yields_to(self, text: str, subject: str | None) -> bool:
        """``text``, read as ``subject``'s problem, is never a money request (physics,
        chemistry: a force, an efficiency or a yield is no loan), unless it names money."""
        ...

    def names_currency(self, unit: str) -> bool:
        """``unit`` is money: a currency sign ($, €, ₹) or word (dollars, USD, cents)."""
        ...

    def owns(self, value: object) -> TypeGuard[MoneyTurn]:
        """``value`` is a money turn."""
        ...


# Money, the subjects' peer, guarded like them: a money member that raises answers as a turn
# with no money in it, so a money bug never fails a turn that is not money.
MONEY: MoneyPeer = GuardedMoney(MONEY_PEER)

# The registration: one entry per subject. Which subject a line is never follows this order
# (the subject order does); chat states the subjects' fixed prompt copy in it, which the
# leak pass joins as listed (``chat.prompt.prompt_subjects``). Chat gets each one guarded: a member
# that raises answers as a subject with nothing to say (``guard``), so one subject's bug
# never fails another's turn.
SUBJECTS: tuple[SubjectAdapter, ...] = tuple(
    GuardedSubject(adapter) for adapter in (PHYSICS_SUBJECT, MATH_SUBJECT, CHEMISTRY_SUBJECT)
)

_BY_NAME: dict[str, SubjectAdapter] = {adapter.name: adapter for adapter in SUBJECTS}

# The subject that finishes a reply no subject's fence owns: maths holds every unverified
# reply's answer fences, LaTeX and charts to what it can check (chat's finalize passes).
FENCE_FALLBACK: SubjectName = "math"


def subject_adapter(name: SubjectName) -> SubjectAdapter:
    """The registered adapter of a subject."""
    return _BY_NAME[name]


def adapter_named(name: str | None) -> SubjectAdapter | None:
    """The adapter of a subject named by a string a turn carries, or None for no subject."""
    return _BY_NAME.get(name) if name is not None else None


def fence_owner(verified: VerifiedSolveBlock | None) -> SubjectAdapter:
    """The subject that finishes a reply whose turn ``verified`` stands for: the one whose
    fence owns the block (one at most), else maths."""
    for adapter in SUBJECTS:
        if adapter.fence.owns(verified):
            return adapter
    return _BY_NAME[FENCE_FALLBACK]
