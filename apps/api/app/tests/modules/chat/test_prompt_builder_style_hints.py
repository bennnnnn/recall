"""_style_format_hints: which layout, length and safety hints a turn gets.

BUG FIX regression: the short path used to append only SHORT_RESPONSE_FORMAT_HINT,
skipping MATH_SOLVER_HINT and the math half of INTENT_FORMAT_HINT entirely, so a short
maths turn got no guardrail against raw ```latex/```tex/```copy fences. The compact path
(greetings, fragments) is that short path now; there is no account-wide length setting.
"""

from __future__ import annotations

import pytest

from app.modules.chat.prompt.prompt_format import _style_format_hints
from app.modules.chat.prompt_constants import MATH_FENCE_SAFETY_HINT, UNIVERSAL_FORMAT_BASELINE
from app.modules.chat.prompt_constants.format import NAME_LINK_RULE, PAINFUL_NEWS_RULE
from app.modules.math.reply_policy import MATH_TUTORING_HINT, SHORT_MATH_SAFETY_HINT


def _hints(*, compact: bool = False) -> list[str]:
    return _style_format_hints(
        query_text="Solve 2x + 3 = 7",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=compact,
    )


def _day_plan_hints() -> list[str]:
    return _style_format_hints(
        query_text="plan my day",
        is_day_plan=True,
        minimal_personal_context=False,
    )


def test_day_plan_keeps_math_safety_guardrails():
    """BUG FIX (MATH-BE-033): day-plan turns used to get only
    FORMAT_CONTRACT, so a math question that landed in day-plan mode
    lost every guardrail against raw ```latex/```copy fences. The compact
    math safety hint now ships on day-plan turns too."""
    parts = _day_plan_hints()
    assert MATH_FENCE_SAFETY_HINT in parts
    joined = "\n".join(parts)
    assert "Do NOT emit ```answer" in joined
    assert "```latex" in joined


def test_compact_math_turn_still_includes_math_safety_guardrails():
    parts = _hints(compact=True)
    assert SHORT_MATH_SAFETY_HINT in parts
    joined = "\n".join(parts)
    assert "Do NOT emit ```answer" in joined
    assert "```latex" in joined


def test_compact_math_query_gets_step_hints_not_just_safety():
    from app.modules.math.reply_policy import (
        MATH_INTENT_HINT,
        MATH_SHORT_RESPONSE_HINT,
        MATH_SOLVER_HINT,
        MATH_TUTORING_HINT,
    )

    parts = _hints(compact=True)
    assert MATH_INTENT_HINT not in parts
    assert MATH_SOLVER_HINT not in parts
    assert MATH_TUTORING_HINT not in parts
    assert SHORT_MATH_SAFETY_HINT in parts
    assert MATH_SHORT_RESPONSE_HINT in parts
    assert "honor the user's brevity preference" in MATH_SHORT_RESPONSE_HINT
    assert "for steps, explanation, or a proof" in MATH_SHORT_RESPONSE_HINT
    assert "give a focused hint" in MATH_SHORT_RESPONSE_HINT


def test_a_message_with_a_maths_part_and_another_request_keeps_the_whole_contract():
    """A turn read as maths whose plan holds another request too (a short email to the
    teacher): that request needs the writing and table rules the subject contract leaves
    out, so a multi-part turn takes the whole contract."""
    from app.modules.chat.prompt_constants import FORMAT_CONTRACT
    from app.modules.chat.prompt_constants.format import SUBJECT_FORMAT_CONTRACT

    def parts(multi: bool) -> list[str]:
        return _style_format_hints(
            query_text="Solve 2x + 3 = 7",
            is_day_plan=False,
            minimal_personal_context=False,
            multi=multi,
        )

    assert SUBJECT_FORMAT_CONTRACT in parts(False)
    assert FORMAT_CONTRACT in parts(True)
    assert SUBJECT_FORMAT_CONTRACT not in parts(True)


def test_rich_turn_injects_universal_format_baseline():
    from app.modules.chat.prompt_constants import UNIVERSAL_FORMAT_BASELINE

    parts = _style_format_hints(
        query_text="what are the main causes of inflation",
        is_day_plan=False,
        minimal_personal_context=False,
    )
    assert UNIVERSAL_FORMAT_BASELINE in parts
    assert NAME_LINK_RULE in "\n".join(parts)


def test_a_maths_turn_takes_the_subject_baseline_and_contract():
    """Its reply policy states the worked layout, and it drafts, codes and compares nothing:
    no calculation layout, writing, code or product-compare rules beside it."""
    from app.modules.chat.prompt_constants import FORMAT_CONTRACT, UNIVERSAL_FORMAT_BASELINE
    from app.modules.chat.prompt_constants.format import (
        CALCULATION_INK_RULE,
        CALCULATION_LAYOUT_CONTRACT,
        SUBJECT_FORMAT_CONTRACT,
        WORKED_SUBJECT_BASELINE,
    )

    parts = _hints()
    assert WORKED_SUBJECT_BASELINE in parts and SUBJECT_FORMAT_CONTRACT in parts
    joined = "\n".join(parts)
    assert UNIVERSAL_FORMAT_BASELINE not in parts and FORMAT_CONTRACT not in parts
    assert CALCULATION_LAYOUT_CONTRACT not in joined
    assert CALCULATION_INK_RULE in joined and NAME_LINK_RULE in joined


