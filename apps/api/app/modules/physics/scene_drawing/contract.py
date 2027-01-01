"""The prompt contract that asks a physics reply to describe its scene in a ```draw block.

Added with the field contract (``field_lines.contract``) on a physics turn no solve drew a
picture for. The reply names the scene and the question's values it uses; the server
checks each against the question and draws the scene its solver draws
(``scene_drawing``). A value the question does not state, or a situation the vocabulary
does not hold, draws nothing.
"""

# The scenes a block may name and the values each takes: the reply's contract below, and the
# physics figure read's (``figure_read``), which writes the same block beside the reply.
SCENE_VOCABULARY = (
    '{"kind":"scene","scene":"<name>","values":{"<part>":"<value '
    'with its unit, as the question states it>"}}. Give only values the question states, '
    "never one you worked out, and never a coordinate; the scene uses every value the "
    "question states for its parts, or it is another situation and gets no block. Scenes "
    "and their parts (* the scene "
    "needs it):\n"
    "- free_fall (one body dropped from rest above level ground, without drag): height*, g;\n"
    "- projectile: speed*, angle* (above the horizontal; left out, with "
    '"horizontal": true, when it is launched horizontally), height (of the launch above '
    "the landing ground), g;\n"
    "- incline (a block sliding down a slope with friction): angle*, friction* (the "
    'coefficient), mass, g; with "components": true when the question asks for the '
    "weight's components along and perpendicular to the slope;\n"
    "- atwood (two masses hanging over one pulley): mass1*, mass2*;\n"
    "- collision (two bodies on a line, one initially at rest or both moving the same way): "
    "for an animation before and after impact use this moving scene, not vector arrows. "
    "mass1*, speed1* (of the "
    "moving or faster body), mass2*, speed2 (left out when it is at rest), and "
    '"sticks": true when they stick together or "elastic": true when the collision is '
    "elastic;\n"
    "- pendulum: length*;\n"
    "- orbit (a satellite round a planet): altitude* (above the surface), planet_mass, "
    "planet_radius;\n"
    "- refraction (light entering a material): angle* (of incidence), index* (of the "
    "material it enters), index_from (of the material it comes from, when not air);\n"
    "- lens (one converging or diverging lens): focal_length*, object_distance*, "
    "object_height;\n"
    "- concave_mirror (one concave mirror): focal_length*, object_distance*, object_height;\n"
    "- meeting (two bodies a stated distance apart moving toward each other on one line, "
    "each at a steady speed, until they meet): distance*, speed1*, speed2*;\n"
    "- hanging_spring (a mass hanging from one spring, bobbing up and down): mass*, stretch "
    "(how far its weight stretches the spring), spring_constant, amplitude (how far it is "
    "pulled down or swings), g;\n"
    "- banked_curve (a car on a banked road, seen from behind): angle* (of the bank);\n"
    "- table_pulley (a block on a smooth level table pulled over a pulley at its edge by a "
    "hanging mass): mass1* (of the block on the table), mass2* (of the hanging mass).\n"
    "A circuit of resistors on one supply is its own block: "
    '{"kind":"circuit","arrangement":"series", "parallel" or "series_parallel" (one '
    'resistor in series with a parallel group),"supply":"<the voltage>",'
    '"resistors":["<each resistance, one entry per resistor, every resistor in the '
    'circuit>"]}; a cell with an internal resistance driving one resistor is "series" with '
    '"supply" its emf, "internal":"<the internal resistance>" and that one resistor. A plane '
    "mirror's image is "
    '{"kind":"plane_mirror","object_distance":"<only when the question states it>"}. On a '
    'follow-up ("draw it", "draw the circuit for this") the values are the earlier '
    "problem's, as it states them. Never answer a request to draw, show or animate a thing "
    "or a motion with a Mermaid flowchart or boxes and arrows.\n"
    "Any other situation (two lenses, a projectile landing on a slope or launched "
    "downward, a block pushed or sliding up, a block at rest, a pulley on a slope or with "
    "its own mass, two moving bodies colliding head-on, a 2-D collision, a spring lying "
    "flat or two springs, a wave, a loop, a conical pendulum, a charge in a magnetic field) "
    "gets no scene block."
)

