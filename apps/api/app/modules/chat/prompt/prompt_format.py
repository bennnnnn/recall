"""Which layout and writing hints a turn's system prompt gets.

The style hints are ``HINT_RULES``, evaluated in order over one ``StyleTurn``. A
subject's own hints come from that subject's public file (``prompt_subjects``).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, get_args

from app.modules.chat.answer_photo_offer import (
    NO_PHOTO_SUBJECTS,
    answer_photo_hints,
    offers_answer_photo,
)
from app.modules.chat.clarify_turn import answers_last_card, last_reply_card
from app.modules.chat.continuation_subject import (
    asks_an_example,
    effective_presentation_subject,
    is_new_problem_request,
)
from app.modules.chat.lesson.lesson_again import asked_lesson, lesson_again_hint
from app.modules.chat.prompt.prompt_rules import PromptRule, render_rules
from app.modules.chat.prompt.prompt_subjects import (
    subject_closing_hints,
    subject_presentation_hints,
)
from app.modules.chat.prompt_constants import (
    BREVITY_REQUEST_HINT,
    BROAD_SELF_ANSWER_HINT,
    CALLOUT_FORMAT_HINT,
    CAPABILITIES_FORMAT_HINT,
    CHART_FORMAT_HINT,
    CHECKLIST_FORMAT_HINT,
    CLARIFICATION_HINT,
    CLARIFY_CARD_HINT,
    COMPACT_RESPONSE_FORMAT_HINT,
    COMPARISON_FORMAT_HINT,
    CONFIRM_FOLLOW_THROUGH_HINT,
    COPY_DELIVERABLE_HINT,
    DAY_PLANNING_ANSWER_HINT,
    FORMAT_CONTRACT,
    HOWTO_FORMAT_HINT,
    LEARNING_PLAN_HINT,
    MATH_FENCE_SAFETY_HINT,
    MIXED_LENGTH_HINT,
    NEW_EXAMPLE_HINT,
    NEW_ONE_HINT,
    NEW_PROBLEM_HINT,
    NON_DRAFT_TURN_HINT,
    PERSONAL_DISCLOSURE_HINT,
    PRIVACY_HINT,
    QUIZ_FORMAT_HINT,
    QUOTE_FORMAT_HINT,
    SHORT_RESPONSE_FORMAT_HINT,
    STANDING_PREFERENCE_HINT,
    STEPS_FORMAT_HINT,
    TEACHING_HINT,
    UNIVERSAL_FORMAT_BASELINE,
    VISUALIZATION_HINTS,
    WALKTHROUGH_HINT,
    WRITING_LINE_HINT,
    code_question_hint,
    draft_followup_hint,
    is_bare_writing_line,
    learning_plan_contract,
    mermaid_format_hint,
    programming_lesson_contract,
    writing_format_hint,
)
from app.modules.chat.prompt_constants.chart import with_chart_followup
from app.modules.chat.prompt_constants.clarify import ranking_layout
from app.modules.chat.prompt_constants.conversation import CONFIRMED_HINT
from app.modules.chat.prompt_constants.format import (
    ORDINARY_FORMAT_GUIDE,
    SUBJECT_FORMAT_CONTRACT,
    WORKED_SUBJECT_BASELINE,
)
from app.modules.chat.prompt_constants.lesson_flow import lesson_turn_hint
from app.modules.chat.prompt_constants.privacy import (
    NO_INVENTED_FACTS_RULE,
    NO_SENDING_RULE,
    PRIVACY_CONTEXT_HINT,
)
from app.modules.chat.prompt_constants.visuals import (
    IMAGE_GEN_HONESTY_HINT,
    IMAGE_GEN_UNAVAILABLE_HINT,
)
from app.modules.chat.turn_prep.reading import subject_of
from app.modules.turn_reading.capabilities import is_capabilities_question
from app.modules.turn_reading.chart import chart_followup_data, is_chart_question
from app.modules.turn_reading.checklist import is_checklist_request
from app.modules.turn_reading.clarify import names_its_purpose
from app.modules.turn_reading.diagrams import asks_for_a_visual
from app.modules.turn_reading.format import (
    asks_for_steps,
    is_callout_question,
    is_howto_question,
    is_quote_question,
    is_structured_comparison_question,
)
from app.modules.turn_reading.length import ReplyLength, is_brevity_request, reply_length
from app.modules.turn_reading.personal import (
    is_personal_disclosure_turn,
    teach_me_after_a_disclosure,
)
from app.modules.turn_reading.practice import is_practice_request
from app.modules.turn_reading.routing import is_short_confirmation
from app.modules.turn_reading.teaching import (
    asks_another_lesson,
    is_learning_plan_request,
    is_standing_preference,
)
from app.modules.turn_reading.turn import teaching_of
from app.modules.turn_reading.visuals import is_image_generation_mention
from app.modules.turn_reading.walkthrough import is_walkthrough_request
from app.modules.turn_reading.writing import draft_followup
from app.modules.turn_reading.writing_kind import writing_request_kind
from app.services.solving import SubjectName
from app.services.text.draft_fences import has_draft
from app.services.time.day_planning import is_day_planning_question, is_day_reflection_question


def _layout_format_hint(query_text: str | None, *, picks: bool = False) -> str | None:
    """Turn-specific layout that must win over compact prose."""
    if not query_text or is_brevity_request(query_text):
        return None
    # A requested deliverable owns its shape. For example, "write a LinkedIn
    # post comparing X and Y" is a post—not a comparison table with a post
    # awkwardly appended afterward. Its writing-specific hint handles any
    # explicit side-by-side/table request inside the deliverable.
    if writing_request_kind(query_text) is not None:
        return None
    if is_chart_question(query_text):
        return CHART_FORMAT_HINT
    if diagram_hint := mermaid_format_hint(query_text):
        return diagram_hint
    # Pasted code with "explain this" or "why does it fail" is about that code,
    # line by line, even when it says "walk me through" or "teach me".
    if code_hint := code_question_hint(query_text):
        return code_hint
    # Explicit "teach me" intent owns the interaction shape. A topic may also
    # contain "vs" / "difference between", but the user asked for a lesson, not
    # a one-shot comparison table. Explicit visual requests above still win.
    if is_learning_plan_request(query_text):
        return LEARNING_PLAN_HINT
    if teaching_of(query_text):
        return TEACHING_HINT
    # A task ("walk me through changing a tire") is not one: it keeps how-to steps.
    if is_walkthrough_request(query_text):
        return WALKTHROUGH_HINT
    # "Quiz me on the differences between X and Y" is cards, not a table.
    if is_practice_request(query_text):
        return QUIZ_FORMAT_HINT
    if not picks and is_structured_comparison_question(query_text):
        return COMPARISON_FORMAT_HINT
    # Before how-to: "a step-by-step moving checklist" is items to tick, not steps.
    if is_checklist_request(query_text):
        return CHECKLIST_FORMAT_HINT
    if is_quote_question(query_text):
        return QUOTE_FORMAT_HINT
    if is_callout_question(query_text):
        return CALLOUT_FORMAT_HINT
    if is_howto_question(query_text):
        return HOWTO_FORMAT_HINT
    # Steps asked for in words ("step by step", "walk me through"). A plain "how do I …" is
    # the read's to call one procedure (``steps_turn``). A solver owns the shape of "solve
    # 2x + 5 = 17 step by step".
    if asks_for_steps(query_text) and subject_of(query_text) is None:
        return STEPS_FORMAT_HINT
    if ranking := ranking_layout(query_text):  # "the best countries for business": picks
        return ranking
    return None


def code_question_layout(query_text: str | None) -> str | None:
    """The pasted-code contract for this turn, or None. A length cap or a draft wins."""
    if not query_text or is_brevity_request(query_text):
        return None
    if writing_request_kind(query_text) is not None:
        return None
    return code_question_hint(query_text)


@dataclass(frozen=True)
class StyleTurn:
    """What the hint rules read about one turn, worked out once."""

    query: str  # "" when the turn has no text
    length: ReplyLength
    is_day_plan: bool
    minimal_personal_context: bool
    compact: bool
    image_generation_enabled: bool
    image_search_enabled: bool
    writing: str | None
    writing_kind: str | None
    revision_fence: str | None
    code_hint: str | None
    learning_plan: bool
    teaching: bool
    walkthrough: bool
    lesson_hint: str | None
    viz_intent: bool
    subject: str | None
    # Several requests: each one's shape is in the multi-part contract, not the turn's.
    multi: bool = False
    after_card: bool = False  # it answers the last reply's card: it never asks again
    picks: bool = False  # the card's picks: its closing "compare …" asks no table
    # "Graph it" after the user's numbers: the message that holds them, quoted in the hint.
    chart_data: str | None = None
    # Memory says they are partway through this subject: the reply asks where to pick up.
    resuming: bool = False
    # The last reply holds a send-ready draft: "Hindi" may change it (review of #2610).
    draft_in_play: bool = False
    # Rendered for ordinary chat (``ordinary_prompt``): the short layout guide in place of the
    # format packs, and no draft, clarification or maths-ink rules.
    ordinary: bool = False


def _style_turn(
    query_text: str | None,
    *,
    is_day_plan: bool,
    minimal_personal_context: bool,
    compact: bool,
    image_generation_enabled: bool,
    image_search_enabled: bool,
    lesson: int | None,
    outline_pick: bool = False,
    lesson_after_gap: bool = False,
    prior_messages: Sequence[tuple[str, str]] | None,
    multi: bool = False,
    resuming: bool = False,
) -> StyleTurn:
    query = query_text or ""
    # "make it more polite" or "asking money" goes on with the draft asked for a
    # few turns ago: the same fence, the whole draft.
    followup = None if multi else draft_followup(query_text, prior_messages)
    writing = draft_followup_hint(followup[0], drafted=followup[1]) if followup else None
    writing = writing or (None if multi else writing_format_hint(query_text))
    # Pasted code to explain or fix: its own shape, ahead of any lesson.
    code_hint = code_question_layout(query_text) if writing is None and not multi else None
    open_shape = bool(query and writing is None and code_hint is None and not multi)
    open_shape = open_shape and not is_brevity_request(query)
    # "Could you do the next lesson on loops?" while a course runs goes on with it, never a new
    # course at Lesson 1 (review of #2961).
    teaching = open_shape and teaching_of(query) and not (lesson and asks_another_lesson(query))
    learning_plan = open_shape and is_learning_plan_request(query)
    # "Help me understand recursion" is a lesson on one idea, the same shape.
    walkthrough = open_shape and not teaching and is_walkthrough_request(query)
    # A new "teach me" starts its own lesson; otherwise the last lesson goes on.
    shaped = teaching or walkthrough or learning_plan or writing or code_hint
    return StyleTurn(
        query=query,
        length=reply_length(query),
        is_day_plan=is_day_plan,
        minimal_personal_context=minimal_personal_context,
        compact=compact,
        image_generation_enabled=image_generation_enabled,
        image_search_enabled=image_search_enabled,
        writing=writing,
        writing_kind=writing_request_kind(query) if query else None,
        revision_fence=followup[0] if followup else None,
        code_hint=code_hint,
        learning_plan=learning_plan,
        teaching=teaching,
        resuming=resuming,
        walkthrough=walkthrough,
        lesson_hint=None
        if shaped
        else lesson_again_hint(lesson)
        if lesson and not lesson_after_gap and asked_lesson(query_text) == lesson
        else lesson_turn_hint(lesson, outline_pick=outline_pick, after_gap=lesson_after_gap),
        viz_intent=asks_for_a_visual(query_text),
        subject=effective_presentation_subject(query_text, prior_messages),
        multi=multi,
        after_card=last_reply_card(prior_messages) is not None,
        picks=answers_last_card(query_text, prior_messages),
        chart_data=None if multi else chart_followup_data(query, prior_messages),
        draft_in_play=has_draft(_last_reply(prior_messages)),
    )


def _last_reply(prior_messages: Sequence[tuple[str, str]] | None) -> str | None:
    """The assistant's last message before this one, when there is one."""
    return next(
        (content for role, content in reversed(prior_messages or ()) if role == "assistant"), None
    )


