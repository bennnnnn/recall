"""A picture the turn's read asked for is drawn by the app or said in one line not to be;
no Mermaid flowchart stands in for it (Grade 8 round and owner, 2026-11-18)."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

import pytest

from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.drawing_turn import ReplyDrawing
from app.modules.chat.owed_picture import (
    held_to_the_ask,
    mermaid_stands_in,
    not_drawn_line,
    shows_a_picture,
)
from app.modules.chat.picture_fences import APP_PICTURES
from app.modules.chat.transport import stream_pipeline
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.turn_prep import StreamContext

_FLOWCHART = "```mermaid\nflowchart LR\n  A[Small piston] --> B[Large piston]\n```"
_GRAPH = '```graph\n{"type":"trajectory"}\n```'


def _decision(subject: str, picture: str) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "think": False, "subject": subject, "picture": picture}
    )


def _ctx(line: str, read: TurnDecision | None = None, **fields: Any) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[],
        run_title=False,
        user_message_content=line,
        reserved_tokens=0,
        max_output_tokens=0,
        **fields,
    )
    if read is not None:
        future: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
        future.set_result(read)
        ctx.live_read = future  # type: ignore[assignment]
    return ctx


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line, subject, picture, stands_in",
    [
        (
            "Draw a hydraulic press diagram and describe how it functions.",
            "physics",
            "diagram",
            True,
        ),
        ("draw the circuit diagram for this", "physics", "diagram", True),
        ("show me how a bicycle looks", "everyday", "image", True),
        (
            "Draw a flowchart of the steps to solve a projectile problem",
            "physics",
            "diagram",
            False,
        ),
        ("Show the steps of mitosis as a flow", "everyday", "diagram", False),
        ("Draw a diagram of our web app's services", "code", "diagram", False),
        ("Explain how a hydraulic press works", "physics", "none", False),
    ],
)
async def test_a_flowchart_stands_in_only_for_a_picture_that_is_none(
    line: str, subject: str, picture: str, stands_in: bool
) -> None:
    assert mermaid_stands_in(_decision(subject, picture), line) is stands_in


@pytest.mark.asyncio
async def test_a_physical_diagram_loses_its_flowchart_and_says_it_was_not_drawn() -> None:
    ctx = _ctx("Draw a hydraulic press diagram.", _decision("physics", "diagram"))
    text = held_to_the_ask(f"{_FLOWCHART}\n\nIt multiplies force.", ctx, "en")
    assert "```mermaid" not in text
    assert text == "It multiplies force.\n\nI couldn't draw this diagram.\n"


@pytest.mark.asyncio
async def test_a_drawn_picture_needs_no_line() -> None:
    ctx = _ctx("Draw the v-t graph.", _decision("physics", "graph"))
    reply = f"It speeds up.\n\n{_GRAPH}\n"
    assert held_to_the_ask(reply, ctx, "en") == reply


@pytest.mark.asyncio
async def test_an_empty_reply_is_the_line_alone_in_the_reply_s_language() -> None:
    ctx = _ctx("ग्राफ़ बनाओ।", _decision("maths", "graph"))
    assert held_to_the_ask("", ctx, "hi") == f"{not_drawn_line('graph', 'hi')}\n"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "subject, picture",
    [("everyday", "diagram"), ("physics", "none"), ("everyday", "photo"), ("maths", "image")],
)
async def test_a_turn_owed_no_app_picture_is_left_as_it_is(subject: str, picture: str) -> None:
    ctx = _ctx("Tell me about it.", _decision(subject, picture))
    assert held_to_the_ask("It is so.", ctx, "en") == "It is so."


def test_no_read_and_no_description_asked_owes_nothing() -> None:
    assert held_to_the_ask("It is so.", _ctx("draw it"), "en") == "It is so."
    asked = _ctx("draw it", drawing=ReplyDrawing("words", subject="physics"))
    assert held_to_the_ask("It is so.", asked, "en").endswith("I couldn't draw this diagram.\n")


def test_a_reply_of_only_its_picture_s_description_is_a_reply() -> None:
    """t15: "Draw the v-t graph" answered with a ```draw block alone raised "That model
    isn't responding"; finalize now draws it or says it could not."""
    accum = StreamAccum()
    accum.drawings.append((0, '{"kind":"plot"}'))
    drawing = _ctx("Draw the graph.", drawing=ReplyDrawing("read"))
    assert stream_pipeline._describes_its_picture(drawing, accum)
    assert not stream_pipeline._describes_its_picture(_ctx("Draw the graph."), accum)
    assert not stream_pipeline._describes_its_picture(drawing, StreamAccum())


def test_the_summary_records_as_shown_every_picture_the_app_draws() -> None:
    """One picture record (#2499): a reply this pass counts as drawn is one the chat's
    summary marks "[shown: …]", and the summary also marks the two pictures this pass never
    counts as the drawing owed, a flowchart (Mermaid) and a photo."""
    from app.modules.chat.compaction import _SHOWN, summary_text

    assert set(_SHOWN) == APP_PICTURES | {"mermaid", "photo"}
    assert summary_text(_FLOWCHART) == "[shown: a flowchart]"
    assert shows_a_picture(_GRAPH) and summary_text(_GRAPH) == "[shown: a graph]"


def test_every_language_has_every_line() -> None:
    from app.modules.chat.owed_picture import _NOT_DRAWN

    assert {len(lines) for lines in _NOT_DRAWN.values()} == {3}
    assert not_drawn_line("diagram", "xx") == not_drawn_line("diagram", "en")
    assert len({not_drawn_line("graph", lang) for lang in _NOT_DRAWN}) == len(_NOT_DRAWN)


@pytest.mark.parametrize(
    "reply, kept",
    [
        # t30's second run: the sentence about the flowchart went with it.
        (
            f"{_FLOWCHART}\n\nThat diagram is the simplest way to see it.\n\nPush the small piston.",
            "Push the small piston.",
        ),
        (f"Here is the setup:\n\n{_FLOWCHART}\n\nIt multiplies force.", "It multiplies force."),
        (
            f"It multiplies force.\n\n{_FLOWCHART}\n\nPush harder to lift more.",
            "It multiplies force.\n\nPush harder to lift more.",
        ),
    ],
)
def test_a_flowchart_s_own_sentence_goes_with_it(reply: str, kept: str) -> None:
    from app.modules.chat.owed_picture import without_flowcharts

    assert without_flowcharts(reply).strip() == kept


def test_two_flowcharts_that_share_a_paragraph_cut_only_themselves() -> None:
    """Review: each card took the paragraph between them, and the second cut ran on into
    the reply's last words."""
    from app.modules.chat.owed_picture import without_flowcharts

    reply = (
        f"{_FLOWCHART}\n\nThat diagram shows part a; below is part b:\n\n{_FLOWCHART}\n\n"
        "Both follow Ohm's law."
    )
    assert without_flowcharts(reply).strip() == "Both follow Ohm's law."


@pytest.mark.asyncio
async def test_the_line_takes_the_place_of_the_sentence_that_presented_the_picture() -> None:
    """Review: "Here is the v-t graph of the car's motion:" stood over "I couldn't draw this
    graph." once a picture pass had taken the graph it led into."""
    ctx = _ctx("Draw the v against t graph.", _decision("physics", "graph"))
    reply = "Here is the v–t graph of the car's motion:\n\nThe slope is the acceleration."
    assert held_to_the_ask(reply, ctx, "en") == (
        "I couldn't draw this graph.\n\nThe slope is the acceleration.\n"
    )
    listed = "The graph has two parts:\n\n- a rise\n- a flat stretch"
    assert held_to_the_ask(listed, ctx, "en") == f"{listed}\n\nI couldn't draw this graph.\n"


@pytest.mark.asyncio
async def test_a_photo_asked_for_keeps_its_words_without_its_flowchart() -> None:
    """Review: a photo turn's stand-in flowchart goes, and no "couldn't draw this diagram"
    is said of a photo; a reply that was only the flowchart still says it."""
    ctx = _ctx(
        "Explain how a bicycle works and show a photo of one.", _decision("everyday", "photo")
    )
    assert held_to_the_ask(f"Pedals turn the chain.\n\n{_FLOWCHART}", ctx, "en") == (
        "Pedals turn the chain."
    )
    assert held_to_the_ask(_FLOWCHART, ctx, "en") == "I couldn't draw this diagram.\n"


async def test_a_request_to_see_the_problem_leads_with_the_line() -> None:
    """ "A ball rises 20.4 m … I couldn't draw this diagram." read as taking the words back
    (QA round, 2026-11-22): asked to see the chat's problem, the line comes first."""
    read = TurnDecision.model_validate(
        {"live": False, "subject": "physics", "picture": "diagram", "follow": "draw"}
    )
    ctx = _ctx("can u show me a picture", read)
    text = held_to_the_ask("A ball rises 20.4 m, then falls back.", ctx, "en")
    assert text == "I couldn't draw this diagram.\n\nA ball rises 20.4 m, then falls back.\n"


@pytest.mark.parametrize(
    ("subject", "line"),
    [("chemistry", "I couldn't draw this molecule."), ("maths", "I couldn't draw this diagram.")],
)
async def test_a_request_to_see_the_problem_naming_no_picture_is_still_owed(
    subject: str, line: str
) -> None:
    """Read as asking to see the chat's problem with no picture named (review): its note
    forbids saying none was drawn, so the line says it."""
    read = TurnDecision.model_validate(
        {"live": False, "subject": subject, "picture": "none", "follow": "draw"}
    )
    text = held_to_the_ask("It is 17 split into groups of 5.", _ctx("pic pls", read), "en")
    assert text.startswith(line)


async def test_a_flowchart_stands_in_for_the_chat_s_problem_named_no_picture() -> None:
    """Asked to see "17 mod 5" with no picture named, a flowchart is no picture of it
    (review)."""
    read = TurnDecision.model_validate(
        {"live": False, "subject": "maths", "picture": "none", "follow": "draw"}
    )
    text = held_to_the_ask(f"{_FLOWCHART}\n\n17 is three fives and 2.", _ctx("pic pls", read), "en")
    assert "```mermaid" not in text and text.startswith("I couldn't draw this diagram.")