SCENE_DRAW_CONTRACT = (
    "Picture of the setup: when the question is a problem about one of these situations, "
    "always end your reply with one ```draw block describing its setup (one for the whole "
    "question, also when it has parts), whether or not it asks for a picture; the app "
    "checks it and draws the scene. A ```draw block is no drawing of yours: the rule "
    "against drawing a situation yourself stays, and this block is how the app draws it. "
    "Write only JSON: " + SCENE_VOCABULARY
)

# The forces on one body, written by the figure read (``figure_read``): the server draws the
# free-body diagram from its own reading of the question (``physics.force_pictures``) only
# when the forces it reads are the ones named here (``forces``).
FORCES_VOCABULARY = (
    "The forces on one body (a free-body diagram), when no scene above draws its setup: "
    '{"kind":"forces","body":"<the body, one word as the question names it: box, block, '
    'car, ball, crate, lorry, balloon>","forces":["<each force acting on that body, one '
    'word each: weight, normal, friction, tension, push, drag, buoyancy>"]}. A pull by a rope '
    "or a string is tension; an applied push, a driving force or a thrust is push; air "
    "resistance is drag; a fluid's upward push on a body in it (the buoyant force, upthrust) "
    "is buoyancy. Only the forces acting at the moment the question describes, none it does not "
    "state or imply: no friction on a smooth or frictionless surface, no drag unless air "
    'resistance acts. Add "components": true for a body on a slope when the question asks '
    "for its weight's components along and perpendicular to the slope. Two masses over one "
    'pulley, each asked for in its own free-body diagram, are one forces block, "body": '
    '"mass", their forces weight and tension.'
)

# A bar or rod with forces at points along it (moments), checked value by value (``beam``).
BEAM_VOCABULARY = (
    "A bar, rod, beam or see-saw with forces or masses at points along it (moments), its "
    'marks left to right: {"kind":"beam","marks":[{"name":"<the point\'s letter as the '
    'question names it, or empty>","gap":"<its distance from the mark before it, as the '
    'question states it; left out for the first mark>","pivot":true (only the pivot, axis '
    'or balance point),"forces":[{"name":"<the force\'s letter, or empty>","size":"<its '
    "value with its unit as stated: a force, or a mass hung there; or the letter of an "
    'unknown force>","direction":"up" or "down"}]}]}. "at" in place of "gap" is a '
    'distance the question measures from the first mark ("50 cm from P"). A distance the '
    'question asks for is its letter ("x"). A support the bar rests on is a mark with '
    '"support":true (the app draws its unknown force), its forces only a load at it; a '
    'uniform bar\'s own weight is a mark with "centre":true and no "gap" or "at", its weight '
    "its force. A bar supported at its ends has them as its first and last marks, the last "
    'with "at":"<the bar\'s length as the question states it>", or a distance "from the '
    'right end" as its "gap". Never a distance you worked out (a gap to the middle or '
    "to the far end): only the question's own. Only forces "
    "straight up or down: a force at another angle, a couple or two bars gets no block."
)

