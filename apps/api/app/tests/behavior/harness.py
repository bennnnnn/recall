"""Route one battery prompt through the real turn path, offline, and say what happened.

The turn runs the way ``stream_entry`` runs it: the photo-lookup and image-generation
intercepts, the turn mode, the real prompt builder and pre-solvers, then the tool-loop
gate. Only IO is stubbed: the database, model health, the web and image
search providers, PubChem, and the model calls. The tool rounds are recorded instead of
called, so the route says whether a model would have been asked. Settings are
production's: the battery certifies what users get.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import (
    AbstractContextManager,
    ExitStack,
    asynccontextmanager,
    contextmanager,
    nullcontext,
)
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import cache
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.core import readings
from app.core.config import Settings
from app.gateways.mcp import registry as tool_registry
from app.gateways.pubchem_gateway import PubChemCompound, PubChemResult
from app.gateways.web_search_gateway import WebSearchHit
from app.models.orm import Chat, User
from app.modules import web_search as web_search_service
from app.modules.billing import can_use
from app.modules.chat import prompt_constants as pc
from app.modules.chat.decision import posed_read, referent_read
from app.modules.chat.decision.posed_read import PosedChange, PosedPick
from app.modules.chat.decision.referent_read import ContinuationPick, ReferentPick, read_referent
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.drawn_picture import app_draws, read_asks
from app.modules.chat.finalize.finalize_passes import enrich_final_content
from app.modules.chat.json_output import JSON_OUTPUT_HINT
from app.modules.chat.model_routing import choice as model_choice
from app.modules.chat.model_routing.route import last_user_turn
from app.modules.chat.prompt import prompt_memory
from app.modules.chat.prompt.prompt_context import PromptContextBlocks
from app.modules.chat.prompt_constants.clarify import CLARIFY_PICKS_HINT, CLARIFY_UNANSWERED_HINT
from app.modules.chat.prompt_constants.coding import (
    CODE_DEBUG_HINT,
    CODE_EXPLAIN_HINT,
    CODE_RUN_HINT,
)
from app.modules.chat.prompt_constants.conversation import CONFIRMED_HINT
from app.modules.chat.prompt_constants.list_reference import OPTION_PICK_MARK
from app.modules.chat.prompt_constants.multi_part import MULTI_PART_MARKER
from app.modules.chat.prompt_constants.reply_missed import REPLY_MISSED_HINT
from app.modules.chat.prompt_constants.shared_numbers import SHARED_NUMBERS_HINT
from app.modules.chat.prompt_constants.worked import RESULT_CHECK_CONTRACT, WORKED_BLOCK_CONTRACT
from app.modules.chat.prompt_constants.writing import (
    EMAIL_ASK_PURPOSE_HINT,
    EMAIL_DRAFT_HINT,
    NON_DRAFT_TURN_HINT,
    PERSONAL_RECORD_HINT,
    SOCIAL_DRAFT_HINT,
)
from app.modules.chat.response_tone import EMOJI_HINTS
from app.modules.chat.steps_turn import gives_the_steps_card
from app.modules.chat.tool_loop.reply_calls import offers_search
from app.modules.chat.transport.stream_paths import run_tool_loop_path
from app.modules.chat.turn_deps import default_deps
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep.context import (
    build_stream_prompt_context,
    stream_context_from_bundle,
)
from app.modules.chat.turn_prep.mode import classify_turn_mode
from app.modules.chat.turn_prep.reading import read_turn_message, subject_of
from app.modules.chat.turn_prep.request import TurnRequest
from app.modules.chat.turn_trace import TurnTrace, begin_turn_trace
from app.modules.images.gen_intent import stem_subject_claims
from app.modules.images.intent import PictureCandidates, image_gen_request
from app.modules.images.lookup_intent import dated_lookup_query, extract_image_lookup_query
from app.modules.math.figure.request import FigureRequest
from app.modules.math.reply_policy import GRAPH_NO_SUBSTITUTE_CLAUSE
from app.modules.math.subject import PIECED_PROBLEM_NOTE
from app.modules.money.block import (
    MONEY_HEADER,
    MONEY_RATE_MISSING,
    MONEY_RATES_MISSING,
    MONEY_REPLY_RULES,
    MONEY_STANDING_HEADER,
    MONEY_WORKED_RULES,
)
from app.modules.physics.schemas.simulation import SIMULATION_SPEC_TYPES
from app.modules.todos.reading import EMPTY_REPLY
from app.modules.turn_reading.lesson_flow import active_lesson_step
from app.modules.web_search.public_sources import Reading
from app.process_bootstrap import setup_mcp_adapters
from app.services.solving import VerifiedMathBlock, VerifiedPhysicsBlock
from app.services.stem.workout import SELF_CHECK_PROMPT_RULE
from app.services.subjects.dispatch import subject_shows_it
from app.services.subjects.registry import subject_adapter
from app.services.text.md_fence_scan import iter_fences
from app.tests.behavior.cases import Case, Expect
from app.tests.fakes import fake_session

# The user's emoji setting; the battery's user has the default, a few.
EMOJI_RULE = EMOJI_HINTS["some"]

# Name → text that marks the hint in the system prompt.
HINTS: dict[str, str] = {
    "teaching": pc.TEACHING_HINT,
    "walkthrough": pc.WALKTHROUGH_HINT,
    "learning_plan": pc.LEARNING_PLAN_HINT,
    "comparison": pc.COMPARISON_FORMAT_HINT,
    "howto": pc.HOWTO_FORMAT_HINT,
    "checklist": pc.CHECKLIST_FORMAT_HINT,
    "steps": pc.STEPS_FORMAT_HINT,
    "chart": pc.CHART_FORMAT_HINT,
    "mermaid": pc.MERMAID_FORMAT_HINT,
    "diagram": pc.DIAGRAM_KIND_HINT,
    "quiz": pc.QUIZ_FORMAT_HINT,
    "clarify": pc.CLARIFY_CARD_HINT,
    "clarify_picks": CLARIFY_PICKS_HINT,
    "clarify_unanswered": CLARIFY_UNANSWERED_HINT,
    # "Yes" to the last reply's request to confirm something: it is confirmed.
    "confirmed": CONFIRMED_HINT,
    # Any money turn; its reply rules; asking for the rate; no checked average for "rates now".
    "money": MONEY_HEADER,
    "money_reply": MONEY_REPLY_RULES,
    # A lesson's money problem, every number its own: laid out Given / Formula / Answer.
    "money_worked": MONEY_WORKED_RULES,
    # A turn about the chat's earlier loan: its figures, worked by the app.
    "money_standing": MONEY_STANDING_HEADER,
    "money_ask_rate": MONEY_RATE_MISSING,
    "money_rates": MONEY_RATES_MISSING,
    "email": EMAIL_DRAFT_HINT,
    "ask_purpose": EMAIL_ASK_PURPOSE_HINT,
    "social": SOCIAL_DRAFT_HINT,
    # A cover letter, résumé or bio: only facts the user gave or memory holds.
    "personal_record": PERSONAL_RECORD_HINT,
    # "Do not create an email, message ... fence": the turn is no draft.
    "no_draft": NON_DRAFT_TURN_HINT,
    # The draft asked for earlier, written or changed on this turn.
    "draft_revision": "Change the draft you wrote earlier",
    "draft_now": "with what this message says it should say or how to change it",
    "brevity": pc.BREVITY_REQUEST_HINT,
    "capabilities": pc.CAPABILITIES_FORMAT_HINT,
    "lightweight": pc.LIGHTWEIGHT_REPLY_HINT,
    "greeting_again": pc.REPEATED_GREETING_HINT,
    "web_search": web_search_service.WEB_SEARCH_HINT,
    "photo": pc.PHOTO_LOOKUP_HINT,
    # Where the user is, for an ask that place answers ("coffee near me").
    "near_user": web_search_service.GEO_ACTIVE_LOCATION_HINT,
    "answer_photo": pc.ANSWER_PHOTO_HINT,
    "where_is_photo": pc.WHERE_IS_PHOTO_HINT,
    # The subject is the user's own words; its fixed part marks the hint.
    "subject_photo": "what this message asks about, is something people would want to see",
    "emoji_rule": EMOJI_RULE,
    "code_explain": CODE_EXPLAIN_HINT,
    "code_debug": CODE_DEBUG_HINT,
    "code_run": CODE_RUN_HINT,
    "code_ink": pc.CODE_INK_REMINDER,
    "standing_preference": pc.STANDING_PREFERENCE_HINT,
    "personal_disclosure": pc.PERSONAL_DISCLOSURE_HINT,
    # A list of numbers that asks nothing: its highest and lowest, and no greeting.
    "shared_numbers": SHARED_NUMBERS_HINT,
    # "What?" right after a reply: say it again more simply.
    "reply_missed": REPLY_MISSED_HINT,
    # "A" under a question with lettered options: the option it picks, by its words.
    "option_pick": OPTION_PICK_MARK,
    # A personal recommendation: the known facts' tastes shape the pick.
    "advice": pc.ADVICE_PERSONALIZE_HINT,
    # A STEM reply the model works out itself checks its own answer first.
    "self_check": SELF_CHECK_PROMPT_RULE,
    # A calculation nothing verified: its parts in a ```worked block the server lays out.
    "worked": WORKED_BLOCK_CONTRACT,
    # A message that only states the student's results to check: each compared, none reworked.
    "result_check": RESULT_CHECK_CONTRACT,
    # A line that added to the open maths problem ("3", "the area"): the problem it completes.
    "pieced_problem": PIECED_PROBLEM_NOTE,
    # Maths' pack: a plot or a shape is never drawn by the model in text, SVG or a chart.
    "no_text_figure": GRAPH_NO_SUBSTITUTE_CLAUSE,
    # The general layout contract, and the compact one a greeting or fragment gets.
    "format_contract": pc.FORMAT_CONTRACT,
    "compact": pc.COMPACT_RESPONSE_FORMAT_HINT,
    # The length line: fit to the question, or the depth the message asked for.
    "fit_length": pc.STYLE_HINTS["balanced"],
    "detail": pc.STYLE_HINTS["detailed"],
    "mixed_length": pc.MIXED_LENGTH_HINT,
    "continue": pc.CONTINUE_HINT,
    "correction": pc.CORRECTION_HINT,
    "json_output": JSON_OUTPUT_HINT,
    # Two or more separate requests: every one answered, each in its own section.
    "multi_intent": MULTI_PART_MARKER,
    # "In one sentence" binds only the request that said it.
    "part1_brevity": f"For request 1 only: {pc.BREVITY_REQUEST_HINT}",
    # Memory is off, or has no record of the earlier chat the user recalls.
    "memory_off": prompt_memory.MEMORY_OFF_HINT,
    "no_past_record": prompt_memory.NO_PAST_RECORD_HINT,
    # "What do you remember about me?": a summary of everything saved.
    "broad_self": pc.BROAD_SELF_ANSWER_HINT,
    # What Recall does after the reply with a remember or correction line.
    **{f"memory_{command}": note for command, note in prompt_memory.MEMORY_COMMAND_NOTES.items()},
    # A forget is done before the reply; the harness's store is empty, so its note says
    # nothing saved matched (``prompt_memory.memory_done_note``), and a "stop mentioning my
    # job" that matched nothing says the reply leaves it out.
    "memory_forget": prompt_memory.MEMORY_FORGET_NOTHING_NOTE,
    "memory_stop_mentioning": prompt_memory.MEMORY_STOP_MENTIONING_NOTHING_NOTE,
}

USER_NAME = "Bini"
USER_TIMEZONE = "Africa/Nairobi"


@dataclass
class Route:
    """What the turn did. Mirrors ``Expect``."""

    photo: str
    image_gen: bool
    search: str
    subject: str
    solved: bool
    instant: str
    lightweight: bool
    # The model Auto picks for the case's plan.
    model: str = ""
    # How many links of the message the server opened (``tool_loop.source_request``).
    links_read: int = 0
    hints: set[str] = field(default_factory=set)
    # The ``programming_lesson`` contract is turn-specific text, not a constant.
    system_prompt: str = ""
    # What an instant (no-model) reply said, for the sweep to read.
    instant_text: str = ""
    # The verified result handed to the model when it writes the reply itself.
    verified_answer: str = ""
    verified_text: str = ""
    # A multi-part message's picture and settings card (the server's part of its reply).
    picture: bool = False
    settings_card: str = ""
    # The last reply asked with a clarify card: this reply may not ask again.
    after_card: bool = False
    # Saved memory was read for this turn, and with which scope; earlier chats searched.
    memory: bool = False
    memory_scope: str = ""
    history_rag: bool = False
    # The scenes a verified block appends under a model-written reply, as fences.
    server_pictures: str = ""
    # The picture maths drew for a question asking to see one (``Case.figure``), as a fence.
    figure: str = ""
    # The picture the turn shows: the instant reply's, or the verified block's under a
    # model-written reply (``Expect.drawn``).
    drawn: str = ""
    # What the turn decided, as production records it (``turn_trace``): the trace keeps
    # collecting while the caller runs the reply's finalize step. ``decisions.py`` reads
    # both to diff a change's decisions against main's.
    trace: TurnTrace | None = None
    context: Any = None

    def summary(self) -> str:
        parts = [f"search={self.search}"]
        if self.photo:
            parts.append(f"photo={self.photo!r}")
        if self.image_gen:
            parts.append("image_gen")
        if self.picture:
            parts.append("picture")
        if self.settings_card:
            parts.append("settings_card")
        if self.subject:
            parts.append(f"subject={self.subject}{'+solved' if self.solved else ''}")
        if self.instant:
            parts.append(f"instant={self.instant}")
        if self.lightweight:
            parts.append("lightweight")
        if self.model:
            parts.append(f"model={self.model}")
        if self.memory:
            parts.append(f"memory={self.memory_scope}")
        if self.history_rag:
            parts.append("history_rag")
        if self.hints:
            parts.append("hints=" + ",".join(sorted(self.hints)))
        return " ".join(parts)


@contextmanager
def _production_tools(settings: Settings) -> Iterator[None]:
    """The model's tools as production registers them at startup, then the registry as it was."""
    before = tool_registry.list_adapters()
    setup_mcp_adapters(settings)
    try:
        yield
    finally:
        tool_registry.clear()
        for adapter in before:
            tool_registry.register(adapter)