def test_only_maths_pack_says_a_shape_is_never_drawn_in_text():
    """ "I asked for the triangle" got a triangle of slashes (2026-11-09); every turn's rule
    then fought an SVG logo, a CSS circle and a star-triangle exercise (a local review,
    2026-11-10). The line is maths' pack's, where a figure is at stake."""
    from app.modules.chat.prompt_constants import MATH_FENCE_SAFETY_HINT
    from app.modules.math.reply_policy import (
        GRAPH_NO_SUBSTITUTE_CLAUSE,
        MATH_INTENT_HINT,
        MATH_SOLVER_HINT,
        SHORT_MATH_SAFETY_HINT,
        math_prompt_hints,
    )

    assert GRAPH_NO_SUBSTITUTE_CLAUSE not in MATH_FENCE_SAFETY_HINT
    # Once in each pack: the full pack's intent hint (its solver hint, always beside it, does
    # not say it again) and the short pack.
    full = "\n".join(math_prompt_hints(short=False))
    assert full.count(GRAPH_NO_SUBSTITUTE_CLAUSE) == 1
    assert GRAPH_NO_SUBSTITUTE_CLAUSE in MATH_INTENT_HINT
    assert GRAPH_NO_SUBSTITUTE_CLAUSE not in MATH_SOLVER_HINT
    assert GRAPH_NO_SUBSTITUTE_CLAUSE in SHORT_MATH_SAFETY_HINT


def test_closed_form_math_prompt_is_instance_first_not_a_lecture():
    """4! used to get 'start with n! definition + numbered steps + You can check'
    plus a fun-fact callout. Prompt now matches a one-line identity."""
    from app.modules.math.reply_policy import MATH_INTENT_HINT, SHORT_MATH_SAFETY_HINT

    assert "Closed-form" in SHORT_MATH_SAFETY_HINT
    from app.modules.math.reply_policy import GRAPH_NO_SUBSTITUTE_CLAUSE

    assert GRAPH_NO_SUBSTITUTE_CLAUSE in SHORT_MATH_SAFETY_HINT
    assert "$3 + 0 = 3$" in MATH_INTENT_HINT
    assert "$4! = 4 \\times 3 \\times 2 \\times 1 = 24$" in MATH_INTENT_HINT
    assert "no general" in MATH_INTENT_HINT
    assert "Never mention SymPy" in MATH_INTENT_HINT
    assert "You can check" not in MATH_INTENT_HINT
    assert "markdown checkbox" in MATH_INTENT_HINT
    # Old tutor shape must not return.
    assert "3! begins with" not in MATH_INTENT_HINT
    assert "Do not jump straight to the instance" not in MATH_INTENT_HINT


def test_funny_tone_does_not_pad_one_line_arithmetic() -> None:
    from app.modules.chat.response_tone import TONE_HINTS

    funny = TONE_HINTS["funny"]
    assert "3+0" in funny
    assert "one line" in funny
    assert "```tip" not in funny
    assert "occasional emoji" not in funny


# The emoji setting alone decides emoji; a tone that named them contradicted it.
def test_no_tone_speaks_about_emoji() -> None:
    from app.modules.chat.response_tone import TONE_HINTS

    for tone, hint in TONE_HINTS.items():
        assert "emoji" not in hint.lower(), tone


@pytest.mark.parametrize(
    ("level", "says"),
    [
        ("off", "Emoji: none."),
        ("some", "Emoji: a few"),
        ("more", "Emoji: plenty"),
        (None, "Emoji: a few"),
        ("unknown", "Emoji: a few"),
    ],
)
def test_the_emoji_setting_picks_one_line(level: str | None, says: str) -> None:
    from app.modules.chat.response_tone import emoji_hint

    assert emoji_hint(level).startswith(says)


# "A few" put 🌊 in the opening line too, and looked like "Lots".
def test_a_few_emoji_mark_only_headings_and_labels() -> None:
    from app.modules.chat.response_tone import emoji_hint

    some, more = emoji_hint("some"), emoji_hint("more")
    assert "none in a sentence, an opening line or a closing question" in some  # safety phrase
    assert "a short friendly line may carry one" in more  # safety phrase


@pytest.mark.parametrize("level", ["some", "more"])
def test_emoji_stay_out_of_what_is_read_exactly(level: str) -> None:
    from app.modules.chat.response_tone import emoji_hint

    hint = emoji_hint(level)
    for place in ("maths", "code", "fenced card", "worked maths", "draft", "painful"):
        assert place in hint, (level, place)