def _always(_turn: StyleTurn) -> bool:
    return True


def _asks(check: Callable[[str], bool]) -> Callable[[StyleTurn], bool]:
    """Applies when the turn has text and ``check`` holds for it."""
    return lambda turn: bool(turn.query) and check(turn.query)


def _hints(*hints: str) -> Callable[[StyleTurn], Sequence[str]]:
    return lambda _turn: hints


def _new_one_hint(turn: StyleTurn) -> str:
    """ "Another one": a worked example, or a problem to solve, on a maths, physics or
    chemistry turn; a new one of the kind, told whole, on any other (a joke, a riddle)."""
    if turn.subject is None:
        return NEW_ONE_HINT
    return NEW_EXAMPLE_HINT if asks_an_example(turn.query) else NEW_PROBLEM_HINT


def _present(text: str | None) -> list[str]:
    return [text] if text else []


_DAY_REFLECTION_HINT = (
    "Look back on the day with them: keep reminders, lists, and loose ends as the main focus."
)


def _day_planning(turn: StyleTurn) -> list[str]:
    if is_day_reflection_question(turn.query):
        return [DAY_PLANNING_ANSWER_HINT, _DAY_REFLECTION_HINT]
    return [DAY_PLANNING_ANSWER_HINT]


def _format_pack(turn: StyleTurn) -> list[str]:
    """The format baseline, then the one layout the turn's shape asks for."""
    if turn.ordinary:
        # An ordinary turn has no shape of its own (``_plain``): its layout, if any, is a
        # comparison, a checklist, steps, a quote, a callout or picks.
        return [ORDINARY_FORMAT_GUIDE, *_present(_layout_format_hint(turn.query, picks=turn.picks))]
    if turn.is_day_plan:
        # Day-plan used to miss math guardrails. Keep a short fence-safety
        # line so incidental `$...$` still renders; keep FORMAT_CONTRACT so
        # a day outline can use headings.
        return [UNIVERSAL_FORMAT_BASELINE, turn.writing or FORMAT_CONTRACT]
    if turn.compact:
        # Slim/casual used to still get FORMAT_CONTRACT (tips/headings/
        # tables), so a pasted phrase became a funny essay with a clipped
        # table. ChatGPT-shaped: answer first, no invented chrome.
        # Compact "plain prose" turns chart/flowchart/compare asks into a
        # joke, table, or clipped 2-node mermaid. Those turns get a fence hint.
        # Writing kinds must win the same way or "one paragraph" becomes bullets.
        layout = turn.writing or with_chart_followup(
            _layout_format_hint(turn.query), turn.chart_data
        )
        return [UNIVERSAL_FORMAT_BASELINE, layout or COMPACT_RESPONSE_FORMAT_HINT]
    if turn.writing:
        return [UNIVERSAL_FORMAT_BASELINE, turn.writing]
    viz = [VISUALIZATION_HINTS] if turn.viz_intent else []
    layout = None if turn.multi else _layout_format_hint(turn.query, picks=turn.picks)
    layout = with_chart_followup(layout, turn.chart_data)
    # Several requests may need a draft or code beside the problem: the whole contract.
    return [*_format_contract(None if turn.multi else turn.subject), *viz, *_present(layout)]