async def test_a_request_to_see_the_problem_loses_the_lead_to_its_missing_picture() -> None:
    """ "Here is the diagram of the circuit:" stayed under "I couldn't draw this diagram."
    (review): the line takes the lead's place."""
    read = TurnDecision.model_validate(
        {"live": False, "subject": "physics", "picture": "diagram", "follow": "draw"}
    )
    reply = "Here is the diagram of the circuit:\n\nCurrent flows clockwise."
    text = held_to_the_ask(reply, _ctx("show me a diagram", read), "en")
    assert text == "I couldn't draw this diagram.\n\nCurrent flows clockwise.\n"


@pytest.mark.parametrize(
    ("line", "reply", "locale", "language"),
    [
        # One word, too few to read: the reply's own language decides.
        (
            "dibújalo",
            "El coche parte del reposo y acelera en línea recta hasta 20 m/s.",
            "en",
            "es",
        ),
        # A message plainly in a language keeps deciding, whatever the reply says.
        ("draw the graph please", "Voici le graphique de la vitesse.", "en", "en"),
        # Nothing readable either way: the app's.
        ("ok", "", "fr", "fr"),
    ],
)
def test_an_added_line_follows_the_reply_when_the_message_is_too_short(
    line: str, reply: str, locale: str, language: str
) -> None:
    """ "dibújalo" in a Spanish chat got "I couldn't draw this diagram." over a Spanish reply
    (QA chat, 2026-12-12)."""
    from app.modules.chat.reply_language import line_language

    assert line_language(line, locale, reply) == language