@pytest.mark.parametrize("level", ["off", "some", "more"])
def test_every_turn_carries_the_users_emoji_setting(level: str) -> None:
    from types import SimpleNamespace
    from typing import cast

    from app.modules.chat.prompt.prompt_sections import STABLE_SECTIONS, PromptTurn
    from app.modules.chat.response_tone import emoji_hint

    user = SimpleNamespace(
        response_tone="casual", emoji_use=level, custom_instructions=None, locale="en"
    )
    turn = cast("PromptTurn", SimpleNamespace(user=user))
    texts = [text for section in STABLE_SECTIONS[:2] for text in section.render(turn)]
    assert emoji_hint(level) in texts


# "Lead with the answer" and the tips list must not turn "I just got laid off" into a listicle.
@pytest.mark.parametrize(
    "query", ["I just got laid off and I'm freaking out", "my dog died this morning"]
)
def test_a_painful_message_is_acknowledged_before_the_help(query: str) -> None:
    hints = _style_format_hints(query_text=query, is_day_plan=False, minimal_personal_context=False)
    assert UNIVERSAL_FORMAT_BASELINE in hints
    assert PAINFUL_NEWS_RULE in UNIVERSAL_FORMAT_BASELINE


def test_rich_math_turn_keeps_full_math_solver_hint():
    parts = _hints()
    joined = "\n".join(parts)
    # Solve 2x+3=7 is math intent — full solver pack, not the compact safety blob.
    assert "Math diagrams and plots" in joined
    assert SHORT_MATH_SAFETY_HINT not in parts


def test_rich_math_turn_includes_math_tutoring_hint():
    """BUG FIX (MATH-E2E-004): the model used to just re-ask or hand over the
    answer when a user gave a wrong math answer. The tutoring hint now tells
    it to point to the wrong step and give a small hint first."""
    parts = _hints()
    joined = "\n".join(parts)
    assert MATH_TUTORING_HINT in joined
    assert "wrong" in joined.lower()