# Subjects whose reply policy states the worked layout itself, one expression per line
# included. Physics' short policy and chemistry's (only beside its solve) do not, so they
# keep the calculation layout.
_WORKED_POLICY_SUBJECTS = frozenset({"math"})
_SCHOOL_SUBJECTS = frozenset(get_args(SubjectName))


def _format_contract(subject: str | None) -> list[str]:
    """The baseline and contract: a school subject's without drafting or compare rules,
    and without the calculation layout its reply policy already states."""
    if subject in _WORKED_POLICY_SUBJECTS:
        return [WORKED_SUBJECT_BASELINE, SUBJECT_FORMAT_CONTRACT]
    if subject in _SCHOOL_SUBJECTS:
        return [UNIVERSAL_FORMAT_BASELINE, SUBJECT_FORMAT_CONTRACT]
    return [UNIVERSAL_FORMAT_BASELINE, FORMAT_CONTRACT]


def _may_ask_with_card(turn: StyleTurn) -> bool:
    """An unshaped turn (no greeting, draft, code, lesson, problem), not a card's answer, and
    not a "best X for Y" question, which says what it is for. A lesson ends on its quiz."""
    shaped = turn.compact or turn.multi or turn.writing or turn.code_hint or turn.lesson_hint
    lesson = turn.teaching or turn.walkthrough or turn.learning_plan
    lesson = lesson or turn.subject in NO_PHOTO_SUBJECTS
    answerable = turn.after_card or names_its_purpose(turn.query)
    return bool(turn.query) and not shaped and not lesson and not answerable


