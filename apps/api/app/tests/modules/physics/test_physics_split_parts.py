"""A question in parts the solver reads one part of: each part solved on its own, and a
lone card under the part it answers (2026-10-29, a grade 7 physics book: the crane's
power and the car's time were never on a card)."""

from typing import Any

import pytest

from app.core.config import Settings
from app.modules.physics.fence import validate_physics_fences
from app.modules.physics.part_answers import land_one_part_card, parts_conflict
from app.modules.physics.prompt import solve_physics_request
from app.services.solving import VerifiedPhysicsBlock

_SETTINGS = Settings(math_tools_enabled=True)


@pytest.mark.parametrize(
    ("question", "parts"),
    [
        (
            "A certain car has an acceleration of 2.4 m/s^2. Assume that its acceleration "
            "remains constant. Starting from rest, how long does the car require to reach a "
            "velocity of 90 km/h? How far does it travel while reaching that velocity?",
            [("Time", r"10.42\,\mathrm{s}"), ("Distance", r"130.21\,\mathrm{m}")],
        ),
        (
            "A crane lifts a 450 kg concrete to the top of a 50 m building in 5 s. Assuming "
            "g = 10 m/s^2, calculate: a) The potential energy of the concrete. b) The power "
            "developed by the crane",
            [
                ("Potential energy", r"225000\,\mathrm{J}"),
                ("Power", r"45000\,\mathrm{W}"),
            ],
        ),
        (
            "A ball is dropped from 45 m. (a) How long does it take to hit the ground? "
            "(b) How fast is it going when it lands?",
            [("Time", r"3.03\,\mathrm{s}"), ("Speed", r"29.71\,\mathrm{m/s}")],
        ),
    ],
)
def test_every_part_gets_its_own_verified_card(question: str, parts: list[tuple[str, str]]) -> None:
    outcome, block = solve_physics_request(question, _SETTINGS, None)
    assert outcome == "verified" and block is not None
    assert [(part.title, part.display_answer) for part in block.physics_parts] == parts


def test_two_parts_of_one_kind_are_not_guessed_apart() -> None:
    # The normal force and the friction are both newtons: the friction answered both.
    question = (
        "A block of mass 5 kg is being pulled along a board horizontally with a constant "
        "velocity; the coefficient of friction between the two surfaces is 0.25. a) What is "
        "the normal reaction force between the board and the block? b) What is the "
        "frictional force that opposes the motion?"
    )
    _, block = solve_physics_request(question, _SETTINGS, None)
    assert block is not None and not block.physics_parts


_REPLY = """**(a) Normal reaction**

**Answer (a)**
$N = 49.05\\ \\text{N}$

---

**(b) Frictional force**

$F = 0.25 \\cdot 5 \\cdot 9.81$

**Answer (b)**
$F = 12.3\\ \\text{N}$

**Answer**
"""


def test_a_lone_card_lands_under_the_part_it_answers() -> None:
    landed = land_one_part_card(_REPLY, r"12.3\,\mathrm{N}")
    assert landed is not None
    assert landed.endswith("**Answer (b)**\n\n```answer\nverified: true\n12.3\\,\\mathrm{N}\n```")
    # The other part keeps the value the model wrote, and no empty Answer is left.
    assert "$N = 49.05\\ \\text{N}$" in landed
    assert landed.count("**Answer**") == 0


_BLOCK = (
    "A block of mass 5 kg is being pulled along a board horizontally with a constant "
    "velocity; the coefficient of friction between the two surfaces is 0.25. a) What is "
    "the normal reaction force between the board and the block? b) What is the "
    "frictional force that opposes the motion?"
)


def test_a_closing_answer_after_the_verified_part_is_never_carded() -> None:
    # Review (2026-10-30): "## Answer" stating another value read as part (b)'s answer
    # and got an unchecked card under the verified one.
    _, block = solve_physics_request(_BLOCK, _SETTINGS, None)
    reply = _REPLY.replace("**Answer**\n", "## Answer\n$F = 15\\ \\text{N}$\n")
    landed = validate_physics_fences(reply, verified=block, user_text=_BLOCK)
    assert landed.count("```answer") == 2
    assert landed.rstrip().endswith("## Answer\n$F = 15\\ \\text{N}$")


def test_the_parts_the_server_did_not_solve_get_a_card_marked_not_checked() -> None:
    _, block = solve_physics_request(_BLOCK, _SETTINGS, None)
    assert block is not None and block.display_answer == r"12.26\,\mathrm{N}"
    landed = validate_physics_fences(_REPLY, verified=block, user_text=_BLOCK)
    assert "**Answer (a)**\n\n```answer\nverified: false\nN = 49.05\\ \\text{N}\n```" in landed
    assert "**Answer (b)**\n\n```answer\nverified: true\n12.26\\,\\mathrm{N}\n```" in landed