def test_slim_casual_turn_uses_compact_math_safety_not_viz_pack():
    """Help-me-think / slim chat must not dump the format+viz+solver bible."""
    from app.modules.chat.prompt_constants import FORMAT_CONTRACT, VISUALIZATION_HINTS
    from app.modules.math.reply_policy import MATH_SOLVER_HINT

    parts = _style_format_hints(
        query_text="I want to talk something through — ask me a good opening question.",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert MATH_FENCE_SAFETY_HINT in parts
    assert FORMAT_CONTRACT not in parts
    assert MATH_SOLVER_HINT not in parts
    assert VISUALIZATION_HINTS not in parts
    joined = "\n".join(parts)
    assert "Do NOT emit ```answer" in joined
    assert "Math diagrams and plots" not in joined


def test_compact_image_turn_gets_honesty_hint_not_viz_pack():
    from app.modules.chat.prompt_constants import (
        FORMAT_CONTRACT,
        IMAGE_GEN_HONESTY_HINT,
        VISUALIZATION_HINTS,
    )

    parts = _style_format_hints(
        query_text="Image",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert IMAGE_GEN_HONESTY_HINT in parts
    assert VISUALIZATION_HINTS not in parts
    assert FORMAT_CONTRACT not in parts
    joined = "\n".join(parts)
    assert "Never send the user to DALL-E" in joined  # safety phrase
    assert "Never say Raylem cannot create or generate images" in joined  # safety phrase
    assert "do not tell them to send the same image request again" in joined


def test_compact_image_turn_when_generation_disabled_does_not_ask_to_retry():
    from app.modules.chat.prompt_constants import (
        IMAGE_GEN_HONESTY_HINT,
        IMAGE_GEN_UNAVAILABLE_HINT,
    )

    parts = _style_format_hints(
        query_text="generate an image of a dog",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
        image_generation_enabled=False,
    )
    assert IMAGE_GEN_UNAVAILABLE_HINT in parts
    assert IMAGE_GEN_HONESTY_HINT not in parts
    joined = "\n".join(parts)
    assert IMAGE_GEN_UNAVAILABLE_HINT in joined
    assert IMAGE_GEN_UNAVAILABLE_HINT in joined


def test_rich_turn_injects_format_contract_once_and_keeps_math():
    from app.modules.chat.prompt_constants import COMPARISON_FORMAT_HINT
    from app.modules.chat.prompt_constants.format import SUBJECT_FORMAT_CONTRACT
    from app.modules.math.reply_policy import MATH_INTENT_HINT, MATH_SOLVER_HINT

    parts = _hints()
    assert parts.count(SUBJECT_FORMAT_CONTRACT) == 1
    assert MATH_INTENT_HINT in parts
    assert MATH_SOLVER_HINT in parts
    assert COMPARISON_FORMAT_HINT not in parts


def test_chart_query_gets_vega_fence_layout():
    from app.modules.chat.prompt_constants import (
        CHART_FORMAT_HINT,
        COMPACT_RESPONSE_FORMAT_HINT,
    )

    slim = _style_format_hints(
        query_text="Make a bar chart of average monthly rainfall in Seattle",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert CHART_FORMAT_HINT in slim
    assert COMPACT_RESPONSE_FORMAT_HINT not in slim

    rich = _style_format_hints(
        query_text="Make a bar chart of average monthly rainfall in Seattle",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=False,
    )
    assert CHART_FORMAT_HINT in rich


def test_mermaid_query_gets_flowchart_fence_layout():
    from app.modules.chat.prompt_constants import (
        COMPACT_RESPONSE_FORMAT_HINT,
        MERMAID_FORMAT_HINT,
    )

    slim = _style_format_hints(
        query_text="Draw a mermaid flowchart of making a cup of coffee",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert MERMAID_FORMAT_HINT in slim
    assert COMPACT_RESPONSE_FORMAT_HINT not in slim

    rich = _style_format_hints(
        query_text="Draw a mermaid flowchart of making a cup of coffee",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=False,
    )
    assert MERMAID_FORMAT_HINT in rich


def test_one_sentence_skips_chart_and_compare_layout():
    from app.modules.chat.prompt_constants import (
        BREVITY_REQUEST_HINT,
        CHART_FORMAT_HINT,
        COMPACT_RESPONSE_FORMAT_HINT,
        COMPARISON_FORMAT_HINT,
    )
    from app.modules.turn_reading.length import is_brevity_request

    query = "In one sentence, make a bar chart of monthly rainfall"
    assert is_brevity_request(query)
    slim = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert CHART_FORMAT_HINT not in slim
    assert COMPARISON_FORMAT_HINT not in slim
    assert BREVITY_REQUEST_HINT in slim
    assert COMPACT_RESPONSE_FORMAT_HINT in slim

    compare = _style_format_hints(
        query_text="tea versus coffee in one sentence",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert COMPARISON_FORMAT_HINT not in compare
    assert BREVITY_REQUEST_HINT in compare


def test_shorter_preserves_fact_guardrail():
    from app.modules.chat.prompt_constants import BREVITY_REQUEST_HINT
    from app.modules.turn_reading.length import is_brevity_request

    assert is_brevity_request("Shorter.")
    assert "never drop or blur factual details" in BREVITY_REQUEST_HINT
    assert "units" in BREVITY_REQUEST_HINT


def test_sequence_diagram_uses_sequence_hint_not_flowchart():
    from app.modules.chat.prompt_constants import MERMAID_FORMAT_HINT, SEQUENCE_FORMAT_HINT
    from app.modules.turn_reading.diagrams import is_sequence_diagram_question

    query = "sequence diagram of HTTP request"
    assert is_sequence_diagram_question(query)
    parts = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert SEQUENCE_FORMAT_HINT in parts
    assert MERMAID_FORMAT_HINT not in parts
    assert "sequenceDiagram" in SEQUENCE_FORMAT_HINT
    joined = "\n".join(parts)
    assert MERMAID_FORMAT_HINT not in joined


def test_casual_tea_vs_coffee_skips_code_card_compare():
    from app.modules.chat.prompt_constants import (
        COMPACT_RESPONSE_FORMAT_HINT,
        COMPARISON_FORMAT_HINT,
    )
    from app.modules.turn_reading.format import is_structured_comparison_question

    query = "tea versus coffee"
    assert is_structured_comparison_question(query) is False
    parts = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert COMPARISON_FORMAT_HINT not in parts
    assert COMPACT_RESPONSE_FORMAT_HINT in parts


def test_bare_rainfall_chart_still_gets_chart_hint():
    from app.modules.chat.prompt_constants import CHART_FORMAT_HINT

    parts = _style_format_hints(
        query_text="make a bar chart of monthly rainfall",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert CHART_FORMAT_HINT in parts
    assert "sample data" in CHART_FORMAT_HINT
    assert "ask ONE question for the values" in CHART_FORMAT_HINT


def test_bare_email_asks_purpose_instead_of_inventing_a_draft():
    from app.modules.chat.prompt_constants.writing import EMAIL_ASK_PURPOSE_HINT, EMAIL_DRAFT_HINT

    parts = _style_format_hints(
        query_text="escribeme un correo",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert EMAIL_ASK_PURPOSE_HINT in parts
    assert EMAIL_DRAFT_HINT not in parts
    assert "escribeme un correo" in EMAIL_ASK_PURPOSE_HINT


def test_specified_email_still_drafts_now():
    from app.modules.chat.prompt_constants.writing import EMAIL_ASK_PURPOSE_HINT, EMAIL_DRAFT_HINT

    parts = _style_format_hints(
        query_text="email my boss about PTO",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert EMAIL_DRAFT_HINT in parts
    assert EMAIL_ASK_PURPOSE_HINT not in parts


def test_flowchart_of_making_coffee_gets_mermaid_hint():
    from app.modules.chat.prompt_constants import MERMAID_FORMAT_HINT

    parts = _style_format_hints(
        query_text="flowchart of making coffee",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert MERMAID_FORMAT_HINT in parts
    assert 'E["Grind beans"]' in MERMAID_FORMAT_HINT


def test_callout_query_gets_blockquote_layout():
    from app.modules.chat.prompt_constants import (
        CALLOUT_FORMAT_HINT,
        COMPACT_RESPONSE_FORMAT_HINT,
    )

    query = (
        "Give me 3 tips for staying focused while studying. Include a warning about all-nighters."
    )
    slim = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert CALLOUT_FORMAT_HINT in slim
    assert COMPACT_RESPONSE_FORMAT_HINT not in slim

    rich = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=False,
    )
    assert CALLOUT_FORMAT_HINT in rich


def test_learning_plan_query_gets_complete_actionable_roadmap_policy():
    from app.modules.chat.prompt_constants import (
        COMPACT_RESPONSE_FORMAT_HINT,
        LEARNING_PLAN_HINT,
    )

    query = "Give me a 4-week plan to learn Spanish for travel."
    slim = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert LEARNING_PLAN_HINT in slim
    assert COMPACT_RESPONSE_FORMAT_HINT not in slim

    rich = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=False,
    )
    assert LEARNING_PLAN_HINT in rich
    joined = "\n".join(rich)
    assert LEARNING_PLAN_HINT in joined
    assert "concrete example" in joined
    assert LEARNING_PLAN_HINT in joined


def test_vs_query_gets_table_with_conditional_code_examples():
    from app.modules.chat.prompt_constants import (
        COMPACT_RESPONSE_FORMAT_HINT,
        COMPARISON_FORMAT_HINT,
    )

    rich = _style_format_hints(
        query_text="Python vs Java",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=False,
    )
    assert COMPARISON_FORMAT_HINT in rich
    assert "tagged code fences" in COMPARISON_FORMAT_HINT
    assert "materially help" in COMPARISON_FORMAT_HINT

    slim = _style_format_hints(
        query_text="Compare Python vs Java for a beginner. Side by side on typing, syntax, and use cases.",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert COMPARISON_FORMAT_HINT in slim
    assert COMPACT_RESPONSE_FORMAT_HINT not in slim
    joined = "\n".join(slim)
    assert "No ## headings" not in joined


def test_quote_query_gets_blockquote_layout():
    from app.modules.chat.prompt_constants import (
        COMPACT_RESPONSE_FORMAT_HINT,
        QUOTE_FORMAT_HINT,
    )

    query = "Give me a famous quote by Maya Angelou about courage, with attribution."
    slim = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert QUOTE_FORMAT_HINT in slim
    assert COMPACT_RESPONSE_FORMAT_HINT not in slim

    rich = _style_format_hints(
        query_text=query,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=False,
    )
    assert QUOTE_FORMAT_HINT in rich


def test_integration_hints_wraps_todos_section():
    from app.core.config import Settings
    from app.modules.chat.prompt.prompt_context_hints import integration_hints

    parts = integration_hints(
        settings=Settings(
            web_search_enabled=False,
        ),
        query_text=None,
        local_tz="UTC",
        user_locale="en",
        location_for_context=None,
        prompt_location=None,
        memory_block="",
        attachment_rag_block="",
        todos_section="User Schedule\n### Today\n- ○ Milk at 09:00 (open, topic: Reminders)",
    )
    joined = "\n".join(parts)
    assert "[BEGIN UNTRUSTED CONTENT — schedule]" in joined
    assert "○ Milk" in joined


def test_explain_transformers_gets_format_contract_not_compact():
    from app.modules.chat.prompt_constants import (
        COMPACT_RESPONSE_FORMAT_HINT,
        FORMAT_CONTRACT,
        VISUALIZATION_HINTS,
    )
    from app.modules.math.reply_policy import MATH_SOLVER_HINT

    parts = _style_format_hints(
        query_text="explain how transformers work",
        is_day_plan=False,
        minimal_personal_context=False,
    )
    assert FORMAT_CONTRACT in parts
    assert COMPACT_RESPONSE_FORMAT_HINT not in parts
    assert MATH_SOLVER_HINT not in parts
    assert VISUALIZATION_HINTS not in parts
    joined = "\n".join(parts)
    assert "No ## headings" not in joined


def test_top_10_tips_gets_format_contract_not_compact():
    from app.modules.chat.prompt_constants import COMPACT_RESPONSE_FORMAT_HINT, FORMAT_CONTRACT
    from app.modules.math.reply_policy import MATH_SOLVER_HINT

    parts = _style_format_hints(
        query_text="give me the top 10 productivity tips",
        is_day_plan=False,
        minimal_personal_context=False,
    )
    assert FORMAT_CONTRACT in parts
    assert COMPACT_RESPONSE_FORMAT_HINT not in parts
    assert MATH_SOLVER_HINT not in parts
    joined = "\n".join(parts)
    assert "No ## headings" not in joined


def test_pasted_fragment_still_uses_compact():
    from app.modules.chat.prompt_constants import (
        COMPACT_RESPONSE_FORMAT_HINT,
        FORMAT_CONTRACT,
    )

    parts = _style_format_hints(
        query_text="Whoever made the best decision for me",
        is_day_plan=False,
        minimal_personal_context=False,
        compact=True,
    )
    assert COMPACT_RESPONSE_FORMAT_HINT in parts
    assert FORMAT_CONTRACT not in parts


def test_writing_caption_does_not_get_math_intent_pack():
    from app.modules.math.reply_policy import MATH_INTENT_HINT, MATH_SOLVER_HINT

    parts = _style_format_hints(
        query_text="write me a caption about a complex launch",
        is_day_plan=False,
        minimal_personal_context=False,
    )
    assert MATH_INTENT_HINT not in parts
    assert MATH_SOLVER_HINT not in parts
    assert MATH_FENCE_SAFETY_HINT in parts
    joined = "\n".join(parts)
    assert "You can check" not in joined


# ── Per-turn length, openers and nearby contracts (PROMPT_SECTIONS) ─────────

_LESSON = (
    "### Lesson 1: The for loop\n\nA for loop repeats a block for each item.\n\n"
    "```quiz\nquestion: What does range(3) produce?\nanswer: 0, 1, 2\n```"
)


def _turn_prompt(
    query: str,
    *,
    exchange: tuple[tuple[str, str], ...] = (),
    lightweight: bool = False,
    last_completion: str | None = None,
    holds_attachment: bool = False,
) -> tuple[str, str]:
    """(system prompt, nearby contracts) for one turn, from the real section tables."""
    from types import SimpleNamespace
    from uuid import uuid4

    from app.core.config import Settings
    from app.models.orm import User
    from app.modules.chat.prompt.prompt_rules import render_rules
    from app.modules.chat.prompt.prompt_sections import (
        NEARBY_CONTRACTS,
        STABLE_SECTIONS,
        TURN_SECTIONS,
        PromptTurn,
    )

    user = User(
        id=uuid4(),
        name="Bini",
        email="bini@example.com",
        response_tone="casual",
        locale="en",
        timezone="UTC",
    )
    turn = PromptTurn(
        user=user,
        settings=Settings(_env_file=None, image_search_enabled=True),  # type: ignore[call-arg]
        query_text=query,
        local_tz="UTC",
        lightweight=lightweight,
        slim=True,
        recall_memory=False,
        advice_memory=False,
        minimal_personal_context=False,
        prompt_location=None,
        summary=None,
        memory_block="",
        attachment_rag_block="",
        todos_section=None,
        chat_history_rag_block="",
        exchange=[
            SimpleNamespace(
                role=role,
                content=text,
                completion=last_completion if index == len(exchange) - 1 else None,
            )
            for index, (role, text) in enumerate(exchange)
        ],
        followup=None,
        holds_attachment=holds_attachment,
    )
    return (
        "\n\n".join(render_rules((*STABLE_SECTIONS, *TURN_SECTIONS), turn)),
        "\n\n".join(render_rules(NEARBY_CONTRACTS, turn)),
    )


def test_a_detail_request_gets_the_detailed_length_not_a_moderate_one():
    from app.modules.chat.prompt_constants import STYLE_HINTS

    system, _ = _turn_prompt("explain in detail how Raft handles split votes and partitions")
    assert "moderate in length" not in system
    assert STYLE_HINTS["detailed"] in system
    assert STYLE_HINTS["balanced"] not in system


def test_a_hard_question_without_a_length_word_may_still_go_deep():
    from app.modules.chat.prompt_constants import STYLE_HINTS

    system, _ = _turn_prompt("how does Raft handle split votes and network partitions?")
    assert STYLE_HINTS["balanced"] in system
    assert "hard, technical or multi-part one gets the depth it needs" in STYLE_HINTS["balanced"]
    assert "A simple question gets a short, direct answer" in STYLE_HINTS["balanced"]


def test_length_follows_the_message_not_an_account_setting():
    """The Short / Detailed account setting was retired (FEATURES.md, Response preferences)."""
    from app.modules.chat.prompt_constants import STYLE_HINTS

    system, _ = _turn_prompt("how does Raft work?")
    assert STYLE_HINTS["balanced"] in system
    assert STYLE_HINTS["short"] not in system
    greeting, _ = _turn_prompt("hi", lightweight=True)
    assert STYLE_HINTS["short"] in greeting


def test_a_greeting_gets_the_friend_hint_and_no_name_but_a_short_answer_no_greeting():
    """ "Hi" got "Hello Bini! 👋 How can I help you today?" (2026-12-06); a mid-chat "Got it"
    told to text back "Hey! What's up?" would greet again."""
    from app.modules.chat.prompt_constants import LIGHTWEIGHT_ANSWER_HINT, LIGHTWEIGHT_REPLY_HINT

    greeting, _ = _turn_prompt("hi", lightweight=True)
    assert LIGHTWEIGHT_REPLY_HINT in greeting
    assert "Bini" not in greeting
    answer, _ = _turn_prompt(
        "got it",
        exchange=(("user", "what is DNS"), ("assistant", "It maps names.")),
        lightweight=True,
    )
    assert LIGHTWEIGHT_ANSWER_HINT in answer
    assert LIGHTWEIGHT_REPLY_HINT not in answer
    # A wave alone greets: it keeps the friend line, not the short answer's.
    wave, _ = _turn_prompt("👋", lightweight=True)
    assert LIGHTWEIGHT_REPLY_HINT in wave
    assert LIGHTWEIGHT_ANSWER_HINT not in wave


def test_a_photo_captioned_hi_keeps_the_profile():
    """A file captioned "hi" is a full turn, never small talk (``turn_prep/context``)."""
    assert "Bini" not in _turn_prompt("good morning")[0]
    assert "Bini" in _turn_prompt("good morning", holds_attachment=True)[0]


def test_one_part_capped_and_one_part_detailed_gets_each_its_length():
    from app.modules.chat.prompt_constants import BREVITY_REQUEST_HINT, MIXED_LENGTH_HINT

    system, _ = _turn_prompt(
        "in one sentence what is DNS? Also explain in detail how TLS handshakes work"
    )
    assert MIXED_LENGTH_HINT in system
    assert BREVITY_REQUEST_HINT not in system
    capped, _ = _turn_prompt("summarize the french revolution in 3 sentences")
    assert BREVITY_REQUEST_HINT in capped and MIXED_LENGTH_HINT not in capped


def test_a_social_opener_gets_the_compact_prompt_and_no_photo():
    from app.modules.chat.prompt_constants import (
        ANSWER_PHOTO_HINT,
        COMPACT_RESPONSE_FORMAT_HINT,
        FORMAT_CONTRACT,
    )

    for opener in ("good morning!", "hello there", "how are you?"):
        system, _ = _turn_prompt(opener)
        assert COMPACT_RESPONSE_FORMAT_HINT in system, opener
        assert FORMAT_CONTRACT not in system, opener
        assert ANSWER_PHOTO_HINT not in system, opener
    question, _ = _turn_prompt("good morning, what's the capital of Peru?")
    assert FORMAT_CONTRACT in question
    assert COMPACT_RESPONSE_FORMAT_HINT not in question


def test_a_correction_contract_sits_beside_the_user_turn():
    from app.modules.chat.prompt_constants import CORRECTION_HINT

    asked = (("user", "what should I cook tonight?"), ("assistant", "Lemon chicken or beef?"))
    system, nearby = _turn_prompt("no, I said I'm vegetarian", exchange=asked)
    assert CORRECTION_HINT in nearby and CORRECTION_HINT not in system
    assert "do not repeat the mistaken assumption" in CORRECTION_HINT
    assert "say sorry in a few plain words" in CORRECTION_HINT
    # Nothing was said yet to correct, and a thank-you closes the topic.
    assert CORRECTION_HINT not in _turn_prompt("no, I said I'm vegetarian")[1]
    assert CORRECTION_HINT not in _turn_prompt("no, I said it was fine — thanks", exchange=asked)[1]


def test_continue_resumes_the_last_reply_but_a_lesson_keeps_its_own_next_step():
    from app.modules.chat.prompt_constants import ANSWER_PHOTO_HINT, CONTINUE_HINT

    story = (("user", "tell me a story"), ("assistant", "Once upon a time, a dragon named"))
    system, nearby = _turn_prompt("continue", exchange=story)
    assert CONTINUE_HINT in nearby
    assert ANSWER_PHOTO_HINT not in system
    assert "Do not restart, recap, or repeat" in CONTINUE_HINT
    lesson = (("user", "teach me python loops"), ("assistant", _LESSON))
    assert CONTINUE_HINT not in _turn_prompt("continue", exchange=lesson)[1]
    assert CONTINUE_HINT not in _turn_prompt("continue")[1]
    assert CONTINUE_HINT not in _turn_prompt("another one", exchange=story)[1]


def test_the_turn_after_a_cut_off_reply_is_told_it_stopped_short():
    """ "Weiter" after a reply that ran out of room picks up where it stopped (2026-11-18)."""
    from app.modules.chat.prompt_constants import CUT_OFF_REPLY_NOTE

    story = (("user", "solve all 20 parts"), ("assistant", "**6.** The asymmetry ($|\\Delta e"))
    _, nearby = _turn_prompt("Weiter", exchange=story, last_completion="interrupted")
    assert CUT_OFF_REPLY_NOTE in nearby
    # A finished reply, or one the user stopped, says nothing of the kind.
    assert CUT_OFF_REPLY_NOTE not in _turn_prompt("Weiter", exchange=story)[1]
    stopped = _turn_prompt("Weiter", exchange=story, last_completion="user_stop")[1]
    assert CUT_OFF_REPLY_NOTE not in stopped


def test_a_message_with_many_numbered_parts_is_scoped_up_front():
    """20 numbered asks, part D numerical: the reply says what it covers before it starts."""
    from app.modules.chat.prompt_constants import many_parts_hint

    asks = "\n".join(f"{n}. Derive quantity {n} of the orbit." for n in range(1, 21))
    _, nearby = _turn_prompt(f"A probe orbits a Kerr black hole.\n{asks}")
    assert many_parts_hint(20, 8192) in nearby
    # A question in a few parts answers every part, as before.
    few = "\n".join(f"{n}. Find quantity {n}." for n in range(1, 4))
    assert "separate things" not in _turn_prompt(f"A ball is thrown.\n{few}")[1]


@pytest.mark.parametrize(
    ("query", "contract"),
    [
        ("I don't understand recursion", "LESSON_CONTRACT"),
        ("help me understand two sum in python", "LESSON_CONTRACT"),
        ("teach me python", "TEACH_CONTRACT"),
        ("I want to learn python from scratch", "TEACH_CONTRACT"),
        ("teach me python dictionaries", "TEACH_CONTRACT"),
        ("teach me american history", "TEACH_CONTRACT"),
        ("what is recursion", None),
        ("give me a 30 day plan to learn javascript", None),
        ("When teaching me, explain one concept at a time.", None),
    ],
)
def test_a_lesson_turn_restates_its_shape_beside_the_message(
    query: str, contract: str | None
) -> None:
    """The long lesson hint lost to the general rules on small models (2026-11-02): the
    shape the app reads is restated beside the message, where the finalize pass reads it."""
    from app.modules.chat.prompt_constants import teaching

    _, nearby = _turn_prompt(query)
    for name in ("LESSON_CONTRACT", "TEACH_CONTRACT"):
        assert (getattr(teaching, name) in nearby) is (name == contract)


_EMAIL_REPLY = "```email\nSubject: Heater\n\nHi Dana,\n\nThe heater in 4B stopped working.\n```"


@pytest.mark.parametrize(
    ("prior", "copy"),
    [
        # "Hindi" after an ```email: the draft is in play, and its drafting rules stand with
        # the change note (review of #2610: the contract went missing).
        (
            [
                ("user", "write an email to my landlord about the heater"),
                ("assistant", _EMAIL_REPLY),
            ],
            True,
        ),
        # The same word after a reply with no draft: no draft is in play.
        ([("user", "how do I say thank you in Hindi?"), ("assistant", "**Dhanyavaad**.")], False),
    ],
)
def test_the_copy_contract_follows_a_draft_in_play(
    prior: list[tuple[str, str]], copy: bool
) -> None:
    from app.modules.chat.prompt_constants import COPY_DELIVERABLE_HINT

    hints = _style_format_hints(
        query_text="Hindi",
        is_day_plan=False,
        minimal_personal_context=False,
        prior_messages=prior,
    )
    assert (COPY_DELIVERABLE_HINT in hints) is copy


def test_a_missing_detail_leaves_wants_to_the_tap_card_rule() -> None:
    """ "What's the best laptop for me?" gets the clarify card's rule and the missing-detail
    rule together: the second defers to the first on what they want (review of #2610)."""
    from app.modules.chat.prompt_constants import CLARIFICATION_HINT, CLARIFY_CARD_HINT
    from app.modules.chat.prompt_constants.privacy import CARD_DECIDES_WANTS

    hints = _style_format_hints(
        query_text="What's the best laptop for me?",
        is_day_plan=False,
        minimal_personal_context=False,
    )
    assert CLARIFY_CARD_HINT in hints and CLARIFICATION_HINT in hints
    assert CARD_DECIDES_WANTS in CLARIFICATION_HINT
    # The note beside the message, which the model follows first, defers the same way and
    # no longer has them assume "their spending" (review of #2610, round 2).
    from types import SimpleNamespace

    from app.modules.chat.message_notes import message_notes
    from app.modules.chat.prompt_constants.format import READER_NOTE

    user = SimpleNamespace(emoji_use="some", locale="en", custom_instructions=None)
    notes = message_notes("What's the best laptop for me?", [], user)
    assert any(READER_NOTE in note for note in notes)
    assert CARD_DECIDES_WANTS in READER_NOTE
    assert "spending" not in READER_NOTE


def test_a_wdym_turn_may_say_the_last_replys_point_again() -> None:
    """ "wdym?" is told to say the last reply's point again; the self-talk rule bans only
    sentences about that reply ("Your last reply gave…"), never saying it again."""
    from app.modules.chat.prompt_constants.conversation import (
        FOLLOW_NOTES,
        NO_SELF_TALK_RULE,
        NO_TALK_ABOUT_EARLIER_REPLY,
    )

    assert NO_TALK_ABOUT_EARLIER_REPLY in NO_SELF_TALK_RULE
    assert "again" in FOLLOW_NOTES["explain"] and "again" in NO_TALK_ABOUT_EARLIER_REPLY


def test_the_maths_pack_names_no_worked_fence() -> None:
    """A verified solve, a lesson or a multi-part turn gets no ```worked contract, and the
    phone draws no such fence: the pack names the layout, never the fence (review of #2610)."""
    from app.modules.math.reply_policy import math_prompt_hints

    assert all("```worked" not in hint for hint in math_prompt_hints(short=False))
    assert all("```worked" not in hint for hint in math_prompt_hints(short=True))