# Layouts ordinary chat does not take: a chart, a lesson, a walkthrough or a quiz keeps the
# full pack, whose fences and contracts it needs.
_SHAPED_LAYOUTS = frozenset(
    {CHART_FORMAT_HINT, LEARNING_PLAN_HINT, TEACHING_HINT, WALKTHROUGH_HINT, QUIZ_FORMAT_HINT}
)


def _shaped(turn: StyleTurn, *, by_subject: bool) -> bool:
    """The turn's words give it a shape of its own: a greeting, several requests, a day plan,
    a broad question about the user, a draft or an edit, code, a lesson, a plan, a lesson
    under way, a picture, a chart of earlier numbers, a course resumed or a card's answer;
    with ``by_subject``, a subject's question too. The one test ordinary chat
    (``_plain``) and the steps card (``_open_layout``) both ask."""
    return bool(
        turn.compact
        or turn.multi
        or turn.is_day_plan
        or turn.minimal_personal_context
        or turn.writing
        or turn.writing_kind
        or turn.revision_fence
        or turn.code_hint
        or turn.learning_plan
        or turn.teaching
        or turn.walkthrough
        or turn.lesson_hint
        or turn.viz_intent
        or (by_subject and turn.subject)
        or turn.chart_data
        or turn.resuming
        or turn.after_card
    )