def test_a_card_no_part_states_is_not_placed() -> None:
    assert land_one_part_card(_REPLY, r"99\,\mathrm{N}") is None


# Review (2026-10-29): a given written after the last part, or inside one part's ask,
# holds for every part; read as that part's alone, part (a) was solved with g = 9.8.
@pytest.mark.parametrize(
    ("question", "answers"),
    [
        (
            "A stone is dropped from the top of a tower and reaches the ground in 3 s. a) What "
            "is the height of the tower? b) What is its velocity when it hits the ground? "
            "(Take g = 10 m/s^2)",
            [r"45\,\mathrm{m}", r"-30\,\mathrm{m/s}"],
        ),
        (
            "A body falls freely from rest for 2 s. (a) How far does it fall? (b) What is its "
            "final velocity? [g = 10 m/s^2]",
            [r"20\,\mathrm{m}", r"20\,\mathrm{m/s}"],
        ),
        (
            "A ball is dropped from a 80 m building. What is its speed on impact, taking "
            "g = 10 m/s^2? How long does it take to fall?",
            [r"40\,\mathrm{m/s}", r"4\,\mathrm{s}"],
        ),
        (
            "A space woman has a mass of 65 kg on the earth surface. What is her weight on: "
            "a) the earth, where g = 10 m/s^2? b) the moon, where g = 1.6 m/s^2?",
            [r"650\,\mathrm{N}", r"104\,\mathrm{N}"],
        ),
    ],
)
def test_a_given_anywhere_holds_for_every_part(question: str, answers: list[str]) -> None:
    _, block = solve_physics_request(question, _SETTINGS, None)
    assert block is not None
    assert [part.display_answer for part in block.physics_parts] == answers


@pytest.mark.parametrize(
    "question",
    [
        # A part that changes the situation or follows on from another.
        "A 2 kg ball moves at 3 m/s. What is its momentum? What is its kinetic energy if the "
        "speed doubles?",
        "A car accelerates from rest at 2 m/s^2. a) What is its speed after 5 s? b) What is "
        "its speed 3 s later?",
        "A car accelerates from rest at 2 m/s^2. a) How far does it go in 5 s? b) How far "
        "does it go in the next 3 s?",
        "A block slides down a frictionless incline. What is its acceleration if the incline "
        "is at 30 degrees? What is its speed after sliding 5 m from rest?",
    ],
)
def test_a_part_that_depends_on_another_is_not_solved_alone(question: str) -> None:
    _, block = solve_physics_request(question, _SETTINGS, None)
    assert block is None or not block.physics_parts


def test_the_height_above_the_balcony_is_not_the_height_above_the_ground() -> None:
    question = (
        "A ball is thrown up at 15 m/s from a 10 m high balcony. How high above the balcony "
        "does it go?"
    )
    _, block = solve_physics_request(question, _SETTINGS, None)
    assert block is None or block.display_answer != r"21.5\,\mathrm{m}"


def test_a_part_stating_another_value_gets_no_card() -> None:
    from app.modules.physics.part_answers import parts_conflict

    reply = "**Answer (a)**\n$h = 11.5\\ \\text{m}$\n\n**Answer (b)**\n$t = 3.62\\ \\text{s}$\n"
    assert parts_conflict(reply, [r"21.5\,\mathrm{m}", r"3.62\,\mathrm{s}"])
    assert not parts_conflict(reply, [r"11.5\,\mathrm{m}", r"3.62\,\mathrm{s}"])


def test_a_stem_with_no_values_reads_each_lettered_vector_alone() -> None:
    """The owner's chat (2026-11-20): one instruction, three vectors of different kinds. Read
    with the parts before it, (b) was (a)'s 60 N again, so nothing was solved or drawn."""
    question = (
        "Draw simple vector diagrams and resolve them into two\ncomponents.\n"
        "a) 60 N at an angle of 30° from the horizontal.\n"
        "b) 45 m/s at an angle of 80° from the horizontal.\n"
        "c) 1900 km at an angle of 40° from the vertical."
    )
    outcome, block = solve_physics_request(question, _SETTINGS, None)
    assert outcome == "verified" and block is not None
    assert [part.display_answer.split(r"\,")[0] for part in block.physics_parts] == [
        "51.96",
        "7.81",
        "1221.30",
    ]
    scenes = [spec for spec in block.canonical_fences if spec.get("type") == "vector_sum"]
    # A diagram for every part, each drawn vector first, then across, then up.
    assert [scene["title_key"] for scene in scenes] == ["components"] * 3
    for scene in scenes:
        assert [vector["stage"] for vector in scene["vectors"]] == [0, 1, 2]


