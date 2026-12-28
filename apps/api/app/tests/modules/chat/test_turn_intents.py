"""A turn's plan: the separate requests one message holds, and how each gate reads them.

``turn_prep.intents.plan_turn`` cuts a message into requests; the tool loop searches
each live part for itself, a verified solve closes only its own part, and the prompt
gets a multi-part contract only when there are two or more parts.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.core.config import Settings
from app.gateways.mcp import registry as mcp_registry
from app.modules.chat import tool_loop
from app.modules.chat.prompt.prompt_format import _style_format_hints
from app.modules.chat.prompt.prompt_sections import part_shape_hints
from app.modules.chat.prompt_constants import (
    BREVITY_REQUEST_HINT,
    COMPARISON_FORMAT_HINT,
    HOWTO_FORMAT_HINT,
    STEPS_FORMAT_HINT,
    TEACHING_HINT,
)
from app.modules.chat.prompt_constants.multi_part import MULTI_PART_MARKER, multi_part_contract
from app.modules.chat.tool_loop.parts import open_parts
from app.modules.chat.turn_prep.clauses import points_back, request_clauses
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.turn_reading.plan import TurnPart, TurnPlan
from app.modules.web_search import WebSearchAdapter


def _settings(**overrides: object) -> Settings:
    configured = Settings()
    for key, value in overrides.items():
        setattr(configured, key, value)
    return configured


@pytest.fixture
def web_search_tool() -> Iterator[None]:
    mcp_registry.clear()
    mcp_registry.register(WebSearchAdapter(_settings()))
    yield
    mcp_registry.clear()


# ── The plan ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        # Cut in two, the reply said walk under one heading and how to wash it under another.
        "I want to wash my car. The car wash is 50 meters away. Should I walk or drive?",
        "I want to paint my room. Should I use a roller or a brush?",
        "We want to visit Japan. Should we go in spring or autumn?",
        "I want to wash my car. Do you think I should walk or drive?",
        "I want to wash my car. Can I walk or should I drive?",
        "I want to wash my car. Is it better to walk or drive?",
    ],
)
def test_a_decision_about_the_plan_just_said_is_one_request(text: str) -> None:
    assert not plan_turn(text).multi


@pytest.mark.parametrize(
    "text",
    [
        "I want to wash my car. Should I repaint my kitchen?",
        "I need a recipe for chicken curry. Should I see a doctor about my headache?",
        "I want to wash my car. Also, should I walk or drive to work?",
        "I want an explanation of photosynthesis in one sentence. Should I lease or buy a car?",
        "I need a recipe for chicken curry. Should I lease or buy a car?",
    ],
)
def test_a_decision_about_something_else_stays_apart(text: str) -> None:
    assert plan_turn(text).multi


@pytest.mark.parametrize(
    "text",
    [
        # A want with no figures of its own, and a question about something else that is
        # the asker's own: two requests (review, #2688).
        "I want to learn Spanish. How do I fix my sleep schedule?",
        "I want to learn guitar. What's a good gift for my mom's birthday?",
    ],
)
def test_an_own_question_after_a_plan_without_figures_stays_apart(text: str) -> None:
    assert plan_turn(text).multi


@pytest.mark.parametrize(
    ("text", "parts"),
    [
        (
            "I need a new laptop, and I also want to find remote backend engineering jobs",
            [
                ("I need a new laptop", "ask"),
                ("I want to find remote backend engineering jobs", "ask"),
            ],
        ),
        (
            "what's the weather in Paris tomorrow and also solve 2x + 5 = 17",
            [("what's the weather in Paris tomorrow", "ask"), ("solve 2x + 5 = 17", "solve")],
        ),
        (
            "solve 2x + 5 = 17 and also what's the weather in Paris tomorrow",
            [("solve 2x + 5 = 17", "solve"), ("what's the weather in Paris tomorrow", "ask")],
        ),
        (
            "what's the capital of Australia? and how do I boil an egg?",
            [("what's the capital of Australia?", "ask"), ("how do I boil an egg?", "ask")],
        ),
        (
            # Live chat, 2026-12-09: a word of agreement first, in lower case, is context.
            "ok ill do it. also two things: whats 18% of 240, and how do u say good luck in french",
            [("whats 18% of 240", "solve"), ("how do u say good luck in french", "ask")],
        ),
        (
            "thanks. what's the capital of Australia, and how do i boil an egg",
            [("what's the capital of Australia", "ask"), ("how do i boil an egg", "ask")],
        ),
        (
            "switch to dark mode and tell me a joke",
            [("switch to dark mode", "settings"), ("tell me a joke", "ask")],
        ),
        (
            "draw a cat wearing a hat and also explain what a black hole is",
            [("draw a cat wearing a hat", "image"), ("explain what a black hole is", "ask")],
        ),
        (
            "remind me to buy milk at 5pm and what's the weather in Nairobi today?",
            [
                ("remind me to buy milk at 5pm", "reminder"),
                ("what's the weather in Nairobi today?", "ask"),
            ],
        ),
        (
            "teach me python dictionaries, and what is the current price of bitcoin?",
            [
                ("teach me python dictionaries", "ask"),
                ("what is the current price of bitcoin?", "ask"),
            ],
        ),
        (
            # One request now: the second half was cut only to be searched for itself, and a
            # search is the reply's own call over the whole message.
            "write a function to reverse a list, and who won the champions league final last night",
            [
                (
                    "write a function to reverse a list, and who won the champions league final "
                    "last night",
                    "ask",
                ),
            ],
        ),
        (
            "compare python and javascript, and how do I install node on mac?",
            [("compare python and javascript", "ask"), ("how do I install node on mac?", "ask")],
        ),
        (
            "in one sentence what is DNS? Also explain in detail how TLS handshakes work",
            [
                ("in one sentence what is DNS?", "ask"),
                ("explain in detail how TLS handshakes work", "ask"),
            ],
        ),
        (
            "switch to dark mode, and also what is the capital of France?",
            [("switch to dark mode", "settings"), ("what is the capital of France?", "ask")],
        ),
        (
            "how do I make cold brew? btw what's the weather in Addis today",
            [("how do I make cold brew?", "ask"), ("what's the weather in Addis today", "ask")],
        ),
        # Beside a solve, a search for something else and a maths command keep their parts.
        (
            "solve 2x + 5 = 17 and find me a good book to read",
            [("solve 2x + 5 = 17", "solve"), ("find me a good book to read", "ask")],
        ),
        (
            "Graph y = x^2 + 4x + 1 and find the vertex",
            [("Graph y = x^2 + 4x + 1", "solve"), ("find the vertex", "ask")],
        ),
    ],
)
def test_plan_turn_splits_independent_requests(text: str, parts: list[tuple[str, str]]) -> None:
    plan = plan_turn(text)
    assert [(part.text, part.kind) for part in plan.parts] == parts


@pytest.mark.parametrize(
    "text",
    [
        # Related questions stay one request: they point back or share their subject.
        "difference between TCP and UDP and when to use each",
        # A word of agreement before one request leaves it the whole message.
        "thanks. what is a derivative",
        "ok ill do it. graph it",
        "ok cool. what is DNS and how does it work",
        # An opening that asks something is a request, quoted or translated text is never
        # cut, as before (review of #2967).
        "sure, explain photosynthesis. also whats 18% of 240, and how do u say good luck in french",
        "ok so what is the capital of france. and what is the capital of spain and how do i boil an egg",
        "ok translate this: hello. what is your name and where do you live?",
        'ok translate "hello. how are you and what is your name"',
        # Yes to the offer before is the first request (review 2 of #2967).
        "ok do it. also whats 18% of 240, and how do u say good luck in french",
        "yes please. also whats 18% of 240, and how do u say good luck in french",
        "sure go ahead. also whats 18% of 240, and how do u say good luck in french",
        "ok write it. also whats 18% of 240, and how do u say good luck in french",
        "ok. whats 18% of 240, and how do u say good luck in french",
        # Text to translate is never cut, though what follows it would split.
        "ok translate this: hello. whats 18% of 240, and how do u say good luck in french",
        "solve 2x+5=17 and graph it",
        "compare python and javascript and tell me which is faster",
        "what is DNS and how does it work",
        "who is the CEO of Tesla and how old is he",
        "how do I make pasta and what sauce goes well with it",
        "what's the weather in Paris and what can I do there",
        "What's the weather in Paris? What about London?",
        "what is bitcoin and what's the price of bitcoin today",
        "How tall is the Eiffel Tower? When was it built?",
        "who won the world cup in 2022 and who scored the goals",
        "I'm going to Paris tomorrow. What's the weather going to be like and what should I pack?",
        "How long does a ball take to fall 20 m on Earth? Compare with Jupiter.",
        # A physics calculation asked after its givens: solved apart, the first half's
        # parallel resistance was the answer card for a question about the current.
        "Draw a circuit with a 9V battery and two 3 ohm resistors in parallel and find the total current",
        "A ball is dropped from 20 m and work out how fast it hits the ground",
        "why does it look like that? what are the scales made of",
        # A request that names nothing of its own, or only shapes the one before.
        "explain recursion and give me an example",
        "explain recursion and give me an example in python",
        "Explain quantum computing. Use simple words.",
        "plan a 3 day trip to Rome and include a budget",
        "What's a good laptop for coding? My budget is $1000.",
        "Can you help me plan a trip to Japan? I want to see Tokyo and Kyoto.",
        "how do I learn python? Where do I start?",
        "what's 2+2 and why",
        "thanks! and what about tomorrow?",
        # Text to work on is never cut.
        "translate to French: where is the station and how much is a ticket?",
        "translate 'where is the station and how much is a ticket' to French",
        "write an email to my boss: I'm sick and also need Friday off",
        "write an email to my landlord and tell him the rent will be late",
        "fix this: for i in range(10): print(i) and also explain it",
        # One reminder line; two reminders are the reminder parser's.
        "remind me to call mom at 5pm and to pay rent on friday at 9am",
        "hi! what's the weather in Nairobi?",
        # A question about the asker's own thing after their plan (walkthrough, 2026-12-02:
        # cut apart, the loan's payment was answered twice, under a heading each).
        "I want to borrow $20,000 for a car at 7% interest over 5 years. "
        "What will my monthly payment be?",
        "I need to save $5,000 by June. How much should my monthly deposit be?",
    ],
)
def test_plan_turn_keeps_one_request_whole(text: str) -> None:
    plan = plan_turn(text)
    assert not plan.multi, [part.text for part in plan.parts]
    assert plan.texts() == (text,)


def test_an_opening_request_stays_a_part_of_its_own() -> None:
    # Review of #2967: "ok solve 2x=4." asks, and is no word of agreement set aside.
    plan = plan_turn("ok solve 2x=4. also graph y=x^2 and tell me a joke")
    assert plan.texts() == ("solve 2x=4. also graph y=x^2", "tell me a joke")
    assert "solve" not in plan.context


def test_a_long_paste_after_a_word_of_agreement_is_never_cut() -> None:
    # Review of #2967: the whole message's length decides, never what follows "ok thanks."
    # Over the limit whole, under it once "ok thanks. " is set aside, and the rest splits
    # (review 2 of #2967).
    rest = "What is DNS, and how do i boil an egg? " + "Some notes on it. " * 31
    pasted = f"ok thanks. {rest[: 600 - len('ok thanks. ') + 5]}"
    assert 600 < len(pasted) < 612
    assert len(pasted) - len("ok thanks. ") <= 600
    assert not plan_turn(pasted).multi


def test_plan_turn_keeps_what_the_user_said_first_as_context() -> None:
    plan = plan_turn("I'm a backend dev. I need a new laptop, and I also want to find remote jobs")
    assert plan.context == "I'm a backend dev"
    assert plan.texts() == ("I need a new laptop", "I want to find remote jobs")


def test_long_pasted_text_is_never_cut() -> None:
    pasted = "What is this? " + "The quarterly report shows growth and also losses. " * 15
    assert not plan_turn(pasted).multi


@pytest.mark.parametrize(
    ("text", "leans"),
    [
        ("and graph it", True),
        ("which is faster", True),
        ("when to use each", True),
        ("and what can I do there", True),
        ("what time is it in Tokyo", False),
        ("is there a good museum in Berlin", False),
        ("how do I boil an egg", False),
        ("what should I do this weekend", False),
    ],
)
def test_points_back(text: str, leans: bool) -> None:
    assert points_back(text) is leans


def test_request_clauses_masks_quotes() -> None:
    split = request_clauses('how do you say "where is it and how much" in French?')
    assert len(split.clauses) == 1


# ── The prompt ──────────────────────────────────────────────────────────────


def test_contract_names_every_part_and_asks_for_sections() -> None:
    plan = plan_turn("I need a new laptop, and I also want to find remote backend engineering jobs")
    contract = multi_part_contract(plan, [part_shape_hints(text) for text in plan.texts()])
    assert contract.startswith(MULTI_PART_MARKER)
    assert '1. "I need a new laptop"' in contract
    assert '2. "I want to find remote backend engineering jobs"' in contract
    # Whether a part needs the web is the reply model's call: no part is labelled live.
    assert "a live question" not in contract
    assert "under its own `###` heading" in contract
    # Clarify within the part that needs it, and still answer the rest (I5).
    assert "ask about it inside that request's section and still answer the others" in contract


def test_contract_for_one_answer_and_a_settings_card_has_no_headings() -> None:
    plan = plan_turn("switch to dark mode and tell me a joke")
    contract = multi_part_contract(plan, [[], []])
    assert "a settings change" in contract
    assert "do not say it is done" in contract
    assert "answer it directly, with no heading" in contract


def test_each_part_gets_its_own_layout() -> None:
    """The whole message no longer picks one layout (I7)."""
    plan = plan_turn("compare python and javascript, and how do I install node on mac?")
    shapes = [part_shape_hints(text) for text in plan.texts()]
    assert COMPARISON_FORMAT_HINT in shapes[0]
    # A plain "how do I …" part is no card by its words: the read calls a whole message one
    # procedure (``steps_turn``), never a part of several, which keeps a numbered list.
    assert HOWTO_FORMAT_HINT not in shapes[1] and STEPS_FORMAT_HINT not in shapes[1]
    asked = plan_turn(
        "compare python and javascript, and how do I install node on mac step by step?"
    )
    assert STEPS_FORMAT_HINT in part_shape_hints(asked.texts()[1])
    contract = multi_part_contract(plan, shapes)
    assert f"For request 1 only: {COMPARISON_FORMAT_HINT}" in contract


def test_a_length_limit_binds_only_its_part() -> None:
    """ "In one sentence" on part 1 is not a cap on part 2 (Q3)."""
    plan = plan_turn("in one sentence what is DNS? Also explain in detail how TLS handshakes work")
    shapes = [part_shape_hints(text) for text in plan.texts()]
    assert shapes[0] == [BREVITY_REQUEST_HINT]
    assert BREVITY_REQUEST_HINT not in shapes[1]
    whole = _style_format_hints(
        query_text=" ".join(plan.texts()),
        is_day_plan=False,
        minimal_personal_context=False,
        multi=True,
    )
    assert BREVITY_REQUEST_HINT not in whole


def test_a_lesson_shapes_only_its_part() -> None:
    """ "Teach me Python and also give me a workout plan" is not one lesson outline."""
    plan = plan_turn("teach me Python and also give me a workout plan")
    shapes = [part_shape_hints(text) for text in plan.texts()]
    assert TEACHING_HINT in shapes[0]
    assert TEACHING_HINT not in shapes[1]
    whole = _style_format_hints(
        query_text="teach me Python and also give me a workout plan",
        is_day_plan=False,
        minimal_personal_context=False,
        multi=True,
    )
    assert TEACHING_HINT not in whole


@pytest.mark.parametrize(
    "text",
    [
        "What is a Python list?",
        "difference between TCP and UDP and when to use each",
        "solve 2x+5=17 and graph it",
    ],
)
def test_one_part_turns_get_no_contract(text: str) -> None:
    from app.modules.chat.prompt.prompt_rules import render_rules
    from app.modules.chat.prompt.prompt_sections import NEARBY_CONTRACTS, PromptTurn

    plan = plan_turn(text)
    turn = PromptTurn(
        user=None,  # type: ignore[arg-type]
        settings=_settings(),
        query_text=text,
        local_tz="UTC",
        lightweight=False,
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
        exchange=[],
        followup=None,
        plan=plan if plan.multi else None,
    )
    assert not any(MULTI_PART_MARKER in text for text in render_rules(NEARBY_CONTRACTS, turn))


# ── Search and tools, per part ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "verified"),
    [
        # A reminder half no longer cancels the live half (I4).
        ("remind me to buy milk at 5pm and what's the weather in Nairobi today?", False),
        # Nor does a request to make something.
        ("teach me python dictionaries, and what is the current price of bitcoin?", False),
        (
            "write a function to reverse a list, and who won the champions league final last night",
            False,
        ),
        # A verified solve closes its own part only.
        ("what's the weather in Paris tomorrow and also solve 2x + 5 = 17", True),
        ("I need a new laptop, and I also want to find remote backend engineering jobs", False),
    ],
)
def test_each_part_leaves_its_reply_the_search(text: str, verified: bool, web_search_tool) -> None:
    """A part with live facts never runs the loop; the reply's call carries web_search
    and searches each part it needs."""
    from app.modules.chat.tool_loop.reply_calls import ReplyTurn, offers_search, reply_tools

    configured = _settings(
        mcp_tool_loop_enabled=True, web_search_enabled=True, reply_search_tool_enabled=True
    )
    assert (
        tool_loop.turn_needs_tool_loop(text, settings=configured, has_verified_math=verified)
        is False
    )
    turn = ReplyTurn(
        content=text,
        lightweight=False,
        has_instant_reply=False,
        has_verified_math=verified,
        has_search_sources=False,
    )
    assert offers_search(reply_tools(configured, turn))


def test_a_verified_single_solve_still_skips_the_loop() -> None:
    configured = _settings(mcp_tool_loop_enabled=True, math_tools_enabled=True)
    assert (
        tool_loop.turn_needs_tool_loop(
            "solve 2x + 5 = 17", settings=configured, has_verified_math=True
        )
        is False
    )


def test_open_parts_leave_out_handled_and_verified_parts() -> None:
    text = "what's the weather in Paris tomorrow and also solve 2x + 5 = 17"
    assert open_parts(text, has_verified_math=True) == ["what's the weather in Paris tomorrow"]
    assert open_parts("switch to dark mode and tell me a joke") == ["tell me a joke"]
    assert open_parts("What is a Python list?") == ["What is a Python list?"]
    assert open_parts("solve 2x + 5 = 17", has_verified_math=True) == []


def test_a_multi_part_turn_is_never_offered_a_turn_ending_photo_tool() -> None:
    from app.modules.chat.tool_loop.selection import _tools_for_user
    from app.modules.images.search_tool import ImageSearchAdapter

    configured = _settings(image_search_enabled=True)
    mcp_registry.clear()
    mcp_registry.register(ImageSearchAdapter(configured))
    try:
        single = _tools_for_user(configured, None, user_text="show me an ear")
        multi = _tools_for_user(
            configured, None, user_text="what's the capital of Australia? and how do I boil an egg?"
        )
    finally:
        mcp_registry.clear()
    assert [tool["function"]["name"] for tool in single] == ["search_image"]
    assert multi == []


@pytest.mark.parametrize(
    "message",
    [
        # Textbook round, 2026-11-26: two parts, the first carded 300 ft/min.
        "Berihun walks 3000 feet in 10 minutes. What speed is he walking at? Give your answer "
        "in metres per second.",
        "A ball falls 20 m. How long does it take? Give your final answer in metres per second.",
        "Sara cycles 12 km in 40 minutes. How fast is she going? Give your answer in metres "
        "per second.",
        "What is 3/4 + 1/8? Give your answer as a fraction.",
        "What is 3/4 + 1/8? Give your answer as a mixed number.",
        # Asked politely or after "also": the order read on the request's own words.
        "Berihun walks 3000 feet in 10 minutes. What speed is he walking at? Can you give your "
        "answer in metres per second?",
        "Berihun walks 3000 feet in 10 minutes. What speed is he walking at? Also, give your "
        "answer in m/s.",
    ],
)
def test_an_order_about_the_answer_is_the_question_s_own(message: str) -> None:
    """Each of these planned as two requests before ``answer_form`` (textbook round)."""
    assert len(plan_turn(message).parts) == 1


@pytest.mark.parametrize(
    "message",
    [
        # A request of its own that opens like an order about the answer (review of #2604).
        "What is 15% of 80? Explain the results of the 2024 French election.",
        "A car goes 100 m in 5 s. Find its speed. Show the steps to reset my router",
    ],
)
def test_a_new_request_after_a_question_stays_its_own(message: str) -> None:
    assert len(plan_turn(message).parts) == 2


def test_plan_type_is_plain_data() -> None:
    plan = TurnPlan((TurnPart("a"), TurnPart("b", "solve")), context="c")
    assert plan.multi and plan.of_kind("solve") == (TurnPart("b", "solve"),)