def battery_settings() -> Settings:
    """Every feature on, no provider keys: nothing leaves the process.

    A copy of one built per run: building ``Settings`` reads and validates every source
    (about 3 ms), which a sweep of thousands of turns paid once a turn."""
    return _battery_settings().model_copy()


@cache
def _battery_settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        mock_llm_enabled=True,
        openrouter_api_key="",
        openai_api_key="",
        tavily_api_key="",
        web_search_enabled=True,
        web_search_fallback_enabled=False,
        image_search_enabled=True,
        image_generation_enabled=True,
        math_tools_enabled=True,
        # Coverage, not speed: a busy CI machine must not turn a 0.7s solve
        # into an unanswered turn at the production 5s limit.
        stem_solve_timeout_seconds=30.0,
        # The same for the turn's one reading: a slow read is a declined question, and the
        # STEM snapshot holds every answered question by name.
        subject_read_timeout_seconds=30.0,
        # The sweeps run the SymPy pool's work inline, inside a finalize pass's step on the
        # loop; in production it runs in the pool, where the loop's budget never sees it.
        finalize_step_seconds=30.0,
        finalize_cpu_seconds=120.0,
        chemistry_enabled=True,
        mcp_tool_loop_enabled=True,
        attachments_enabled=False,
        attachment_rag_enabled=False,
        chat_history_rag_enabled=False,
        semantic_memory_enabled=False,
    )