def test_asking_parts_under_a_numberless_stem_are_not_read_alone() -> None:
    """Gemini review: read alone, (b) lost (a)'s g = 10 m/s² and was solved with 9.81."""
    question = (
        "A stone falls freely from rest. a) What is its speed after 2 s, taking g = 10 m/s^2? "
        "b) How far does it fall in 2 s?"
    )
    _, block = solve_physics_request(question, _SETTINGS, None)
    answers = [] if block is None else [part.display_answer for part in block.physics_parts]
    assert not any(answer.startswith("19.6") for answer in answers)


_CRANE = (
    "A crane lifts a 450 kg concrete to the top of a 50 m building in 5 s. Assuming "
    "g = 10 m/s^2, calculate: a) The potential energy of the concrete. b) The power "
    "developed by the crane"
)
_CRANE_REPLY = """**(a) Potential energy**

$E_p = mgh = 450 \\times 10 \\times 50$

**Answer (a)**

$E_p = 2.25 \\times 10^{5}$ J

---

**(b) Power**

$P = E_p / t = 225000 / 5$

**Answer (b)**

$P = 45000$ W

The concrete gains 225 kJ and the crane develops 45 kW."""


def _with_pictures(*pictures: tuple[dict[str, Any], ...]) -> VerifiedPhysicsBlock:
    from dataclasses import replace

    _outcome, block = solve_physics_request(_CRANE, _SETTINGS, None)
    assert block is not None and len(block.physics_parts) == 2
    parts = tuple(
        replace(part, pictures=own) for part, own in zip(block.physics_parts, pictures, strict=True)
    )
    return replace(block, physics_parts=parts, canonical_fences=[])


def test_each_part_s_picture_goes_right_after_its_card() -> None:
    """Owner (2026-11-21): a picture per part, each right after its part is answered."""
    block = _with_pictures(
        ({"type": "plot", "title": "energy"},), ({"type": "plot", "title": "power"},)
    )
    out = validate_physics_fences(_CRANE_REPLY, verified=block, user_text=_CRANE)
    energy, power = out.index('"title":"energy"'), out.index('"title":"power"')
    assert out.index("**Answer (a)**") < energy < out.index("**(b) Power**")
    assert out.index("**Answer (b)**") < power < out.index("The concrete gains")


def test_a_picture_both_parts_share_stays_under_them_all() -> None:
    shared = {"type": "plot", "title": "lift"}
    block = _with_pictures((shared,), (shared,))
    out = validate_physics_fences(_CRANE_REPLY, verified=block, user_text=_CRANE)
    assert out.count('"title":"lift"') == 1
    assert out.index('"title":"lift"') > out.index("The concrete gains")


def test_each_part_s_own_picture_is_one_of_the_solver_s_cards() -> None:
    """Review (#2521): ``solver_cards`` read only the joined block's pictures, so the parts'
    check dropped part (b)'s own picture as a stranger."""
    from app.modules.physics.fence import scene_fence, solver_cards

    power: dict[str, object] = {"type": "plot", "title": "power"}
    block = _with_pictures(({"type": "plot", "title": "energy"},), (power,))
    assert scene_fence(power) in solver_cards(block)


_BY_REQUEST = r"""### Image position

**Substitution**  
$d_i = \frac{150\,\mathrm{cm²}}{5\,\mathrm{cm}}$  
$d_i = 30\,\mathrm{cm}$

**Answer**  
The image is formed **30 cm from the lens** on the opposite side of the lens.

---

### Magnification

**Substitution**  
$m = -\frac{30\,\mathrm{cm}}{15\,\mathrm{cm}}$  
$m = -2$

**Answer**  
$m = -2$

The image is **twice as large as the object** and **inverted**."""


def test_a_reply_set_out_by_request_cards_the_request_the_server_solved() -> None:
    """Feature walkthrough (2026-12-02): "Where is the image and what is the magnification?"
    set out by request, each under a plain Answer. The image distance's card went under the
    last one, over the magnification's own m = -2. It lands under the request whose working
    ends on its value; the other keeps what the model wrote."""
    landed = land_one_part_card(_BY_REQUEST, r"30\,\mathrm{cm}")
    assert landed is not None
    image, magnification = landed.split("### Magnification")
    assert "```answer" in image and "```answer" not in magnification
    assert "$m = -2$\n\nThe image is" in magnification
    # A value no request's working ends on cards none.
    assert land_one_part_card(_BY_REQUEST, r"45\,\mathrm{cm}") is None