def _plain(turn: StyleTurn) -> bool:
    """The turn's words ask for no shape of their own: no draft or edit, code, lesson, day
    plan, chart or diagram, subject, several requests, card answer or greeting. Its layout,
    if any, is one an everyday reply takes (a comparison, a checklist, steps, picks)."""
    if _shaped(turn, by_subject=True) or not turn.query or mermaid_format_hint(turn.query):
        return False
    return _layout_format_hint(turn.query, picks=turn.picks) not in _SHAPED_LAYOUTS


def _open_layout(turn: StyleTurn) -> bool:
    """The turn's words give its reply no layout of their own (``_shaped``), no length cap
    and no layout hint (a comparison, a checklist, steps asked for in words, a quote, picks).
    Its reply takes the scan layout unless the read calls it one procedure (``steps_turn``).
    A subject's question may still be one ("how do I balance a chemical equation"): a solve,
    a money card or a calculation laid out keeps its own layout there (``steps_turn``)."""
    if _shaped(turn, by_subject=False) or not turn.query or turn.length == "brief":
        return False
    if is_brevity_request(turn.query):
        return False
    return _layout_format_hint(turn.query, picks=turn.picks) is None


HINT_RULES: tuple[PromptRule[StyleTurn], ...] = (
    PromptRule(
        lambda t: not t.ordinary,
        _hints(CLARIFICATION_HINT, PRIVACY_HINT),
        name="clarify_and_privacy",
    ),
    # Ordinary chat drafts nothing and asks nothing about the user (``_plain``): what every
    # turn keeps of the privacy rules.
    PromptRule(
        lambda t: t.ordinary,
        _hints(NO_INVENTED_FACTS_RULE, NO_SENDING_RULE, PRIVACY_CONTEXT_HINT),
        name="ordinary_privacy",
    ),
    # A proofread is a writing request too; it only has no draft fence.
    PromptRule(
        lambda t: (
            bool(t.query)
            and t.writing is None
            and t.writing_kind != "edit"
            and not t.multi
            and not t.ordinary
        ),
        _hints(NON_DRAFT_TURN_HINT),
        name="non_draft_turn",
    ),
    PromptRule(
        _asks(is_short_confirmation),
        _hints(CONFIRM_FOLLOW_THROUGH_HINT, CONFIRMED_HINT),
        name="confirmation_follow_through",
    ),
    PromptRule(_asks(is_day_planning_question), _day_planning, name="day_planning"),
    PromptRule(
        lambda t: t.minimal_personal_context,
        _hints(BROAD_SELF_ANSWER_HINT),
        name="broad_self_answer",
    ),
    PromptRule(_always, _format_pack, name="format_pack"),
    # After the format pack, which every turn of a kind shares: a rule only some turns get
    # comes after it, so the cached prefix two turns share runs through the pack.
    PromptRule(_may_ask_with_card, _hints(CLARIFY_CARD_HINT), name="clarify_card"),
    PromptRule(
        lambda t: bool(t.lesson_hint), lambda t: _present(t.lesson_hint), name="lesson_hint"
    ),
    # A real photo above an answer about something to see.
    PromptRule(offers_answer_photo, answer_photo_hints, name="answer_photo"),
    PromptRule(
        _asks(is_image_generation_mention),
        lambda t: [
            IMAGE_GEN_HONESTY_HINT if t.image_generation_enabled else IMAGE_GEN_UNAVAILABLE_HINT
        ],
        name="image_generation_honesty",
    ),
    # Ordinary chat has no subject; its guide says how money and any maths are written.
    PromptRule(
        lambda t: not t.ordinary,
        lambda t: subject_presentation_hints(t.subject, short=t.compact),
        name="subject_presentation",
    ),
    # A length cap; a cap on one part and detail on another (``length.reply_length``).
    # A multi-part message scopes a cap to its request in the multi-part contract.
    PromptRule(
        lambda t: not t.multi and t.length == "brief", _hints(BREVITY_REQUEST_HINT), name="brevity"
    ),
    PromptRule(lambda t: t.length == "mixed", _hints(MIXED_LENGTH_HINT), name="mixed_length"),
    # Specialized translation/prose hints already own the shape, and the prose hint says the
    # same card rule (DRAFT_CARD_RULE) for the piece itself. A translated draft is still a
    # draft.
    # Only on a turn that may hold a draft: a message the writing reader names, a draft's
    # revision, several requests, or any message after a reply that holds a draft ("Hindi"
    # after an ```email, which names no draft itself: review of #2610). Any other turn's
    # non-draft hint says the fence in a line; the whole contract there cost ~470 tokens on
    # every maths, physics and everyday turn.
    PromptRule(
        lambda t: (
            not t.ordinary
            and (bool(t.revision_fence) or t.writing_kind not in {"translation", "prose"})
            and (bool(t.revision_fence) or t.writing_kind is not None or t.multi or t.draft_in_play)
        ),
        _hints(COPY_DELIVERABLE_HINT),
        name="copy_deliverable",
    ),
    PromptRule(
        lambda t: bool(t.query) and not t.revision_fence and is_bare_writing_line(t.query),
        _hints(WRITING_LINE_HINT),
        name="writing_line",
    ),
    # Keep requested detail last, after general layout and tutoring hints.
    PromptRule(_always, lambda t: subject_closing_hints(t.subject), name="subject_closing"),
    # After the subject policy, which forbids added examples: "one more" is a
    # request for exactly that, not for the last answer again.
    PromptRule(
        _asks(is_new_problem_request),
        lambda t: [_new_one_hint(t)],
        name="new_problem",
    ),
    # Turn-derived hard contracts come after generic format/math/copy guidance
    # so smaller models cannot treat exact day coverage or a tagged example as
    # an optional style preference.
    PromptRule(
        lambda t: t.learning_plan,
        lambda t: _present(learning_plan_contract(t.query)),
        name="learning_plan_contract",
    ),
    PromptRule(
        lambda t: t.teaching and not t.resuming,
        lambda t: _present(programming_lesson_contract(t.query)),
        name="programming_lesson_contract",
    ),
)