class _Session:
    async def __aenter__(self) -> AsyncMock:
        return fake_session()

    async def __aexit__(self, *_args: object) -> None:
        return None


# The one compound a battery prompt names; every other lookup is "not found".
_PUBCHEM = {
    "caffeine": PubChemCompound(
        cid=2519,
        name="caffeine",
        smiles="CN1C=NC2=C1C(=O)N(C(=O)N2C)C",
        molecular_formula="C8H10N4O2",
        molecular_weight=194.19,
    ),
}


async def _pubchem_lookup(name: str, *_args: Any, **_kwargs: Any) -> PubChemResult:
    compound = _PUBCHEM.get(" ".join(name.split()).lower())
    return PubChemResult(compound=compound) if compound else PubChemResult(error="not found")


def offline_pubchem() -> AbstractContextManager[Any]:
    """PubChem as the battery knows it: the finalize step checks a molecule's caption name
    there too (``chemistry.caption_names``), and a sweep run from the command line has the
    network."""
    return patch("app.gateways.pubchem_gateway.lookup_by_name", _pubchem_lookup)


def _rows(case: Case) -> list[SimpleNamespace]:
    return [
        SimpleNamespace(id=uuid4(), role=role, content=text, model="free-chat")
        for role, text in case.history
    ]


def card_replies(rows: list[SimpleNamespace]) -> list[str]:
    """The case's replies that hold a practice card: the chat's own rows the turn reads."""
    return [row.content for row in rows if row.role == "assistant" and "```quiz" in row.content]