# Beside a physics message asking to see a picture: the question's own arrows, which the
# server checks one by one and lays out (``vectors``).
VECTORS_DRAW_CONTRACT = (
    "Arrows of the question's own values, when no scene above draws its setup (two bodies "
    "heading for one point or for each other before they collide, never two a stated "
    "distance apart asked when or where they meet, which is the meeting scene; forces on "
    "one point, a "
    "journey in legs, a boat or plane and the current or wind): one ```draw block, "
    '{"kind":"vectors","layout":"bodies" (each body with its arrow, as before a collision) '
    'or "tail" (every arrow from one point) or "chain" (head to tail, legs of a journey),'
    '"quantity":"velocity" or "force" or "displacement" or "momentum","arrows":[{"name":'
    '"<the body or force as the question names it>","size":"<its value with its unit, as '
    'the question states it>","direction":"<as the question states it for that value: '
    "north, south-west, 30° east of north, N30°E, bearing 060°, left, right, up, down, 30° "
    "above the horizontal, a wind from the west; or 90° to <an earlier arrow's name> for an "
    "angle the question "
    'states between them; left out when it states none>","mass":"<the body\'s mass as '
    'stated; bodies only>"}],"resultant":true (tail or chain, when the question asks for '
    'the resultant),"after":"together" (bodies, when they stick together after colliding)}. '
    "Every arrow of that quantity the question gives a direction, never a value you worked "
    "out, and for bodies only their velocities before they collide; the app works out and "
    'draws the rest. A vector the question writes by its components ("A [4 5] N", '
    '"velocity [5 2] m/s") is {"name":"A","components":"[4 5]"}, in place of size and '
    "direction, every written vector of that quantity one arrow."
)

# Beside a physics message asking to see a graph against time: the motion in stages, which
# the server checks and draws (``motion_graph``).
MOTION_DRAW_CONTRACT = (
    "Graph of a motion in stages (speed, velocity, acceleration or distance against time, "
    "including one constant over an interval): prefer this over a generic plot. "
    "List all requested quantities in graphs in one ```draw block, "
    '{"kind":"motion","graphs":["speed" and/or "acceleration", "velocity", "distance"],'
    '"stages":[{"speed":"<a steady speed>","time":"<how long>"}, {"from":"<speed at its '
    'start>","to":"<speed at its end>","time":"<how long>"}]}, every value as the question '
    'states it with its unit; "0" for a stage at rest; a minus sign on a speed the other '
    'way. For uniform acceleration use {"from":"<initial speed>","acceleration":'
    '"<signed acceleration>","time":"<duration>"}. Omit "from" when continuing or '
    "when only acceleration is plotted and the initial speed is unknown. Use "
    '{"time":"<duration>"} to continue at the speed just reached. Never copy a '
    "calculated speed. Every stage needs its time. The app works out every point and every "
    "acceleration and draws each graph asked; one it cannot draw is said under your reply. "
    "The motion of a block sliding down a slope with friction or of an Atwood machine's "
    "masses, from rest, is one block naming the scene instead of stages: "
    '{"kind":"motion","of":"incline" or "atwood","graphs":[each graph asked, by the word the '
    'question uses: "displacement", "distance", "velocity", "speed" or "acceleration"],'
    '"time":"<the span the graphs cover, as the question states it>"}; the app works out '
    "the acceleration and draws each graph, each mass its own."
)

# Beside a physics message asking to see a graph of one law between two quantities: the law
# and the question's values, from which the server works every point out (``relation_graph``).
RELATION_VOCABULARY = (
    "Graph of one law between two quantities, not against a motion's time: "
    '{"kind":"relation","law":"ohm" (current against voltage for a resistor), "boyle" '
    '(pressure against volume at constant temperature), "decay" (the amount left against '
    'time for a half-life), "shm" (an oscillation against time: a spring, a pendulum, simple '
    'harmonic motion) or "heating" (a heating or cooling curve: temperature against the heat '
    'supplied or against time),"values":{"<part>":"<value with its unit, as the question '
    'states it>"},"x":"<the quantity along the horizontal axis>","y":"<shm only: '
    'displacement, velocity or acceleration; left out for displacement>","from":"<where '
    'that axis starts, only as the question states it>","to":"<where it ends, only as '
    'stated>"}. Parts (* the law needs it): ohm: resistance*, x "voltage" or "current"; '
    "boyle: pressure*, volume* (one state of the gas), pressure2, volume2 (the other state), "
    'x "volume"; decay: amount* (the starting mass or activity), half_life*, time (the span '
    'the question states), x "time"; shm: amplitude*, frequency or period (one of them), '
    'time (the span stated), length (a pendulum\'s), x "time"; heating: mass*, start* and '
    "end* (the temperatures), c_solid, c_liquid, c_gas (each phase's specific heat), fusion "
    "and vaporization (the "
    "latent heats), melting and boiling (the temperatures of the changes; water's need not "
    'be stated), power (a heater\'s, for x "time"), x "heat" or "time", every value as the '
    "question states it. A filament lamp, a diode, a gas at any other condition and any "
    "other law get no relation block.\n"
)