def _exclusive_pack(
    query_text: str | None, lesson: int | None, *, outline_pick: bool = False
) -> list[str] | None:
    """The whole hint list for a turn whose kind allows nothing else, or None."""
    if not query_text:
        return None
    if is_capabilities_question(query_text):
        # COPY_DELIVERABLE_HINT teaches ```email: a "what can you do" list then opened a
        # draft card and swallowed the rest of the reply, so this pack has no draft rules.
        return [
            PRIVACY_HINT,
            UNIVERSAL_FORMAT_BASELINE,
            CAPABILITIES_FORMAT_HINT,
            MATH_FENCE_SAFETY_HINT,
        ]
    if is_standing_preference(query_text):
        # "When teaching me, explain one concept at a time…" sets how to teach;
        # there is no topic yet. With the photo hint in the prompt the model
        # once answered "I can't see the image you're referring to".
        return [
            PRIVACY_HINT,
            NON_DRAFT_TURN_HINT,
            UNIVERSAL_FORMAT_BASELINE,
            STANDING_PREFERENCE_HINT,
            MATH_FENCE_SAFETY_HINT,
        ]
    # "my textbook is in english so lets do this in english. teach me osmolarity" asks for a
    # lesson (sofia#44, 2026-12-06): a teach-me is never a disclosure only.
    if is_personal_disclosure_turn(query_text) and not (
        lesson or outline_pick or teach_me_after_a_disclosure(query_text)
    ):
        # A first-person update is not an invitation to generate a guide. Keep
        # the contract small and decisive so the general rich-format pack
        # cannot turn "I work at Uber..." into an unsolicited career plan.
        # Mid-lesson, "I'm confused" answers the practice question instead, and
        # "I'm a beginner" after an outline picks where the lessons start.
        return [
            CLARIFICATION_HINT,
            PRIVACY_HINT,
            NON_DRAFT_TURN_HINT,
            PERSONAL_DISCLOSURE_HINT,
            UNIVERSAL_FORMAT_BASELINE,
            SHORT_RESPONSE_FORMAT_HINT,
            MATH_FENCE_SAFETY_HINT,
        ]
    return None