def is_picture_only(block: object) -> bool:
    """A physics block that carries a picture and no verified result."""
    return (
        isinstance(block, VerifiedPhysicsBlock)
        and block.physics_intent is None
        and block.symbolic_request is None
        and not (block.canonical_answer or block.display_answer)
    )


def _instant_kind(reply: str | None, *, solved: bool) -> str:
    if not reply:
        return ""
    if reply.lstrip().startswith("```clock"):
        return "clock"
    if reply == web_search_service.format_location_not_set_answer():
        return "location"
    if solved:
        return "solver"
    return "text"


def _hints_in(system: str, case: Case) -> set[str]:
    found = {name for name, text in HINTS.items() if text and text in system}
    contract = pc.programming_lesson_contract(case.prompt)
    if contract and contract in system:
        found.add("programming_lesson")
    # A language's code blocks asked for, by a lesson's contract or a learning plan's.
    if "HARD PROGRAMMING-LESSON" in system or "runnable ```" in system:
        found.add("programming_code")
    return found


def read_of(case: Case) -> TurnDecision | None:
    """The turn's read a case stands for: its own, a maths picture for a figure case, or
    none (no read, as with no model)."""
    if case.read is not None:
        subject, picture, *rest = case.read
        return TurnDecision.model_validate(
            {
                "live": False,
                "think": False,
                "subject": subject,
                "picture": picture,
                "steps": case.steps,
                "follow": rest[0] if rest else None,
                "shows_working": rest[1] == "yes" if len(rest) > 1 else None,
            }
        )
    if case.figure is not None:
        if _physics_figure(case) is not None:
            return TurnDecision(live=False, think=False, subject="physics", picture="diagram")
        return TurnDecision(live=False, think=False, subject="maths", picture="diagram")
    if case.steps is not None:
        return TurnDecision(
            live=False, think=False, subject="everyday", picture="none", steps=case.steps
        )
    return None


