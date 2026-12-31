"""A reply's words about drawing the pictures the server drew beside it come off.

Two Pro replies (2026-11-27) said "The app has no scene for a block sliding down an incline
in this setup", "The app's picture of the Atwood setup appears with this reply" and "I can
draw the three graphs for the first 3 seconds if you want them as pictures" beside (once the
pictures were drawn) the very pictures they denied or offered.
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

import pytest

from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.owed_picture import drawn_kinds, held_to_the_ask, without_orphan_leads
from app.modules.chat.picture_talk import Kind, without_drawing_code, without_picture_talk
from app.modules.chat.prompt.prompt_leaks import drop_draw_block_mentions, drop_prompt_leaks
from app.modules.chat.turn_prep import StreamContext

_SCENE = '```simulation\n{"type":"incline"}\n```'
_GRAPH = '```graph\n{"type":"trajectory"}\n```'
_BOTH: frozenset[Kind] = frozenset({"graph", "diagram"})


# Cut: each only denies or offers a kind of picture drawn, and holds nothing else.
@pytest.mark.parametrize(
    "said",
    [
        "The app has no scene for a block sliding down an incline in this setup, so here is "
        "the picture in words.",
        "The app's picture of the Atwood setup appears with this reply; the two force lists "
        "above label what each diagram shows.",
        "I can draw the graphs if you want them as pictures.",
        "Want me to sketch the free-body diagram as well?",
        "I can't draw diagrams here.",
        "I can\u2019t draw diagrams here.",
        "I\u2019ll plot the graphs if you want.",
        "The app can't draw the graph of this motion.",
    ],
)
def test_a_denial_or_an_offer_of_a_picture_drawn_comes_off(said: str) -> None:
    text = f"The block slides at 3.21 m/s².\n\n{said} Friction acts up the slope.\n\n{_SCENE}\n\n{_GRAPH}\n"
    out = without_picture_talk(text, _BOTH)
    assert said not in out and "Friction acts up the slope." in out
    assert out.startswith("The block slides at 3.21 m/s².") and _SCENE in out and _GRAPH in out


# Kept whole, as written: numbers or an equation, a "but" going on, the user's own app, a
# chart of their data, teaching, and words about a kind not drawn (review of #2613).
@pytest.mark.parametrize(
    ("said", "drawn"),
    [
        ("The acceleration is 3.21 m/s², as the app's graph shows.", _BOTH),
        ("1. The app's diagram shows W = 98.1 N, N = 84.96 N.", _BOTH),
        ("The app can't animate this, but the graph of v is a line of slope 3.21.", _BOTH),
        (
            "I can draw the three graphs for the first 3 seconds if you want them as pictures.",
            _BOTH,
        ),
        ("The app has 6,000 users by week 5, as the chart shows.", _BOTH),
        ("The app has no users outside Europe yet, as the chart shows.", _BOTH),
        ("The graph shows the app reaches 6,000 users.", _BOTH),
        ("I'd draw the free-body diagram first if you solve these by hand.", _BOTH),
        ("I'll show where the image forms if you place the object at 2F.", _BOTH),
        ("I can show that the graph's slope is a if you differentiate s = ½at².", _BOTH),
        ("The app has no diagram for this setup.", frozenset({"graph"})),
        ("I can't draw the v–t graph here.", frozenset({"diagram"})),
    ],
)
def test_other_sentences_about_pictures_stay_whole(said: str, drawn: frozenset[Kind]) -> None:
    text = f"Para A.\n\n{said}\n\n{_SCENE}\n"
    assert without_picture_talk(text, drawn) == text


@pytest.mark.parametrize(
    "said",
    [
        # A plan the reply carries out, an offer of something no picture is, and an offer of
        # a kind of picture the reply does not show.
        "I'll show the working for each part below.",
        "If you want, I can also explain why friction acts up the slope.",
        "I can plot the energy graph too if you want.",
        "The graph shows a straight line from the origin.",
    ],
)
def test_other_words_stay(said: str) -> None:
    text = f"The block slides.\n\n{said}\n\n{_SCENE}\n"
    assert without_picture_talk(text, drawn_kinds(text)) == text


def test_a_reply_that_shows_no_picture_keeps_its_words() -> None:
    text = "The app has no scene for this setup, so here it is in words.\n"
    assert without_picture_talk(text, drawn_kinds(text)) == text


def _ctx(line: str, read: TurnDecision) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="smart-chat",
        prompt_messages=[],
        run_title=False,
        user_message_content=line,
        reserved_tokens=0,
        max_output_tokens=0,
    )
    future: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    future.set_result(read)
    ctx.live_read = future  # type: ignore[assignment]
    return ctx


def _read(**fields: Any) -> TurnDecision:
    return TurnDecision.model_validate({"live": False, "think": False, **fields})


async def test_the_owed_picture_pass_takes_them_off_only_beside_a_picture_asked() -> None:
    offer = "I can draw the graphs if you want them as pictures."
    asked = _ctx(
        "Draw its free-body diagram and its graphs.", _read(subject="physics", picture="diagram")
    )
    drawn = f"It slides.\n\n{offer}\n\n{_SCENE}\n"
    assert offer not in held_to_the_ask(drawn, asked, "en")
    # Nothing drawn: the words stay, and the line says the picture was not drawn.
    undrawn = held_to_the_ask(f"It slides.\n\n{offer}\n", asked, "en")
    assert offer in undrawn and "I couldn't draw this diagram." in undrawn
    # A picture nobody asked for: the reply is left as it is.
    unasked = _ctx("How fast does it slide?", _read(subject="physics", picture="none"))
    assert held_to_the_ask(drawn, unasked, "en") == drawn


def test_the_leak_net_and_the_picture_talk_net_each_cut_only_their_own() -> None:
    """A reply that narrates the turn, names the ```draw block and talks about the app's
    pictures: the leak net (``prompt_leaks``, an earlier finalize pass) takes its sentences,
    this net takes the picture talk, and the answer itself stays whole, in either order."""
    line = "Draw its free-body diagram and plot its v-t graph for 4 s."
    narration = (
        "The user asks for a free-body diagram and a graph, so I give the forces first, "
        "and the user prefers short replies, so I keep it short."
    )
    block = "Here is the `draw` block describing this scenario."
    talk = "The app has no scene for this setup, so here is the picture in words."
    offer = "I can draw the graph as a picture if you want."
    answer = "The block slides at 2.81 m/s², so at 4 s it moves at 11.2 m/s."
    reply = f"{narration}\n\n{answer} {block}\n\n{talk} Friction acts up the slope.\n\n{offer}"
    drawn = f"{reply}\n\n{_SCENE}\n\n{_GRAPH}\n"

    def leaks(text: str) -> str:
        return drop_draw_block_mentions(drop_prompt_leaks(text, line, rules=frozenset()), line)

    for out in (
        without_picture_talk(leaks(drawn), _BOTH),
        leaks(without_picture_talk(drawn, _BOTH)),
    ):
        for gone in (narration, block, talk, offer):
            assert gone not in out
        assert answer in out and "Friction acts up the slope." in out
        assert out.count(_SCENE) == 1 and out.count(_GRAPH) == 1


_DIAGRAM_ONLY: frozenset[Kind] = frozenset({"diagram"})


def test_a_worked_block_is_no_diagram() -> None:
    worked = "```worked\nGiven: m = 2 kg\n```"
    assert drawn_kinds(f"{worked}\n\n{_GRAPH}\n") == {"graph"}
    text = f"{worked}\n\nWould you like me to draw a free-body diagram too?\n\n{_GRAPH}\n"
    assert without_picture_talk(text, drawn_kinds(text)) == text


def test_a_paragraph_s_first_line_cut_keeps_the_paragraph_apart() -> None:
    text = f"Para A.\n\nI cannot draw diagrams here.\nThe forces are W and N.\n\n{_SCENE}\n"
    out = without_picture_talk(text, _DIAGRAM_ONLY)
    assert out == f"Para A.\n\nThe forces are W and N.\n\n{_SCENE}\n"


def test_a_working_check_note_beside_picture_talk_stays_whole() -> None:
    """#2612's closing notes ("Check this step: …") hold maths with full stops in it; only the
    picture talk next to them goes."""
    note = (
        "Check this step: $v = 6.42$ does not follow from the working; worked again, "
        "$v = 6.41\\,\\mathrm{m/s}$."
    )
    claim = "Check this step: $N = 84.96$, not $84.95$. The lines after it depend on it."
    talk = "I can draw the graphs if you want them as pictures."
    text = f"It slides.\n\n{note}\n\n{claim} {talk}\n\n{_SCENE}\n\n{_GRAPH}\n"
    out = without_picture_talk(text, _BOTH)
    assert note in out and claim in out and talk not in out


# Physics round (2026-12-02): an animation asked for, refused or offered as code beside the
# app's own scene.
@pytest.mark.parametrize(
    ("said", "left"),
    [
        ("I cannot create or display animations. The carts stick.", "The carts stick."),
        (
            "I cannot play animations or render videos directly. The carts stick.",
            "The carts stick.",
        ),
        (
            "I cannot generate or show animations. However, I can explain the physics.",
            "I can explain the physics.",
        ),
        (
            "I cannot create or display animations. I can, however, explain the physics.",
            "I can explain the physics.",
        ),
        (
            "The app cannot animate the simulation. It only produces a static diagram of the "
            "ball's path from the problem details.",
            "",
        ),
        (
            "I can provide the Python code using the `matplotlib` library that you can run to "
            "animate a simple pendulum swinging.",
            "",
        ),
        (
            "I can explain the physics of the collision, or provide a Mermaid flowchart of the "
            "process.",
            "",
        ),
    ],
)
def test_a_refused_animation_or_an_offer_of_code_comes_off(said: str, left: str) -> None:
    out = without_picture_talk(f"The period is about 2 s.\n\n{said}\n\n{_SCENE}\n", _BOTH)
    assert said not in out and _SCENE in out
    if left:
        assert left in out


def test_a_program_that_draws_it_comes_off_with_its_lead() -> None:
    text = (
        "The period is about 2 s.\n\nHere is the code you can run:\n\n```python\n"
        "import matplotlib.pyplot as plt\nplt.plot([0, 1])\n```\n\nIt swings.\n\n" + _SCENE
    )
    out = without_drawing_code(text)
    assert "matplotlib" not in out and "Here is the code" not in out
    assert "It swings." in out and _SCENE in out