@pytest.mark.asyncio
@pytest.mark.parametrize(("odds", "said"), [(0.61, False), (0.89, False), (0.99, True)])
async def test_the_line_only_answers_a_read_sure_a_picture_was_asked(
    odds: float, said: bool
) -> None:
    """ "Traingle" sent alone read a picture at 0.61-0.89 and got "I couldn't draw this
    diagram." under a reply nobody asked a picture of (the owner's chat, 2026-12-12); "draw a
    triangle" reads 0.99 and still gets it."""
    read = TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "maths", "picture": "diagram",
         "no_picture_odds": round(1 - odds, 2)}
    )  # fmt: skip
    reply = "A triangle has three sides.\n"
    text = held_to_the_ask(reply, _ctx("Traingle", read), "en")
    assert ("I couldn't draw this diagram." in text) is said


def test_the_read_carries_its_pictures_odds() -> None:
    from app.modules.chat.decision.decider_read import decision_fields

    answers: dict[str, Any] = {
        "subject": {"choice": "maths"},
        "picture": {"choice": "diagram", "probabilities": {"diagram": 0.46, "none": 0.26}},
        **{name: {"noul": 0.0} for name in ("think", "hard", "live", "asked")},
    }
    fields = decision_fields(answers, has_earlier=False) or {}
    # Every kind's odds but none's: a clear ask split between two kinds is still asked.
    assert fields["picture"] == "diagram" and fields["no_picture_odds"] == 0.26


@pytest.mark.asyncio
async def test_draw_it_about_the_problem_owes_its_line_at_any_odds() -> None:
    """ "draw it" after a problem names its picture unsure, and is still asked (review of #3034)."""
    read = TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "maths", "picture": "diagram",
         "no_picture_odds": 0.6, "follow": "draw"}
    )  # fmt: skip
    text = held_to_the_ask("A trapezoid with bases 3 and 5.\n", _ctx("draw it", read), "en")
    assert "I couldn't draw this diagram." in text