def _style_format_hints(
    *,
    query_text: str | None,
    is_day_plan: bool,
    minimal_personal_context: bool,
    compact: bool = False,
    image_generation_enabled: bool = True,
    image_search_enabled: bool = False,
    lesson: int | None = None,
    outline_pick: bool = False,
    lesson_after_gap: bool = False,
    prior_messages: Sequence[tuple[str, str]] | None = None,
    multi: bool = False,
    resuming: bool = False,
    ordinary: bool = False,
) -> list[str]:
    """Clarification / day-planning / response-format hints for non-quiz turns.

    ``lesson`` / ``outline_pick`` / ``lesson_after_gap``: where a lesson stands
    (``prompt_constants/lesson_flow.py``). ``compact`` is for greetings and pasted
    fragments only, not "no personal data". Ordinary questions get FORMAT_CONTRACT;
    math/viz packs are intent-gated so general knowledge does not pay ~3k tokens.
    Writing deliverables replace compact / short / FORMAT_CONTRACT so a
    paragraph ask is not also told to use bullets or a compare table.

    ``ordinary``: the hints for ordinary chat (``ordinary_prompt``) when the turn's words ask
    for no shape of their own (``_plain``); any other turn gets its hints as without it.
    """
    pack = None if multi else _exclusive_pack(query_text, lesson, outline_pick=outline_pick)
    if pack is not None:
        return pack
    turn = _style_turn(
        query_text,
        lesson=lesson,
        outline_pick=outline_pick,
        lesson_after_gap=lesson_after_gap,
        prior_messages=prior_messages,
        is_day_plan=is_day_plan,
        minimal_personal_context=minimal_personal_context,
        compact=compact,
        image_generation_enabled=image_generation_enabled,
        image_search_enabled=image_search_enabled,
        multi=multi,
        resuming=resuming,
    )
    if ordinary and _plain(turn):
        turn = replace(turn, ordinary=True)
    return render_rules(HINT_RULES, turn, table="hints")


def layout_is_open(
    *,
    query_text: str | None,
    is_day_plan: bool,
    minimal_personal_context: bool,
    compact: bool = False,
    lesson: int | None = None,
    outline_pick: bool = False,
    lesson_after_gap: bool = False,
    prior_messages: Sequence[tuple[str, str]] | None = None,
    multi: bool = False,
    resuming: bool = False,
) -> bool:
    """Whether the turn's words leave its layout open (``_open_layout``), so the read may give
    its reply the ```steps card; the same turn ``_style_format_hints`` reads."""
    if not query_text or multi or _exclusive_pack(query_text, lesson, outline_pick=outline_pick):
        return False
    turn = _style_turn(
        query_text,
        lesson=lesson,
        outline_pick=outline_pick,
        lesson_after_gap=lesson_after_gap,
        prior_messages=prior_messages,
        is_day_plan=is_day_plan,
        minimal_personal_context=minimal_personal_context,
        compact=compact,
        image_generation_enabled=False,
        image_search_enabled=False,
        multi=multi,
        resuming=resuming,
    )
    return _open_layout(turn)


def without_confirmation_hints(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The prompt without the word rules' yes hints: the turn's read says the message is no
    yes to an offer (``chat.decision.decided_turn``)."""
    hints = (CONFIRM_FOLLOW_THROUGH_HINT, CONFIRMED_HINT)
    out: list[dict[str, Any]] = []
    for message in messages:
        content = message.get("content")
        if (
            message.get("role") == "system"
            and isinstance(content, str)
            and any(hint in content for hint in hints)
        ):
            for hint in hints:
                content = content.replace(hint, "")
            message = {**message, "content": re.sub(r"\n{3,}", "\n\n", content).strip()}
        out.append(message)
    return out