# A transverse wave by the values the question states (``illustration.described_wave``).
WAVE_VOCABULARY = (
    "A transverse wave whose wavelength or amplitude the question states: "
    '{"kind":"wave","wavelength":"<as stated, with its unit>","amplitude":"<as stated>"}, '
    "either left out when the question does not state it. A standing wave's harmonics on a "
    'string or in a pipe: {"kind":"standing_wave","holder":"string", "open_pipe" (open at '
    'both ends) or "closed_pipe" (closed at one end),"length":"<the string\'s or pipe\'s '
    'length as stated; left out when no length is stated>","harmonics":[<each harmonic '
    "asked, 1 for the fundamental; at most three>]}."
)

# A picture asked for with no values at all, drawn by the server from school defaults and
# titled an illustration (``illustration``): only what the words say of the setup, never a
# value.
ILLUSTRATION_VOCABULARY = (
    "A request to see a situation that states no values at all (no number with a unit): "
    '"animate two carts colliding and sticking together", "draw a ray diagram for an '
    'object between F and 2F of a convex lens", "draw a transverse wave and label its '
    'wavelength and amplitude", "draw a battery with two bulbs in parallel": '
    '{"kind":"illustration","of":"<projectile (launched at an angle, or horizontally), '
    "incline, atwood, collision, pendulum, lens (a converging lens), concave_mirror, "
    'banked_curve, table_pulley, circuit or wave>"} with only what its words say: '
    '"sticks": true or "elastic": true (collision; neither said, no block), "horizontal": '
    'true (projectile), "frictionless": true (incline), "object": "beyond 2F", "at 2F" or '
    '"between F and 2F" (lens, concave_mirror; anywhere else, or not said, no block), '
    '"arrangement": "series" or "parallel", "parts": "bulb" or "resistor" and "count": '
    '<how many> (circuit), "wave": "transverse", "longitudinal" or "standing" (wave). A '
    "body thrown straight up or down, a diverging lens, a convex mirror, refraction or any "
    "other situation gets no illustration (refraction with its stated angle and index is the "
    "refraction scene above); a standing wave's harmonics are the standing_wave "
    "block, its length left out. The app draws it with typical values and titles it an "
    "illustration. Never use it when the question, or the earlier problem a follow-up "
    '("draw it", "show the ray diagram") is about, states a value with a unit (a lens\'s 2F '
    "mark and a count of parts are no values), even one value: then the block above that "
    "holds its values, or null."
)

# How a reply speaks when it describes a picture: the app shows it, or says it could not.
DESCRIBED_PICTURE_SPEECH = (
    "Never write that a picture, animation or graph is here, shown or coming, never "
    "mention the ```draw block or what the app may or may not show, draw or have (no "
    '"the app has no scene for this"), never say you cannot draw, show or animate it, '
    "never offer code (Python, matplotlib) or a flowchart to draw or animate it, and never "
    "offer to draw a picture the message asks for: the app draws the picture or animation "
    "or says in one line that it could not. When the question states no values, never "
    "make up numbers for it: explain it in symbols, as the app draws it with typical "
    "values of its own, titled an illustration. Where a "
    "part asks for a picture, give what it shows (each force with its size and direction, "
    "each graph's shape and its values) in words, as a caption beside it, with only the "
    "values the problem it pictures states or its working found: never a value from "
    "another problem in the chat."
)