def test_a_program_that_draws_nothing_stays() -> None:
    text = "Sort it:\n\n```python\nprint(sorted([3, 1, 2]))\n```\n"
    assert without_drawing_code(text) == text


async def test_a_picture_not_drawn_says_so_once() -> None:
    line = "Show me an animation of two carts colliding and sticking together."
    ctx = _ctx(line, _read(subject="physics", picture="diagram"))
    text = "I cannot create or display animations. Momentum is conserved.\n"
    out = held_to_the_ask(text, ctx, "en")
    assert "cannot create" not in out and "Momentum is conserved." in out
    assert "I couldn't draw this diagram." in out


def test_a_letter_after_a_cut_turn_keeps_its_case() -> None:
    text = f"I can't draw a diagram here. However, v stays the same horizontally.\n\n{_SCENE}\n"
    out = without_picture_talk(text, _BOTH)
    assert "v stays the same horizontally." in out and "V stays" not in out


async def test_code_the_message_asks_for_stays() -> None:
    line = "can you give me the python code to plot this?"
    ctx = _ctx(line, _read(subject="physics", picture="graph"))
    code = "```python\nimport matplotlib.pyplot as plt\nplt.plot([0, 1])\n```"
    text = f"Here is the Python code you asked for:\n\n{code}\n\n{_GRAPH}\n"
    out = held_to_the_ask(text, ctx, "en")
    assert code in out and "Here is the Python code you asked for:" in out