@pytest.mark.asyncio
async def test_a_drawn_picture_loses_the_talk_denying_it_at_any_odds() -> None:
    """ "Rectangle" read "diagram" at 0.78 and a figure path drew it: the reply's "I can't draw
    diagrams here" beside it is still false (review of #3034)."""
    read = TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "maths", "picture": "diagram",
         "no_picture_odds": 0.22}
    )  # fmt: skip
    figure = '```geometry\n{"type":"figure","shape":"rectangle"}\n```'
    reply = f"A rectangle has four right angles. I can't draw diagrams here.\n\n{figure}\n"
    text = held_to_the_ask(reply, _ctx("Rectangle", read), "en")
    assert "can't draw" not in text and figure in text


@pytest.mark.asyncio
async def test_a_dropped_description_leaves_no_lead_when_no_line_is_owed() -> None:
    """ "Rectangle" read a picture at 0.78: the reply described one, its check dropped it, and
    "Here is a sketch of the rectangle:" pointed at nothing (review of #3034)."""
    read = TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "maths", "picture": "diagram",
         "no_picture_odds": 0.22}
    )  # fmt: skip
    drawing = ReplyDrawing(asked="read", subject="math")
    ctx = _ctx("Rectangle", read, drawing=drawing)
    reply = "A rectangle has four right angles.\n\nHere is a sketch of the rectangle:\n"
    text = held_to_the_ask(reply, ctx, "en")
    assert "sketch" not in text and "four right angles" in text


@pytest.mark.asyncio
async def test_a_reply_that_was_only_its_dropped_lead_says_it_was_not_drawn() -> None:
    """The reply was only "Here is a sketch of the rectangle:" over a dropped description:
    never an empty reply (review of #3034)."""
    read = TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "maths", "picture": "diagram",
         "no_picture_odds": 0.22}
    )  # fmt: skip
    ctx = _ctx("Rectangle", read, drawing=ReplyDrawing(asked="read", subject="math"))
    text = held_to_the_ask("Here is a sketch of the rectangle:\n", ctx, "en")
    assert text == "I couldn't draw this diagram.\n"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "reply", "says_so"),
    [
        ("chart my expenses", "What are the amounts, and what is each for?", False),
        ("chart my expenses: rent 900, food 400", "Want it by month?", True),
        ("draw a triangle", "It has three sides. Want me to find its area?", True),
        ("draw it", "The press works by pressure. Would you like an example?", True),
        ("chart my expenses", "Rent comes first. " * 30 + "Want tips?", True),
        ("sketch a graph of the tide", "The tide rises and falls twice a day.", True),
    ],
)
async def test_a_reply_that_asks_for_the_numbers_owes_no_line(
    line: str, reply: str, says_so: bool
) -> None:
    text = held_to_the_ask(reply, _ctx(line, _decision("maths", "graph")), "en")
    assert (not_drawn_line("graph", "en") in text) is says_so


@pytest.mark.parametrize("ask", ["Draw a probability tree for a fair die.", "expanded form of 347"])
@pytest.mark.asyncio
async def test_teaching_picture_fulfills_a_diagram_request(ask: str) -> None:
    from app.modules.chat.owed_picture import drawn_kinds, dropped_kind
    from app.tests.modules.math.test_math_teaching import _block

    _, block = _block(ask)
    reply = block.direct_reply
    assert reply
    assert drawn_kinds(reply) == {"diagram"}
    assert held_to_the_ask(reply, _ctx(ask, _decision("maths", "diagram")), "en") == reply
    assert dropped_kind(reply, "The answer.") == "diagram"


@pytest.mark.parametrize("data", ['{"type":"fraction"}', '{"type":"ten_frame"}', "[]", "{"])
def test_work_or_invalid_card_is_no_drawing(data: str) -> None:
    assert not shows_a_picture(f"```arithmetic\n{data}\n```")


@pytest.mark.parametrize("ask", ["ten frame for 7 + 5", "array of 3 by 4"])
def test_only_explicit_grids_fulfil_a_drawing(ask: str) -> None:
    import json

    from app.tests.modules.math.test_math_teaching import _block, _picture

    _, block = _block(ask)
    assert block.direct_reply and shows_a_picture(block.direct_reply)
    old = dict(_picture(block))
    del old["requested"]
    assert not shows_a_picture(f"```arithmetic\n{json.dumps(old)}\n```")


@pytest.mark.parametrize(
    "ask, visible",
    [
        ("Draw a probability tree for a fair die.", True),
        ("Show scatter plot of (1, 2), (3, 4)", False),
    ],
)
def test_summary_and_reply_agree_on_visual_cards(ask: str, visible: bool) -> None:
    from app.modules.chat.compaction import summary_text
    from app.tests.modules.math.test_math_teaching import _block

    _, block = _block(ask)
    assert block.direct_reply
    assert shows_a_picture(block.direct_reply) is visible
    summary = summary_text(block.direct_reply)
    assert ("[shown: a diagram]" in summary) is visible
    if visible:
        assert '"branches"' not in summary