def test_a_reply_set_out_by_request_gets_each_part_s_card_under_its_own_section() -> None:
    """Review of #2696: solved as two parts (30 cm; -2), the by-request reply took the
    joined card under its last Answer, over the magnification's own m = -2, with a "The
    verified answer is 30 cm; -2" line. Each request's section gets its own part's card."""
    question = (
        "An object is placed 15 cm from a convex lens of focal length 10 cm. Find the image "
        "distance and the magnification."
    )
    _outcome, block = solve_physics_request(question, _SETTINGS, None)
    assert block is not None and len(block.physics_parts) == 2
    out = validate_physics_fences(_BY_REQUEST, verified=block, user_text=question)
    image, magnification = out.split("### Magnification")
    assert "verified answer is" not in out
    assert "30\\,\\mathrm{cm}\n```" in image and "-2\n```" in magnification


def test_a_card_s_picture_follows_its_section_not_its_card() -> None:
    """Review of #2696: the one request the server solved got its card, and the ray diagram
    went right under the card, between it and its Answer's own sentence. It goes at the end
    of the card's section, above the rule before the next request."""
    question = "An object is 15 cm from a convex lens of focal length 10 cm. Where is the image?"
    _outcome, block = solve_physics_request(question, _SETTINGS, None)
    assert block is not None and len(block.physics_parts) < 2
    out = validate_physics_fences(_BY_REQUEST, verified=block, user_text=question)
    assert "verified answer is" not in out and "$m = -2$" in out
    card, said = out.index("```answer"), out.index("The image is formed")
    picture, rule = out.index("```simulation"), out.index("\n---\n")
    assert card < said < picture < rule < out.index("### Magnification")


def test_a_part_solved_from_an_equation_is_named_by_what_it_finds() -> None:
    """Review of #2696: a flight solved from ½gt² - v₀ sinθ t - h₀ = 0 named its part by
    that equation; the part finds t."""
    question = (
        "A ball is thrown at 20 m/s at 30 degrees above the horizontal from the top of a 15 m "
        "cliff. How long is it in the air? How far from the base does it land?"
    )
    _outcome, block = solve_physics_request(question, _SETTINGS, None)
    assert block is not None
    assert [part.symbol for part in block.physics_parts] == ["t", "R"]


_CRANE_BY_REQUEST = """### Potential energy

$E_p = mgh = 450 \\times 10 \\times 50 = 225000$ J

**Answer**

The concrete gains $2.25 \\times 10^{5}$ J.

---

### Power

$P = E_p / t = 225000 / 5 = 45000$ W

**Answer**

The crane develops $45000$ W."""


def test_each_section_s_picture_goes_after_its_own_card() -> None:
    """Review of #2696: set out by request, each section got its card, but every part's
    picture went after the last section, where a part is found only by its letter. Each
    goes at the end of its own section (owner, 2026-11-21)."""
    block = _with_pictures(
        ({"type": "plot", "title": "energy"},), ({"type": "plot", "title": "power"},)
    )
    out = validate_physics_fences(_CRANE_BY_REQUEST, verified=block, user_text=_CRANE)
    energy, power = out.index('"title":"energy"'), out.index('"title":"power"')
    assert out.index("The concrete gains") < energy < out.index("### Power")
    assert out.index("The crane develops") < power


def test_more_sections_than_parts_hold_no_section_to_a_card() -> None:
    """Review of #2696: a section the server did not solve ("convert 15 cm to inches") read
    as part (a) by its place, its 5.91 in against the 30 cm card, and the reply lost every
    card. Sections that are not the parts one for one hold none to a card."""
    reply = (
        "### Conversion\n\n$15\\,\\mathrm{cm} = 5.91\\,\\mathrm{in}$\n\n**Answer**\n\n"
        "15 cm is 5.91 in.\n\n---\n\n" + _BY_REQUEST
    )
    assert not parts_conflict(reply, [r"30\,\mathrm{cm}", "-2"])


def test_a_flight_s_card_is_held_to_the_reply_s_value_of_t() -> None:
    """Review of #2696: the card's asked symbol was the head of the flight's equation
    (``\\tfrac``); it is t, so a reply's own t that differs gets the server's line."""
    from app.modules.physics.fence import _asked

    question = (
        "A ball is thrown at 20 m/s at 30 degrees above the horizontal from the top of a 15 m "
        "cliff. How long is it in the air?"
    )
    _outcome, block = solve_physics_request(question, _SETTINGS, None)
    assert block is not None and _asked(block) == ("t",)
    reply = (
        "**Solution**\n\n$t = \\frac{10 + 19.86}{9.81}$\n\n**Answer**\n\n$t = 2.5\\,\\mathrm{s}$"
    )
    assert "verified answer is" in validate_physics_fences(
        reply, verified=block, user_text=question
    )