def test_leads_into_a_picture_that_went_come_off_beside_a_drawn_one() -> None:
    text = (
        "A wave carries energy.\n\nHere is the diagram:\n\n"
        "The visual representation looks like this:\n\n### Key Features\n\n1. Crest.\n\n"
        f"{_SCENE}\n"
    )
    out = without_orphan_leads(text)
    assert "Here is the diagram:" not in out and "looks like this:" not in out
    assert "### Key Features" in out and _SCENE in out
    # A heading over nothing but the next heading of its level goes too.
    empty = f"Intro.\n\n### Visual Representation\n\n### Setup\n\n{_SCENE}\n"
    assert "Visual Representation" not in without_orphan_leads(empty)
    kept = f"Here is the circuit diagram:\n\n{_SCENE}\n"
    assert without_orphan_leads(kept) == kept


def test_a_turn_after_a_cut_paragraph_goes_too() -> None:
    text = f"I cannot create animations.\n\nHowever, I can explain the motion.\n\n{_SCENE}\n"
    out = without_picture_talk(text, _BOTH)
    assert out.startswith("I can explain the motion.")


@pytest.mark.parametrize(
    "text",
    [
        f"From the graph, the acceleration is:\n\n$a = 2$ m/s².\n\n{_SCENE}\n",
        f"The setup:\n\nA 2 kg block rests on a slope.\n\n{_SCENE}\n",
        f"Code:\n\n```python\n# x values\n\n# from -2 to 2\nx = 1\n```\n\n{_SCENE}\n",
    ],
)
def test_a_lead_into_words_or_code_stays(text: str) -> None:
    assert without_orphan_leads(text) == text


