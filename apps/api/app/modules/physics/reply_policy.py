"""Physics prompt hints. A physics turn must not be told it is doing math."""

from app.services.stem.workout import PHYSICS_WORKOUT_PROMPT_SHORT

# The app draws its physics pictures, or none: "Draw the pattern of the electric field around
# a positive charge" came back as slashes in a code block, a table of arrows and a Mermaid
# flowchart (live, 2026-11-16). Whatever the situation, a picture the app does not draw is
# said in words; a drawing of the reply's own reads as broken rows of symbols on the phone.
PHYSICS_NO_SKETCH = (
    "Never draw a physics situation yourself (a field, a circuit, rays, forces, a wave): no "
    "sketch in characters or a ```text block, no table of arrows or slashes, no Mermaid, no "
    "SVG, unless the user asks for that format. When the app draws no picture, say in words "
    "what one would show: which way the lines or arrows point and where they crowd."
)

PHYSICS_INTENT_HINT = (
    "Physics answers:\n"
    "  - Do not describe the work as math, algebra, "
    "or solving equations.\n"
    "  - When verified results appear in a [BEGIN VERIFIED PHYSICS] block, use "
    "those exact numbers and units. Do not recompute. If no verified block is "
    "present, do not claim verification.\n"
    "  - Never mention a system block, SymPy, or that a diagram will be attached.\n"
    f"  - For a concrete calculation: {PHYSICS_WORKOUT_PROMPT_SHORT} Equations in inline `$...$`.\n"
    "  - Do NOT emit ```answer, ```graph, ```simulation, or ```geometry.\n"
    "  - A trajectory is only for kinematics, projectile motion, or spring and "
    "pendulum motion. Every other answer is a number with units.\n"
    "  - If no verified block is present, still put the result under Answer "
    "in inline `$...$` with units. Never end on that heading. If there is no "
    "unique result, say what is missing "
    "instead of a blank Answer.\n"
    "  - Never join several transformations into one math row."
)

PHYSICS_SHORT_HINT = (
    "Physics in SHORT mode: give the result once, with units, in inline `$...$`. "
    "Do not describe the work as math. When a [BEGIN VERIFIED PHYSICS] block is "
    "present, use those exact numbers and do not recompute. Do NOT emit "
    "```answer, ```graph, ```simulation, or ```geometry. Never mention a system "
    "block or that a diagram will be attached. If no verified block is present, "
    "do not claim verification."
)

# A change is final - initial, and a result keeps the sign its own formula gives: the owner
# saw a working end at Q = -7700 J under a card of 7700 J (2026-11-20).
PHYSICS_SIGNS = (
    "A change is final minus initial ($\\Delta T = T_2 - T_1$), so heat a body gives out "
    "comes out negative from $Q = mc\\Delta T$. Keep the sign a result's formula gives on "
    "the Answer, with a word for what it means ($Q = -7700\\,\\mathrm{J}$, released); never "
    "reorder a formula to make a result positive. A quantity named for its direction (a "
    "deceleration, how far a body falls) is still a size."
)

PHYSICS_REPLY_POLICY = (
    "Physics reply policy for this request: For a concrete calculation: "
    f"{PHYSICS_WORKOUT_PROMPT_SHORT} Put each value "
    "or equation on its own short line. One reasoning state per row; do not "
    "chain several equals signs. Head the formulas with the governing law's "
    "name before substituting. Do not add a math lesson, tutorial bullets, or Note/Tip "
    "cards. Copy verified numbers and units; do "
    "not recompute them. Honor SHORT by giving less, and DETAILED by showing "
    "the working. For a hint or practice, give a focused hint without the full "
    "solution unless the user asked for it. State the result once, on the "
    "Answer line, and never end on the heading."
)


# The verified result answers only part of the question: "how far does it land and what's
# the max height" was answered with the height, then "Want me to work out the horizontal
# range too?" (2026-11-04), since the policy says to copy the verified numbers.
PHYSICS_PARTIAL_POLICY = (
    "This verified result answers only part of the question. Answer every other part "
    "the question asks yourself, in this reply: work it out from the givens and the "
    "verified values, and check it before you write it. Give every part, in the order "
    "asked, its own heading **Answer (a)**, **Answer (b)**, … with its value and units. "
    "Never offer to work a part out later, and never leave one out."
)


# The owner's ball question (2026-11-25) went straight to I = m(v_f - v_i) and, from the
# column 5 over 2, answered in \hat{i} and \hat{j}; once it wrote -10\hat{i} for 0.5 times -10.
# A textbook works a momentum change in steps a student can check, in the question's
# notation. Said beside the ```worked contract only (``SubjectHints.worked``): a turn a solver
# checked copies the solver's working, which a hint to work it otherwise would contradict.
PHYSICS_VECTORS = (
    "An impulse or a change in momentum is worked in the textbook's steps, never straight "
    "from $\\vec{I} = m(\\vec{v}_f - \\vec{v}_i)$: first the momentum before "
    "($\\vec{p}_i = m\\vec{v}_i$) and the momentum after ($\\vec{p}_f = m\\vec{v}_f$), each "
    "worked out on its own line, then the impulse as their change, final minus initial "
    "($\\vec{I} = \\Delta\\vec{p} = \\vec{p}_f - \\vec{p}_i$); a force only when the "
    "question asks for one, from the impulse and the time it gives ($\\vec{F} = "
    "\\frac{\\vec{I}}{\\Delta t}$), the force on the body whose momentum changed. Write a "
    "vector in the "
    "question's notation: as a column when it writes columns, in $\\hat{i}$ and $\\hat{j}$ "
    "when it writes those, by its size and direction when it gives those."
)

# The symbols the server's own working shows (``notation`` and the catalog), so a reply the
# model writes reads the same as one the server writes: one letter for one quantity in an
# answer. And the g they take (``bodies.SCHOOL_GRAVITY``): a picture drawn with 9.81 under a
# card worked with 9.8 labelled R = 48.33 m beside 48.37 m, and g flipped between replies of
# one chat (STEM round, 2026-12-03).
PHYSICS_SYMBOLS = (
    "Physics notation: write a body's initial and final velocity as $v_i$ and $v_f$ "
    "($v_f = v_i + at$, $v_f^2 = v_i^2 + 2as$), never u and v. In a collision, "
    "$v_{1i}$ and $v_{2i}$ before, $v_{1f}$ and $v_{2f}$ after. A displacement is $s$ "
    "and a distance $d$ (a speed is $v = \\frac{d}{t}$). Kinetic energy $E_k$, potential "
    "energy $E_p$, work $W = Fs$, impulse $I$, pressure $P$. Never use one letter for two "
    "quantities in one answer: beside work $W$, write a weight as $mg$. Take "
    "$g = 9.81\\,\\mathrm{m/s^2}$ unless the question gives its own value, in every reply of "
    "the chat: the app's checks and pictures use it."
)


def physics_prompt_hints(short: bool) -> tuple[str, ...]:
    """The physics pack: the short one in Short style or on a compact turn."""
    if short:
        return (PHYSICS_SHORT_HINT, PHYSICS_NO_SKETCH)
    return (PHYSICS_INTENT_HINT, PHYSICS_SYMBOLS, PHYSICS_SIGNS, PHYSICS_NO_SKETCH)