async def route_case(case: Case, settings: Settings | None = None) -> Route:
    settings = settings or battery_settings()
    trace = begin_turn_trace("new")
    # As ``stream_entry`` starts a turn: the message stripped, its readings its own (a sweep
    # run from the command line routes every entry in one context, and each read the memo the
    # entry before it left).
    readings.begin_turn()
    user = User(
        id=uuid4(),
        name=USER_NAME,
        email="bini@example.com",
        plan="pro" if case.pro else "free",
        response_tone="casual",
        emoji_use="some",
        locale=case.locale,
        timezone=USER_TIMEZONE,
        memory_enabled=case.memory_enabled,
        location=case.location,
        location_enabled=case.location is not None,
        # The phone saved its place a moment ago, as it does when the app opens.
        location_saved_at=datetime.now(UTC) if case.location else None,
    )
    chat = Chat(id=uuid4(), user_id=user.id, title=None)
    rows = _rows(case)
    text = case.prompt.strip()
    # The turn's load reads the message with the window, then picks the model from that
    # reading (``turn_load``): a model picked first read the message on the loop instead.
    await read_turn_message(text, rows, settings)
    prior_user, prior_model = last_user_turn(rows)
    model = model_choice.resolve_user_model(
        user,
        text,
        settings,
        prior_user=prior_user,
        prior_model=prior_model,
        lesson_active=active_lesson_step(rows) is not None,
    )

    # "can u show me both" after a shape answer: the intercept lets chemistry draw the
    # molecules before a photo lookup or image generation is asked.
    with _referent_pick(case, rows):
        referent = await read_referent(settings, text, rows)
    drawn = await subject_shows_it(
        settings, text, rows, referent.problem if referent is not None else None
    )
    # The words find what the message could ask of images; the turn's read decides which,
    # if either (``drawn_picture.read_asks``). A case asking for one names its read.
    decision = read_of(case)
    if decision is not None and case.read is not None and len(case.read) > 2:
        # A read that says how the line follows the chat is the turn's, kept for its prep.
        kept: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
        kept.set_result(decision)
        readings.keep_for_turn(readings.LIVE_READ, kept)
    can_paint = (
        settings.image_generation_enabled
        and can_use(user, "image_generation", settings)
        and not stem_subject_claims(text, chemistry_enabled=settings.chemistry_enabled)
    )
    candidates = PictureCandidates(
        lookup_query=extract_image_lookup_query(text) if settings.image_search_enabled else None,
        # Read with the thread, as the turn's intercept reads it ("Image" after "Dog").
        request=image_gen_request(text, rows, revisions=bool(rows)) if can_paint else None,
    )
    found = candidates.photo() if read_asks(decision, "photo") else None
    photo = dated_lookup_query(found, datetime.now(UTC).year) if found and not drawn else ""
    image_gen = bool(
        not photo
        and not drawn
        and read_asks(decision, "image")
        and candidates.picture() is not None
    )

    searched: list[Any] = []

    async def run_search(*args: Any, **_kwargs: Any) -> tuple[list[WebSearchHit], list[str]]:
        searched.append(args)
        hit = WebSearchHit(title="Result", url="https://example.com", snippet="A result.")
        return [hit], [text]

    tool_rounds = AsyncMock(side_effect=lambda **kw: (kw["messages"], None, None, []))
    # What the prompt builder asked to load: the memory scope, and earlier chats.
    loaded: dict[str, Any] = {}

    async def context_blocks(*_args: Any, **kwargs: Any) -> PromptContextBlocks:
        loaded.update(kwargs)
        return PromptContextBlocks(
            memory_block="",
            todos_section=None,
            recent_all=list(rows),
            attachment_rag_block="",
            chat=chat,
        )

    with ExitStack() as stack:

        def stub(target: str, value: Any) -> None:
            stack.enter_context(patch(target, value))

        # A link in a prompt is read from no network.
        async def read_page(url: str, *_args: Any) -> Reading:
            if case.page is None:
                return Reading(reason="The public source timed out.")
            return Reading(WebSearchHit("Page", url, case.page, provider="direct"))

        link_reads = AsyncMock(side_effect=read_page)
        stub("app.modules.web_search.public_sources.read_source", link_reads)
        stack.enter_context(_referent_pick(case, rows))
        stack.enter_context(_continuation_pick(case, rows))
        stack.enter_context(_posed_pick(case, rows))
        stub("app.modules.chat.turn_prep.instant.SessionLocal", lambda: _Session())
        stub("app.modules.chat.prompt.prompt_builder._load_context_blocks", context_blocks)
        # The chat's replies that hold a card, as the database would give them.
        stub(
            "app.modules.chat.practice_asked._chat_replies",
            AsyncMock(return_value=card_replies(rows)),
        )
        stub(
            "app.modules.conversation.messages_repository.list_recent",
            AsyncMock(return_value=list(rows)),
        )
        stub("app.modules.memory.repository.list_for_user", AsyncMock(return_value=[]))
        # A forget runs before the reply (``memory.chat_command``): its write lock
        # is not Redis's here, and the store above is empty.
        stub("app.modules.memory.locks.take_memory_write_lock", AsyncMock(return_value="sweep"))
        stub("app.modules.memory.locks.release_memory_write_lock", AsyncMock())
        # A forget that finds nothing still stamps its cut-off; no database here.
        stub("app.modules.memory.repository.note_manual_edit", AsyncMock())
        stub("app.services.model_health.enrich_models_health", AsyncMock(return_value={}))
        stub("app.modules.billing.plan.chat_fallback_models", lambda *_a, **_k: [])
        stub("app.modules.web_search.search_cache.run_cached_search", run_search)
        stub("app.gateways.web_search_gateway.search_web", AsyncMock(return_value=[]))
        stub("app.gateways.pubchem_gateway.lookup_by_name", _pubchem_lookup)
        stub("app.gateways.pubchem_gateway.lookup_iupac_name", AsyncMock(return_value=None))
        stub("app.modules.chat.tool_loop.run_tool_rounds", tool_rounds)
        stub("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False))
        stack.enter_context(_production_tools(settings))

        turn_mode = classify_turn_mode(list(rows), text)
        bundle = await build_stream_prompt_context(
            TurnRequest(
                user_id=user.id,
                chat_id=chat.id,
                content=text,
                model=model,
                client_timezone=USER_TIMEZONE,
                # The phone sends no fix while the place it saved is recent: the turn
                # reads the account's.
                client_location=None,
                client_latitude=None,
                client_longitude=None,
                user=user,
                chat=chat,
                turn_mode=turn_mode,
                recent_messages=list(rows),
            ),
            settings,
            AsyncMock(),
        )
        ctx = stream_context_from_bundle(
            bundle,
            user_id=user.id,
            chat_id=chat.id,
            model=model,
            user_message_content=text,
            reserved_tokens=100,
            user=user,
            prior_count=len(rows),
        )
        prefetch_searched = bool(searched)
        await run_tool_loop_path(
            default_deps(), AsyncMock(), settings, ctx, usage={}, on_status=None, should_cancel=None
        )

    loop_ran = tool_rounds.await_args is not None
    # The server searches only for what it works out itself (a money rate); whether
    # anything else searches is the model's call, so a turn is offered the tool or not.
    if prefetch_searched:
        search = "yes"
    elif loop_ran or offers_search(ctx.reply_tools or []):
        # The tool loop's model, or the reply's own model call, may call web_search.
        search = "ask"
    else:
        search = "no"

    # The turn's subject as its reading decided it: a message of separate problems no
    # subject reads whole takes its parts' (``turn_prep.reading``).
    subject = subject_of(text, chemistry_enabled=settings.chemistry_enabled) or ""
    verified = bundle.verified_subject
    # A free-body picture with no result behind it is drawn, not solved.
    solved = verified is not None and not is_picture_only(verified)
    # The read's steps card, beside the message as ``decided_turn`` puts it (``steps_turn``).
    steps_note = [pc.STEPS_FORMAT_HINT] if gives_the_steps_card(ctx, decision) else []
    system = "\n\n".join(
        [
            *(str(m.get("content")) for m in bundle.prompt_messages if m.get("role") == "system"),
            *steps_note,
        ]
    )
    return Route(
        photo=photo,
        image_gen=image_gen,
        search=search,
        links_read=link_reads.await_count,
        subject=subject,
        solved=solved,
        instant=_instant_kind(bundle.instant_reply, solved=solved),
        instant_text=bundle.instant_reply or "",
        lightweight=bool(bundle.lightweight),
        model=model,
        hints=_hints_in(system, case),
        system_prompt=system,
        verified_answer=(verified.display_answer or verified.canonical_answer or "")
        if verified
        else "",
        verified_text=verified.text if verified else "",
        # Painted beside the reply: a multi-part message's picture part, or a painting the
        # read asks for in words the intercept does not read (``chat.painted_ask``).
        picture=bool(
            not photo
            and not image_gen
            and read_asks(decision, "image")
            and not app_draws(decision, verified)
            and settings.image_generation_enabled
            and can_use(user, "image_generation", settings)
        ),
        settings_card=bundle.settings_card or "",
        after_card=bundle.after_card,
        memory=bool(loaded.get("load_memory")),
        memory_scope=str(loaded.get("memory_scope") or "") if loaded.get("load_memory") else "",
        history_rag=bool(loaded.get("history_rag")),
        server_pictures=_server_pictures(verified),
        figure=await _figure(case, settings, verified),
        drawn=_drawn(bundle.instant_reply, verified),
        trace=trace,
        context=ctx,
    )


def _referent_pick(case: Case, rows: list[Any]) -> AbstractContextManager[Any]:
    """The model's pick of what "it" is, as the case names it (``Case.referent``); with none
    named the read has no model, as the battery has none."""
    if case.referent is None:
        return nullcontext()
    exchanges = referent_read.chat_before(rows, case.prompt)
    _conversation, numbered = referent_read._conversation(exchanges)
    users = [exchanges[index][1] for index in numbered]
    pick = ReferentPick(message=users.index(case.referent) + 1 if case.referent else None)
    return patch.object(referent_read, "pick_referent", AsyncMock(return_value=pick))


def _continuation_pick(case: Case, rows: list[Any]) -> AbstractContextManager[Any]:
    """The model's pick of the problem "3" or "the area" continues (``Case.continues``)."""
    if case.continues is None:
        return nullcontext()
    exchanges = referent_read.chat_before(rows, case.prompt)
    _conversation, numbered = referent_read._conversation(exchanges)
    users = [exchanges[index][1] for index in numbered]
    pick = (
        ContinuationPick(kind="missing_value", message=users.index(case.continues) + 1)
        if case.continues
        else ContinuationPick(kind="answer")
    )
    return patch.object(referent_read, "pick_continuation", AsyncMock(return_value=pick))


def _posed_pick(case: Case, rows: list[Any]) -> AbstractContextManager[Any]:
    """The model's read of the problem "do it" refers to (``Case.posed``)."""
    if case.posed is None:
        return nullcontext()
    if not case.posed:
        pick = PosedPick(kind="other")
    else:
        exchanges = referent_read.chat_before(rows, case.prompt)
        plain = [text.replace("**", "") for _role, text in exchanges]
        message = next(i for i, text in enumerate(plain, start=1) if case.posed in text)
        pick = PosedPick(
            kind="change" if case.posed_changes else "solve",
            message=message,
            problem=case.posed,
            changes=[PosedChange(given=given, new=new) for given, new in case.posed_changes],
        )
    return patch.object(posed_read, "pick_posed", AsyncMock(return_value=pick))


async def _figure(case: Case, settings: Settings, verified: Any) -> str:
    """The picture maths draws for the turn as production does once the turn's read says a
    maths question asks to see one, from the read's reading the case names; "" with none."""
    earlier = [said for role, said in reversed(case.history) if role == "user"][:3]
    blocks = _physics_figure(case)
    if blocks is not None:
        return await _physics_picture(case, settings, verified, blocks, earlier)
    figure = subject_adapter("math").figure
    if case.figure is None or figure is None or figure.shown(verified):
        return ""
    reading = FigureRequest.model_validate_json(case.figure)
    with patch("app.modules.math.figure.read.read_figure", AsyncMock(return_value=reading)):
        fence = await figure.draw(case.prompt, earlier, settings) or ""
    # Finalize adds it only beside what the solve's own pictures do not show.
    cards = subject_adapter("math").fence.cards(verified) if verified is not None else ()
    return fence if fence and figure.adds_to("\n".join(cards), fence) else ""


def _physics_figure(case: Case) -> list[dict[str, Any]] | None:
    """The physics figure read's blocks a case names ({"physics": [<block>, ...]}), else
    None: a maths case's figure is maths' reading."""
    data = json.loads(case.figure) if case.figure else None
    blocks = data.get("physics") if isinstance(data, dict) else None
    return blocks if isinstance(blocks, list) else None


async def _physics_picture(
    case: Case, settings: Settings, verified: Any, blocks: list[dict[str, Any]], earlier: list[str]
) -> str:
    """The picture physics' figure read draws for a picture asked for, from the blocks the
    case names, as production does when no solve drew one."""
    figure = subject_adapter("physics").figure
    if figure is None or figure.shown(verified):
        return ""
    read = "app.modules.physics.scene_drawing.figure_read.read_physics_picture"
    with patch(read, AsyncMock(return_value=blocks)):
        return await figure.draw(case.prompt, list(reversed(earlier)), settings, asked=True) or ""


def _server_pictures(verified: Any) -> str:
    """The pictures finalize appends under a model-written reply: a physics block's scenes,
    and a maths block's graphs and shapes (a definite integral's shaded area)."""
    if verified is None:
        return ""
    specs = [verified.canonical_fence, *verified.canonical_fences]
    scenes = [
        f"```simulation\n{json.dumps(spec)}\n```"
        for spec in specs
        if isinstance(spec, dict) and spec.get("type") in SIMULATION_SPEC_TYPES
    ]
    if isinstance(verified, VerifiedMathBlock):
        cards = subject_adapter("math").fence.cards(verified)
        scenes += [card for card in cards if card.startswith(("```graph", "```geometry"))]
    return "\n\n".join(scenes)


_PICTURE_FENCES = frozenset({"geometry", "graph", "simulation"})


def _drawn(instant: str | None, verified: object) -> str:
    """The fence of the turn's picture: the instant reply's own, or else the verified
    block's, which finalize appends under the model's words; "" for none."""
    if instant:
        text = instant
    elif isinstance(verified, VerifiedMathBlock):
        text = "\n".join(subject_adapter("math").fence.cards(verified))
    elif isinstance(verified, VerifiedPhysicsBlock):
        text = "\n".join(subject_adapter("physics").fence.cards(verified))
    else:
        return ""
    return next((fence.lang for fence in iter_fences(text) if fence.lang in _PICTURE_FENCES), "")


def mismatches(expect: Expect, route: Route) -> list[str]:
    """Each way the route differs from what the case expects."""
    out: list[str] = []

    def check(name: str, want: object, got: object) -> None:
        if want is not None and want != got:
            out.append(f"{name}: expected {want!r}, got {got!r}")

    if expect.photo is not None:
        if expect.photo == "":
            check("photo", "", route.photo)
        elif expect.photo.lower() != route.photo.lower():
            out.append(f"photo: expected {expect.photo!r}, got {route.photo!r}")
    if expect.photo_not:
        words = route.photo.lower().split()
        if not route.photo:
            out.append("photo: expected a lookup, got none")
        for word in expect.photo_not:
            if word in words:
                out.append(f"photo: {route.photo!r} still says {word!r}")
    check("image_gen", expect.image_gen, route.image_gen)
    check("picture", expect.picture, route.picture)
    check("settings_card", expect.settings_card, bool(route.settings_card))
    # An intercepted turn (photo or generated image) never reaches the rest.
    if route.photo or route.image_gen:
        return out
    check("search", expect.search, route.search)
    check("subject", expect.subject, route.subject)
    check("solved", expect.solved, route.solved)
    check("instant", expect.instant, route.instant)
    check("lightweight", expect.lightweight, route.lightweight)
    check("model", expect.model, route.model)
    check("memory", expect.memory, route.memory)
    check("drawn", expect.drawn, route.drawn)
    if expect.memory_scope is not None and route.memory:
        check("memory_scope", expect.memory_scope, route.memory_scope)
    if expect.answer_photo and "answer_photo" not in route.hints:
        out.append("answer photo: the turn never offers one")
    for hint in expect.hints:
        if hint not in route.hints:
            out.append(f"hint {hint!r} missing")
    for hint in expect.no_hints:
        if hint in route.hints:
            out.append(f"hint {hint!r} present")
    return out


@asynccontextmanager
async def _no_session() -> Any:
    yield AsyncMock()


async def _no_todos(*_args: Any) -> str:
    """No saved to-dos: a read-back says so, as the live path does."""
    return EMPTY_REPLY


async def saved_reply(route: Route, settings: Settings | None = None) -> str:
    """The route's instant reply as the turn saves it: through the real finalize passes
    (a subject's fence check among them), with no to-do write. The trace keeps the passes
    that changed it."""
    deps = replace(
        default_deps(),
        session_factory=_no_session,
        users=SimpleNamespace(get_by_id=AsyncMock(return_value=None)),
        todos=SimpleNamespace(
            read_back=AsyncMock(side_effect=_no_todos),
        ),
    )
    with offline_pubchem():
        return await enrich_final_content(
            deps,
            settings or battery_settings(),
            route.context,
            assistant_text=route.instant_text,
            usage={},
            outcome=TurnOutcome(),
            was_cancelled=False,
            should_cancel=None,
        )