async def test_code_named_by_its_library_stays() -> None:
    line = "plot y = x^2 using matplotlib"
    ctx = _ctx(line, _read(subject="maths", picture="graph"))
    code = "```python\nimport matplotlib.pyplot as plt\nplt.plot([0, 1])\n```"
    out = held_to_the_ask(f"Here is the code:\n\n{code}\n\n{_GRAPH}\n", ctx, "en")
    assert code in out


def test_a_lead_that_holds_the_answer_stays_with_the_code_gone() -> None:
    code = "```python\nimport matplotlib.pyplot as plt\n```"
    text = f"The period is T = 2.0 s. To animate it, run:\n\n{code}\n"
    out = without_drawing_code(text)
    assert "T = 2.0 s" in out and "matplotlib" not in out


def test_overlapping_programs_and_their_leads_cut_nothing_else() -> None:
    first = "```python\nimport matplotlib.pyplot as plt\n```"
    second = "```python\nfrom matplotlib.animation import FuncAnimation\n```"
    text = f"Intro.\n\n{first}\nThen animate it with:\n\n{second}\n\nThe period is 2.0 s. Stay.\n"
    out = without_drawing_code(text)
    assert "matplotlib" not in out and "The period is 2.0 s. Stay." in out and "Intro." in out


async def test_a_lead_into_its_own_sections_stays_when_nothing_came_out() -> None:
    ctx = _ctx("Plot the v-t graph of the motion.", _read(subject="physics", picture="graph"))
    text = f"Here's how to read the graph:\n\n### Slope\n\nIt is a.\n\n{_GRAPH}\n"
    assert held_to_the_ask(text, ctx, "en") == text
    cut = f"Here is the graph:\n\n### Notes\n\nIt is a.\n\n{_GRAPH}\n"
    assert "Here is the graph:" not in held_to_the_ask(cut, ctx, "en", took_out=True)


@pytest.mark.parametrize(
    "said",
    [
        # Teaching and the user's own flowchart: content, never an offer (review).
        "I would draw a flowchart of the algorithm before writing any code.",
        "I can see why the flowchart in your notes confuses you: it skips the energy step.",
        "I'll summarise the steps as a flowchart below:",
        "I would list the knowns first, or draw a flowchart of the method, before you start.",
        "I'd sketch the forces or draw a flowchart of the steps before solving.",
        "I can list the knowns first, then draw a flowchart of the method.",
        "I will check whether the block slides or not and show the result in the flowchart below:",
    ],
)
def test_words_about_a_flowchart_that_offer_none_stay(said: str) -> None:
    text = f"{said}\n\n{_SCENE}\n"
    assert without_picture_talk(text, _BOTH) == text


async def test_a_flowchart_the_message_asks_for_keeps_its_offer() -> None:
    line = "Draw the forces on the block and make a flowchart of how to solve it."
    ctx = _ctx(line, _read(subject="physics", picture="diagram"))
    said = "I can explain each force, or provide a flowchart of the method."
    assert said in held_to_the_ask(f"{said}\n\n{_SCENE}\n", ctx, "en")


def test_split_denial_preserves_the_entire_scientific_claim() -> None:
    text = "I can't draw the v–t graph here, but v rises from 0 to 16 m/s over 5 s."
    assert without_picture_talk(text, _BOTH) == "v rises from 0 to 16 m/s over 5 s."
    assert without_picture_talk(text, _DIAGRAM_ONLY) == text


@pytest.mark.parametrize(
    "scene",
    [
        '```chem_scene\n{"transfers":[{"element":"H"}]}\n```',
        '```simulation\n{"bodies":[{"path":[[0,0],[1,0]]}]}\n```',
    ],
)
def test_motion_denial_requires_motion_data_and_keeps_the_lesson(scene: str) -> None:
    claim = "I can't animate it here, but the total is 4 mol."
    still = '```chem_scene\n{"kind":"vsepr"}\n```'
    text = f"Working. {claim}\n\n{scene}"
    assert without_picture_talk(text, _DIAGRAM_ONLY) == f"Working. The total is 4 mol.\n\n{scene}"
    static = text.replace(scene, still)
    assert without_picture_talk(static, _DIAGRAM_ONLY) == static
    for claim in ("I can't simulate that.", "I cannot animate this directly."):
        assert (
            without_picture_talk(f"Working. {claim}\n\n{scene}", _DIAGRAM_ONLY)
            == f"Working.\n\n{scene}"
        )
    for claim in ("I can't animate a collision.", "I cannot simulate that without friction."):
        other = f"Working. {claim}\n\n{scene}"
        assert without_picture_talk(other, _DIAGRAM_ONLY) == other
