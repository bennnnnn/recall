# Recall physics pipeline

Server-side extractors and pure solvers verify physics. The app shows the result; it never
solves physics on-device. A physics answer is either right, with its working, or declined to
the model, unverified. A plausible wrong number is the one outcome the pipeline is built to
prevent.

Code: `apps/api/app/modules/physics/`. Math hands physics over at subject detection
(`services/subjects/dispatch.detect_subject`) and shares no algorithm with it.
Physics has its own switch, `physics_enabled` (on); off, a physics question is the model's,
unverified, while maths keeps `math_tools_enabled`.

## Pipeline

```mermaid
flowchart LR
  message[User message] --> gate[needs_physics]
  gate --> read[fold_scientific + normalise]
  read --> prepare[prepare_physics_request]
  prepare --> extract[Extractor chain]
  extract --> complete[complete_physics_intent: accountability + asked quantity]
  complete -->|intent| solve[Solver: pure arithmetic]
  solve --> block[Block: ask guard, asked unit, plain + typeset answer]
  block --> direct[Given / Required / Formula / Substitution / Answer]
  extract -->|none| model[Model, with the unverified physics note]
  complete -->|declined| model
```

1. **Gate** (`extract.needs_physics`). The gate fires on a verified template's cues, on
   advanced physics vocabulary, or on a digit-free named-body question ("escape velocity of
   Mars"). Words that are ordinary English count only beside a value of their kind:
   - "battery", "circuit" and "resistance" need an electrical value;
   - "momentum", "collision", "impulse" and "recoil" need a mass, a velocity or a force.

   A complete reading that no single law fits is a cue too: a trip in two stages, a chase
   that closes a gap, and two legs walked at right angles.

   The gate runs on every chat turn, so it is linear-time, cached per text, and reads only
   the head and tail of a long message (4,000 characters in all, up to 20,000). Every
   module-level physics regex is checked for linear time against adversarial text in
   `test_physics_detection_speed.py`.
2. **Read markup and numbers.** A question pasted in LaTeX is read as its plain text first
   (`services/stem/latex_markup.py`, shared with chemistry): `\(q_1 = +2.0 \, \mu\text{C}\)`
   is `q_1 = +2.0 μC`, `\(R_1 = 4.0 \, \Omega\)` is `R_1 = 4.0 Ω`, `\frac{\text{m}}{\text{s}^2}`
   is `m/s^2`. A text run, a space command, a Greek letter or sign by its command, a braced
   script, a fraction and a root are written plain; a command it does not know is left as
   written. The model still sees what the student typed. Unread, five pasted questions
   whose plain twins were verified went to the model (phone test 2026-11-11).
   Numbers (`services/text/number_text.py`): `2 × 10^-6`, `2x10^-6`, `2·10⁻⁶` and
   `2 \times 10^{-6}` are all one number, folded to `2e-6` before anything scans the text.
   Without that, "2 × 10^-6 C" was a charge of −6 C. `numbers.py` then expands every literal
   to a plain decimal, or refuses a malformed one. A number written in words, a scale word
   or a fraction word beside a unit ("ten metres", "1.5 thousand metres", "two point five
   metres", "half a second", "one second later") is never read: the question declines
   (`spelled.py`). Skipped, "dropped from ten metres onto a 1 m table" fell 1 m; read, the
   words went wrong in more ways than right. "A second ball" and "the one on the left" are
   no quantities.
3. **Extract** (`extract.py`, `registry.py`, `extractors/`). An ordered chain of extractors
   (`registry.PHYSICS_EXTRACTORS`) runs; the first to match returns a `PhysicsIntent`. The
   order is load-bearing and commented in place. Each extractor module reads one topic; a
   topic with several named laws keeps them in a table tried in a fixed order
   (`fluid_laws.py`, `thermal_laws.py`, `modern.py`).
   Extraction reads at most 4,000 characters, and the result is cached per text.
   A trip in two stages ("reaches 11 m/s in 2.2 s from rest and holds it to the finish",
   "speeds up, cruises, then brakes to a stop") is read whole by `extractors/two_stage.py`;
   no other extractor may answer its first stage alone. `extractors/relative_motion.py`
   reads a chase (the chaser's speed is written before "chasing", the target's after it,
   and the chaser must be the faster) and two legs along compass axes ("3 km east then
   4 km north", answered with its bearing). An extractor's law whose catalog result is not
   the asked quantity gives way to the binder.
   When every extractor declines, the **binder** (`binding.py`) reads the question straight
   into a catalog operation, the law's own result or, when the question states that result,
   whichever of its inputs is asked (below). Its engine is subject-neutral and shared
   (`services/law_binding`: the spec types, the givens scanner, the word windows, `fit`
   and the expression evaluator); physics brings its unit table (`givens.PHYSICS_UNITS`),
   its settings (`binding_values`) and its constants (`constants.py`, named for expressions in
   `expression.PHYSICS_NOTATION`):
   - every stated value fills one input of its dimension. Two inputs of one dimension (u
     and v) are told apart by the word just before the value ("from", "to", "initial",
     "reaches") or just after it ("100 turns on the primary"). Inputs that play the same
     part (two capacitors in series) are filled in the order stated;
   - unstated inputs come from phrases ("from rest" is u = 0, "horizontally" is θ = 0,
     "string" makes a resonance n·v/2L) or settings (g; the mass or radius of the planet the
     question names; the charge or mass of the particle it names; water's c and density
     when water is the only substance named; sea-level pressure). A stated value always
     beats a setting;
   - an input that `needs_words` takes a value only when its words name it: an object's
     density is not the fluid's, a tube's diameter is not its radius, and "at 20 °C" is
     not a temperature change;
   - **a value named as a quantity is that quantity** (`services/law_binding/labels.py`):
     "an amplitude of 0.1 m", "a period of 2 s", "4 s per cycle", "a wavelength of 200 km",
     "an average speed of 12 m/s" fill only an input that is that quantity, one the catalog
     names for it or whose words name it. Read by dimension alone, a spring's amplitude and
     period filled v = d/t, 0.05 m/s for v_max = 2πA/T = 0.314 m/s, and so did a wave's and
     a pendulum's (audit 2026-11-13). A duration said "over a period of 5 s" or "for a short
     period of 10 s" names nothing, and a qualified amplitude ("peak-to-peak", "double") is
     no A. A value a verb puts "by" or "through" beside a value of its kind stated before
     it is a change of that value ("at 20 m/s it reduces its speed by 5 m/s", "a gas at
     27 °C is heated through 100 °C") and fills only a Δ input; read as the end it gave
     −7.5 m/s² and 124 kPa (review 2026-11-13). With nothing of its kind before it ("its
     extension increases by 2 cm under a 4 N load") it is the law's own value, as ever. An
     extractor's law is held to all of it too (`law_refusals.py`);
   - **a quantity takes only values it can have** (`services/law_binding/domains.py`): a
     mass, a resistance, a capacitance, an inductance, a density, a stiffness, a frequency,
     an absolute temperature and a named period, wavelength or amplitude are above zero,
     and no body moves faster than light (light's school 3 × 10⁸ m/s is not faster). A
     stated value outside declines: "a −5 Ω resistor across 10 V" was −2 A, verified. So
     does a result outside its kind's range (`solver.solve_physics`): "a force of −10 N gives
     2 m/s²: the mass?" was −5 kg. A velocity, a displacement, an acceleration, a charge, a
     spring's extension, an angular rate and any Δ keep their sign. The decline says why
     (`out_of_range.py`): a stated value outside its range puts "A resistance cannot be zero
     or negative, and the question gives -5 Ω" in the prompt, and the reply says so, works
     nothing out and gets no ```worked block (told only that nothing verified, the model
     answered −2 A, live round 2026-11-14); a result outside it depends on the signs as
     read (a braking force given as a size beside a deceleration written negative), so its
     note asks the reply to check them. A result that says its case does not happen
     (`Binding.negative_means`, `NoSuchCaseError`) is the third note: a negative tension
     at the top of a vertical circle is a string gone slack, a negative normal force at a
     hump's crest a car off the road, and the note gives that as the answer, with no
     ```worked block and no card (`result_without_a_case`). A top the motion is said to reach ("reaches a
     maximum height of 20 m") is a result of it, never a launch height (`stated_peak.py`):
     beside a stated launch speed it is read out of the question and checked against the
     top that launch gives, and values that contradict each other ("thrown straight up at
     10 m/s reaches a maximum height of 20 m": 10 m/s rises 5.10 m) have no answer as
     written, so the reply says so and no card certifies one reading of them (P59, live
     round 2026-11-21, verified t = v₀/g from a 20 m ledge). An oscillation's amplitude is its own input (A,
     "amplitude"), never a spring's extension;
   - **a share of a decaying sample** is what is left ("25% remains", "decayed to 25%") or
     what went ("75% … to decay", "loses 75%", "has decomposed"), which leaves 1 − p
     (`decay_share.py`), however it is written (75%, 3/4, 0.75; a share in words declines
     with every number in words). "75% of a sample to decay, half-life 10 years" was 4.15
     years for 20; a share the words call neither ("75% of the sample") declines. An asked
     share is read the same way: "what percentage has decayed after 2 half-lives?" is 75%,
     never the 25% left (`catalog/decayed.py`);
   - values listed after "and" share the words before the list ("at 100 kPa and 300 K"),
     and the words after a value stop at the first connector ("300 K is heated to 450 K"
     names 450 K, not 300 K). A rate in rad/s or rpm fills only an angular input, never a
     frequency in Hz;
   - a speed written onto c ("0.8c") is the speed of light, so relativity binds without
     the word "relativistic", and a car at 20 m/s never gets a Lorentz factor;
   - an operation's `excludes` words rule it out: a discharge is not a charging;
   - the filled inputs must be exactly a set the operation's solver answers from;
   - a law that holds only in a range says so in `requires`, expressions in its inputs that
     must come out positive. A rope steep enough to lift the crate leaves no normal force
     for friction (`m*g - F*sin(angle)`), a capacitor never discharges below zero, and an
     electron accelerated past 2% of its rest energy is not classical. Out of range, the
     law declines instead of answering;
   - light that strikes, hits or enters a medium, read alone, came from air (n₁ = 1), and
     an angle "to the surface" is 90° less than the angle of incidence. Light that starts
     inside the glass or water does not take air's index; light "travelling in air" does.
     Snell's two angles give n = sin i / sin r with the angle of incidence read by its
     words, whichever is stated first, each said from the normal or the surface (an angle
     said from neither, "strikes a block at 30°", declines), and only for light from air:
     light that leaves the glass, or an index below 1, declines (0.667 for glass, read as
     entering it). "In air" in the ask is where the asked angle is, never the light's
     start. A wavelength stated inside the medium, or asked in air, is not λ/n's, and
     λ = c/f is the vacuum's: beside a refractive index, both decline;
   - the mass of what orbits a body or stands on it is never the body's mass. A central
     mass `M` is named by its body ("a planet of mass 6e24 kg") or is the named body's own;
     "a 500 kg satellite", "a 70 kg astronaut" fill the orbiting body's `m_body`, which
     no orbit or surface-gravity result depends on (`bodies.ORBITING_BODY_WORDS`). Read as
     M, a 500 kg satellite round Earth orbited at 6.9e-8 m/s for 7.55 km/s. The force
     between two bodies still takes both masses. The body is the one after "orbits",
     "around", "orbit of" or "the surface of" when more than one is named
     (`bodies.central_body`); one that orbits ("The Earth orbits the Sun") never is, and a
     body the table has no numbers for (Venus) declines. mgh declines for an orbit or a
     height past 1% of Earth's radius, and for any question that says "spring" or
     "elastic", where a stated length may be a stretch, not a height (a spring launching a
     ball to a stated height goes to the model too). A planet left unnamed ("on a planet", "another
     planet"), a planet with no agreed g (Venus, Saturn) and any moon but ours ("a moon of
     Jupiter", "Saturn's moon", "Ganymede, the largest moon", `bodies.names_another_moon`)
     have no school g: a solve that takes one it was never told (Earth's, the Moon's,
     Mars's: Europa had the Moon's 1.62, Phobos Mars's 3.71) declines, one that states g
     or is solved for it stands. Only "the Moon" (or "Earth's moon") has the Moon's g. A
     fall's a = -g declines beside a stated height and time ("dropped from 20 m, takes
     4 s": g is 2h/t², not -9.81 m/s²);
   - **A question never asks for a value it already states** (`services/law_binding/roles.py`,
     `asked_end_check.py`). An ask that names an end of the change ("its starting speed",
     "the original volume", "how fast was it going at first") is answered only by a law
     whose result is at that end, and no stated value of the asked kind fills that end's
     input. "A car is going 30 m/s after accelerating at 4 m/s² for 5 s. What was its
     starting speed?" was verified as v = u + at = 50 m/s; it is u = v − at = 10 m/s. Ends
     are read from the catalog's own words ("initial", "final", "new" in an input's
     `words` or a law's `asks`) and a subscript 0 (v₀). A law the ask names whose result is
     the other end gives its place to its counterpart, the law of the same kind and result
     at the asked end (v = u + at to u = v − at, Charles's V₂ to V₁, T₂ = T₁ + Q/mc to
     T₁). Every reader is held to it: the extractors, the binder and each chained law;
     an unmarked ask ("what is its speed?") is unchanged. Words that name the end of an
     input another value already filled decline ("compressed to 2 L at 300 kPa. Its
     initial pressure was 100 kPa").

   - **Any unknown** (`services/law_binding/inverse.py`). A law written as arithmetic is
     solved for whichever of its inputs the question asks, from its stated result and the
     rest: "an engine does 400 J of work with a force of 80 N. How far?" is W = Fs solved
     for s, and "a density of 2.5 g/mL: the mass of 40 mL?" is m = ρV. The law is named by
     its result written beside a value of its kind in the law's own words ("400 J of work",
     "a density of", "the work done on the cart is"), the asked input by its kind. A word
     of the law elsewhere in the sentence names nothing ("rises in a capillary tube of
     diameter 1 mm" states no rise), a result at one end of a change is named only by that
     end's words (Boyle's P₂ by "new pressure", never by "initial pressure"), and a
     direction another catalog law gives from the same quantities is that law's, with its
     own checks (F = ma is `net_force`'s, which sets "a spring" aside). A question states a
     result as a size ("gives out 36000 J of heat", "40 N in the opposite direction"), so a
     law that prints its result as a size (`negative_detail`) is never solved for an input,
     and any other only when the result's sign changes the answer's sign alone, never its
     size (`inverse_of`): s = W/F is 5 m however W is signed, while T₂ = T₁ + Q/mc read a
     block cooling from 80 °C as ending at 120 °C. SymPy rearranges
     the law's own expression (one solution, positive quantities, or none), in the SymPy
     pool with the turn's other readers, once per law and input; the working shows the
     law, then `Solve for $s$` over the rearranged form. The answer is put back into the
     law and must give the stated result. Only a question no law answers as its own
     result is read so. A law solved by hand is not: resonance (n·v/2L) keeps its
     whole-number and odd-harmonic checks in its solver, so "third harmonic at 150 Hz:
     the wave speed?" is still the model's. Its ends are read once, for the law and the
     waves extractor alike (`catalog/waves.STANDING_ENDS`), and checked only when they are
     unmistakable: a pipe or tube closed or open at one end, closed-open, a stopped pipe or a
     bare "closed pipe" (right after an article or a length, "a closed organ pipe" too) is
     n·v/4L with odd harmonics only; a pipe open or closed at both ends, open-open,
     closed-closed, "an open pipe" or "an open organ pipe", a string or wire fixed or clamped at both ends or
     said no more of, and a rod free at both ends or with free ends, n·v/2L. Any other
     wording of an end ("one of its ends", "the other end being free", "stopped at a fret",
     a pulley at one end) gets no checked answer, and the model's own answer stands: every
     round of phrases found a new wording (a pipe "closed at one end" was 283 Hz for
     141.7 Hz when only "closed pipe" counted; reviews of #2782 and #2819).
     A law the question's own words rule out (its
     cues unsaid, a word it excludes said) owns no direction: capacitors in series say
     nothing about two in parallel. Inputs that play the same part (two lenses in contact)
     are one unknown, solved for once.
   - **A result stated is never a part** (`Binding.result_labels`). A value labelled as a
     combination's result ("a total power of 3 D", "an equivalent capacitance of 3 µF", "a
     resultant speed of 5 m/s", `law_binding.words.COMBINED_RESULT`) or as a
     transformer's output voltage is the law's result, so the part asked is the law
     solved for it: "a total power of 3 D, one lens is 2 D: the other?" is 1 D, where the
     sum read as a lens was 5 D. The ask's own words label nothing ("find the total
     capacitance of a 4 µF and a 6 µF capacitor"). However the whole is worded ("together
     they have 10 µF", "the pair has 5 D"), a question that asks for a part ("the other",
     "the second", "each", `ask.asks_for_a_part`) is never answered by a law that adds its
     like parts (`asked_end_check.asks_a_part_of`), resistors included: that law solved
     for a part answers, or nothing does.
   - **Relativistic addition reads frames** (`frames.py`): it answers only when one
     stated speed is relative to a mover ("0.8c relative to the ship") and the question
     does not ask in the mover's frame. "Seen from Earth a probe moves at 0.95c; the ship
     at 0.8c: its speed in the ship's frame?" was 0.994c for 0.625c.
   - **A lift's floor or scale pushes m(g ± a)** (`catalog/lift.py`), with the direction
     said outright ("accelerating upward", "a downward acceleration"); a lift that
     decelerates or a direction after the value declines, where up was the default. In a
     lift the weight and m = F/a are not the law, and m = F/a also sets aside a weight,
     friction that acts, a slope, a spring and a pull up against gravity: "60 N with
     μ = 0.2 gives 1 m/s²" was a 60 kg box for 20.3 kg (`net_force.py`), unless the
     question calls the force the net one. The weight's g is a value its words name as
     gravity ("g moon = 1.62 m/s²", "a gravitational field of"), never the body's own
     acceleration, however it falls ("a skydiver falls with an acceleration of 6 m/s²").
   - **A transformer's law is asked by its secondary** ("secondary voltage", "output
     voltage"): a bare "voltage" also asks the primary ("what voltage is supplied?"), and
     handed back 0.6 V for 240 V.
   - **½mv² is classical and translational**: it, and √(2gh), set aside a body that
     spins as it rolls (`motion.rolling_body`: a sphere, a hoop or a ball, never a car
     rolling along). `rolling_body_kinetic_energy` and `rolling_drop_speed`
     (v = √(2gh/(1 + k))) answer for a named shape: 5.29 m/s for a solid sphere down 2 m,
     where √(2gh) said 6.26. A translational energy asked is ½mv² still. ½mv² holds below
     8% of c, its speed below half a percent of the rest energy (an electron's 8.2e-14 J
     went 4.24e8 m/s, faster than light).

   Anything short of one operation with one way to fill it declines. That includes a value
   no input takes, two values for one input with no word to tell them apart, a value the
   words mark as the asked result ("reaches 18 m/s" when the speed is asked), and an asked
   word that labels a value of another kind ("my weight is 70 kg"). A binding fit is also a
   physics cue for the gate.
   Before any extractor reads the question, two kinds of sentence are read out of it:
   - **A claimed result is never a given** (`claims.py`). "I got 19.8 m/s for its impact
     speed", "my friend says it hits at 19.8 m/s" and "Does it hit the ground at 19.8 m/s?"
     state a value to check. Read as v₀, the first was answered 28 m/s; the student was
     right. The claimed value is taken out, and when the claim was the only ask it becomes
     one: the quantity it names ("What is the impact speed?"), or the kind of its unit
     ("I got 48 A" asks for a current).
   - **A side question keeps the main one on Earth** (`bodies.side_questions`). "Would it
     be different on Mars?" and "also tell me how this changes on the Moon" name a body,
     mark a comparison and state no value. Read as the setting, Mars's g answered the
     Earth question 12.2 m/s for 19.8. A body named in the main question still sets g.

   A text that asks nothing ("A ball is dropped from 80 m.") is not solved: an extractor's
   default would pick the question. Nor is a bare "what if it's dropped from 80 m?", which
   asks the thread's question again. A collision stated alone still has its one outcome.
4. **Complete** (`request.complete_physics_intent`). Every intent passes two checks before it
   is solved:
   - **Numeric accountability** (`accounting.py`). `givens.scan_givens` lists every stated number with
     its unit and dimension. A solve is refused when it leaves a stated value unbound whose
     dimension it uses — "a KE at 3 m/s and at 4 m/s" binds one speed and would answer half
     the question. A stated force, speed, length or angle of a kind the solve never uses is
     refused too: those set the situation. A 30 N push up a slope, a car's speed and the
     radius of the hump it crosses, a rolling sphere's radius were each left out by a law
     that answered another question. A length that only gives an object's size ("a 1.8 m
     tall man") is the exception. A value of any other kind is a distractor and stays
     allowed (a ball's mass in free fall). So are values the extractor derived by adding or
     subtracting givens (ΔT = 80 − 20), a count of identical resistors ("three 9 Ω
     resistors" are the 3 Ω a parallel bank binds), a direction sign, and a stated g. A
     stated coefficient of friction above zero is never a distractor for a law of forces or
     accelerations: friction acts, so such a solve that takes no μ declines, unless the
     question sets friction aside or calls a force the net one. ½mv² of a sliding box
     takes none.
   - **Asked quantity** (`ask.py`). The question's ask is read independently of the
     extractor, as dimensions, and kept on `PhysicsIntent.asked`. A quantity asked alone
     ("… amplitude 5 cm. max speed?") is an ask: unread, it was answered with the period.
     So is the unit the answer is wanted in ("in kWh", "the gauge pressure in psi at a
     depth of 10 m"), kept on `asked_unit`. A count of things ("how many turns") and an
     atom's level ("to which level does it fall?") ask a pure number (`ask_numbers.py`),
     never the force on a wire or the photon's energy they were answered with; a count in
     a unit ("how many kWh") or each second ("photons per second") is not one.
5. **Solve** (`solver.py`, `solvers/`, one module per topic). Pure arithmetic in SI, through
   Pint (`_params_in_si`). Quadratics use the cancellation-free closed form. The one SymPy
   step is a law's rearrangement for an asked input (step 3), run in the SymPy pool.

   Incline extraction retains equilibrium and kinetic motion direction. Static friction
   is the force needed for equilibrium, bounded by `mu_s*N`; it is not automatically that
   maximum. For an already sliding block, downhill-positive acceleration may be negative,
   and uphill motion reverses the friction direction. Without the moving body's initial
   speed the solver emits a force diagram rather than inventing a path from rest.

   SUVAT reads a lone speed stated after the change as the final one: "reaches", "ends at",
   "is then going", "going 30 m/s after accelerating for 5 s", "After braking for 4 s it is
   moving at 8 m/s". Read as u, the car going 30 m/s after 5 s at 4 m/s² had covered 200 m,
   not 100 m. A speed "from" or "at" which the change happens stays its start ("After
   braking begins, a car moving at 20 m/s ..."), and "now" or "then" marks the end only
   once the change is said ("is now travelling at 15 m/s. It accelerates ..." starts at 15). SUVAT retains distance versus displacement. A reversal's travelled distance sums both
   portions of the path; a displacement remains signed. Its distance graph is cumulative
   and cannot decrease. A speed request uses the magnitude of the signed velocity for
   both the result and the graph. For a final velocity from a length and acceleration,
   the working labels path length as d and signed displacement as s. A position visited
   twice has two velocities, shown with their times. Braking ends at rest, while a
   continuing acceleration can reverse the motion. Inconsistent givens and a negative
   elapsed time decline.
6. **Block** (`block.py`). The block refuses a result unless every asked dimension is among
   the results: a time is never the answer to "what is its speed". It converts results to
   the asked unit, then writes two spellings of the answer:
   - `canonical_answer`: plain text with real symbols (`3.97 × 10⁻¹⁹ J (2.48 eV)`), for
     guards and for readers without math.
   - `display_answer`: LaTeX with upright units (`3.97 \times 10^{-19}\,\mathrm{J}`), for
     the answer card.

   **Cross-check** (`cross_check.py`, `physics_cross_check_enabled`). On a chat turn the
   block's values (`answer_values`, `answer_units`) are held to a second reading of the
   question: a model writes it down as maths and the server solves it
   (docs/FORMAL_READER.md). A reading that contradicts them drops the block, and the turn
   is the model's own, unchecked; one that agrees, or none within `cross_check_wait_seconds`,
   keeps it. For a disputed motion calculation the model receives the physical
   constraint to reconsider, without either numerical result. Casual wording the readers
   misbind ("slowing down at 3 m/s^2" as +3, "ends up
   going 15 m/s" as the start) no longer reaches a checked card.
7. **Respond** (`direct.py`). A complete verified request returns Given / Required / Formula /
   Substitution / Answer without waiting for the model. The law's heading holds its base
   form, then a rearrangement for the unknown as a step: `Solve for $t$`, then
   `$t = \frac{d}{v}$` (never a "rearranged for" note). A symbol the law works out from
   the givens (ΔT = T₂ − T₁) is no unknown solved for: it is the note above the law written
   in the givens (`with ΔT = T₂ − T₁` over `Q = m c (T₂ − T₁)`), and a form that drops a
   right angle says so (`with θ = 90°` over `τ = F d`); a form that is the law rearranged
   follows it with no note (`formula_rows.py`). Two forms with one left side always read as
   one law (`law_binding/same_law.py`, both evaluated, never solved): the base written
   another way (`h = gt²/2` under `h = ½gt²`) is shown once, a hundred times the base says
   `as a percent`, the base with a symbol at 0 says so (`with h₀ = 0`), and a form that gives
   another number for the question's givens (a train that stops before the time asked)
   replaces the base, which does not hold there. A step the substitution takes for granted
   is shown before it: `n = t / T½ = 20 days / 5 days = 4` above `N = 80 / 2⁴`
   (`law_steps.py`). A given not in SI is followed, on its row, by the value the
   substitution uses, every side equal: `λ = 500 nm = 500 × 10⁻⁹ m = 5 × 10⁻⁷ m`,
   `q = 3 µC = 3 × 10⁻⁶ C` (`given_rows.py`; until November 2026 the factor followed the
   unit, `3 µC × 10⁻⁶`, which read literally is 3 × 10⁻¹² C). A solver that works in the
   written units (150 km in 2 h, a half-life in grams and days) gets no conversion.
   **Required** names what is asked (`T (period)`): the glossary's word, the name of the
   law's result (`law_nouns.py`: written for a reader, `de Broglie wavelength`, never the
   lowercase words a question is matched by), or the word for its symbol in the answer's
   dimension (`asked_names.py`); a result of several symbols names each (`a, T
   (acceleration, tension)`). A stated result gets one
   line above the working: "Your 19.8 m/s is right." Image questions stay on the model
   path, and so does a reply the verified result is only part of (`parts.py`): a question
   in labelled parts or several questions the result does not all answer ("(a) how long …
   (b) how fast …"), a second joined quantity ("the deceleration and the braking force"),
   a side question on another body, a yes or no about a value, and a statement with no
   question. The model writes those around the verified block, so no part is dropped.
   An instant reply that answered (b) alone left (a) unanswered. The word rules miss asks
   they have no pattern for ("the frequency heard as it approaches, and as it moves away",
   "the angle of the first-order maximum and the highest order", live round 2026-11-21), so
   the turn's read counts the separate results a message asks for (`decision/decider_read.ASKS_QUESTION`,
   measured by `tests/behavior/asks_count_eval.py`): when it counts more than the verified
   block answers, the instant reply gives way, the block is marked partial and the model
   writes the rest around the same card (`chat/asks_turn.py`, the adapter's `answers_part`);
   a reply the model streams around the card is told the same, in every subject (the ladder's
   height and angle, QA chat 2026-12-09), and the card lands under its own part.
   Only a message whose asking sentences join more than one thing waits for the read, at
   most `live_read_wait_seconds`; a late read keeps the instant reply. A SUVAT question in parts
   ("find (a) its final speed and (b) the distance") is answered whole.

   **Every ask, laws chained** (`chain_solve.py`, on the shared `services/law_binding/chain`).
   A question the one-law read answered only in part, or not at all, is read for every
   quantity it asks (`ask.asks`, across every asked clause; two nouns with nothing listing
   them apart are one quantity, "the kinetic friction force"). Each ask is answered by a
   catalog law its words name, filled from the stated values and the values earlier laws
   worked out: "72 km/h, stops in 4 s: the deceleration and how far" is a = (v − u)/t, then
   s = ½(u + v)t. A law missing one input may have it worked out first by another law of
   its kind (two steps at most). A value carries from one law to the next only when both
   declare that same variable (SUVAT's u, v, a, s, t; the vertical-motion laws' g, v₀,
   h₀): a name alone is a law's own. Two laws named alike answer only when they agree, and
   of two that fit, the one that uses more of what the words state wins ("stops in" is
   v = 0, which d = vt never reads). Over the whole chain every stated value must be used
   (`accounting.competing_given_of`), a part that changes the situation ("if the speed
   doubles") declines, and the chain must answer as many asks as the question has. It
   replaces a one-law block only when it answers more parts. One verified part per ask;
   a value a part needed first is worked out inside that part.

   **One quantity at several places** (`place_parts.py`). "The tension at the bottom, top
   and halfway between the bottom and top of the circle" asks one quantity three times: the
   asking sentence's list of places (after "at", "on" or "in", joined by commas and a last
   "and" or "or", one of them a place a catalog law is cued by) counts as that many asks
   (`parts.asks_count`). Each place is the question again at that place alone, solved by a
   law written for it (a vertical circle's bottom, top and side), each a different law, as
   one question in parts. A place no law answers (the slack rope at the top below √(rg))
   leaves the whole question to the model, so the bottom's card never stands for all three.
   Each place's law takes the speed at its own place (`place_laws.py`): a question that
   names another place ("it passes the bottom at 8 m/s … the tension at the top") and never
   says the speed is steady is the model's, never m(v²/r − g) with the bottom's speed.
8. **Finalize** (`fence.py`). The model's answer and visual fences are dropped, and the
   solver's are appended; the card carries the server's `verified: true` line, the only
   thing the phone draws a green check for. A reply that answers and then offers more
   ("Want the max height too?") keeps the card and scene; only a reply that asks instead
   of stating any result goes without. A final value in the prose that differs from the
   verified one at the precision the reply wrote it (`R = 20.4 m` against `35.3 m`; `20 m/s`
   agrees with 19.8) means the two read the question differently, and which reading stands
   depends on where the card's came from (`fence.read_from_their_words`):
   - a typed reader (an extractor, the binder, a chain of catalog laws) read the student's
     own words: the card and its scene stand, under one line, "The correct answer is …".
     A model writing F = 3800 N for a 1200 kg car brought from rest to 20 m/s in 8 s no
     longer drops the server's 3000 N (owner, 2026-11-13, with the audit's wrong typed
     readings fixed: a typed reading that is wrong must not exist);
   - a follow-up's rewritten problem or a scanner photo's reading: that reading is the one
     in doubt, so the reply's value stands in a card with no check, and the scene goes
     (#2420).

   A model-written `simulation` is never shown on a turn without a verified physics block.

## Adding a law

A law the binder can read needs one catalog entry (`catalog/`) and no extractor. The
catalog is also the one list of operations: every `PhysicsIntent` is checked against it
(`catalog.check_intent`) when it is built. Each catalog file is one topic (`optics.py`,
`astrophysics.py`, `machines.py`); a new law goes into the file of its topic. An entry needs:
- `variables`, with `words`, `implied` phrases or a `fallback` where the question may name a
  value without a number;
- a `Binding`: the phrases that ask for the result, the result's unit, every set of inputs
  the solver answers from, and cue words when the numbers alone cannot show the situation
  ("horizontally", "pulley");
- `requires`, when the law holds only for some inputs: each expression must come out
  positive, or the law declines;
- for a law that is plain arithmetic, an `expression` (`"(F - mu*m*g)/m"`), with a variant
  per other input set. `services/law_binding/expression.py` evaluates it by walking a checked tree, and prints
  the rearranged formula and the substitution from that same tree. Nothing is executed.
  The expression is also every other direction of the law: SymPy rearranges it for an
  asked input (`law_binding.inverse`), so a law needs no second entry for m = F/a.

`test_physics_binding.py` solves every promised input set with sample values and checks the
result units the binding promised, so a binding cannot promise what its solver refuses.

An expression's answer is in SI unless every given of the result's kind shares one unit:
4 µF and 6 µF in series are 2.4 µF, and a 40 cm radius of curvature gives a 20 cm focal
length. Temperatures in °C give a temperature in °C (two waters mixed at 80 °C and 20 °C
reach 44 °C), and a change of temperature stays a change: a rise of 50 °C is 50 K, never
323 K. A question's units also carry over by context (`answer_checks._in_context_units`).
A gas stated in litres or atmospheres, a chemistry class's units, gives a volume in L and a
pressure in atm. A rate from times that share one unit is per that unit: a 5-day half-life
gives 0.139 1/day. The conversion is the last substitution row, as for an asked unit ("in
kWh"). A number written onto an element is an isotope's label, not a given ("carbon-14"). A law whose inputs are roles rather than kinds stays an extractor: Doppler
(`extractors/doppler.py`) reads who moves, toward whom, and a stated speed of sound.

A law that needs an extractor still starts as its catalog entry, which is its identity (the
`PhysicsIntent` check reads it). Then:
- the extractor goes into the file of its topic in `extractors/` and into
  `registry.PHYSICS_EXTRACTORS` at the place its order comment allows, with its cue words in
  that file's `_CUES` / `_CUE_RES` so the gate sees it;
- the solver: an `expression` needs none (`solve_expression` claims it); otherwise the kind's
  solver in `solvers/` answers the operation, and `solver._claim_solvers` refuses two solvers
  for one operation or an operation with none;
- shared readers live in `extractors/`: `stated_values.py` (a value with its unit, a labelled
  value), `unit_patterns.py`, `surface_gravity.py` and `assignments.py`; shared solver parts in
  `solvers/`: `si.py` (SI conversion, exactly one unknown), `results.py` and `arithmetic.py`.
  Use them rather than a private copy;
- a question, its look-alikes and a decline go into `stem_corpus/physics/`.

## Coverage

### Explicit symbolic models

Requests beginning with `Physics:` have a separate, whole-request grammar in
`modules/physics/symbolic/`. They run SymPy in the existing bounded worker, without
passing through heuristic numeric extraction. A malformed or unsupported model declines
as a whole. No Python code, attributes, imports, or model-authored expressions are executed.

Supported operations and examples:

| Operation | Example |
|---|---|
| Algebraic rearrangement | `Physics: solve a=F/m for a` (the stated denominator excludes zero mass) |
| Algebraic systems | `Physics: solve F=m*a; F=12; m=3 for F,m,a` |
| Simplification | `Physics: simplify sin(theta)^2+cos(theta)^2` |
| Time or spatial derivatives | `Physics: differentiate A*cos(omega*t) with respect to t` |
| Antiderivatives | `Physics: integrate 2*t with respect to t` |
| Definite integrals | `Physics: integrate k*x with respect to x from 0 to L` |
| Linear first/second-order ODEs | `Physics: ode x''+4*x=0 for x(t)` |
| Cartesian gradient/Laplacian | `Physics: gradient x^2+y^2+z^2 in x,y,z` |
| Cartesian divergence/curl | `Physics: curl [-y,x,0] in x,y,z` |
| Vector dot/cross products | `Physics: cross [1,0,0]; [0,1,0]` |
| Numeric eigenvalues/eigenspaces | `Physics: eigenvectors [[2,0],[0,3]]` |

Algebra returns explicit branches, checks substitution into every original equation,
and retains denominator conditions even when an expression cancels. Systems have up to
four equations/targets and polynomial degree at most four. Unconstrained parameterized
algebra is limited to affine equations with fixed coefficients; coefficient-dependent
rank/degree and nonlinear parameter branches decline rather than publishing a generic
root set as complete. Explicit input denominators keep their nonzero conditions.
General ODE solutions are
checked by `checkodesol`, with nonzero leading coefficients, generic discriminant
conditions for parameterized constant coefficients, and solution-generated singularities
stated explicitly. Exceptional parameter branches and parameterized variable coefficients
decline; nonlinear ODEs are outside this contract. Indefinite integrals are checked by differentiation and retain
an integration constant. Eigenvectors are checked against the matrix. Matrices are square,
of order two through four, with numeric entries; parameterized eigensystem branches decline.
Decimal source tokens are parsed exactly, including scientific notation with exponent
magnitude at most 100. Each expression is capped at 512 characters and 160 AST nodes;
the whole request is capped at 2,000 characters. Output and solve runtime are also bounded.

This verifies a **calculation on the stated model**, not the model's physical validity.
Symbols have no inferred dimensions, sign, reality, or particle identity. Complex solutions
remain explicit. Unit-bearing word problems continue to use the catalog/Pint pipeline.
An unevaluated integral, unresolved derivative, unsupported request, or timed-out solve
stays unverified. The symbolic path does not invent a scene from an arbitrary equation.

The detailed coverage audit and outstanding advanced capabilities are recorded in
[PHYSICS_REVIEW.md](./PHYSICS_REVIEW.md).

### Backend solver coverage

The binder reads these laws, beside the extractors' own:

| Area | Laws |
|------|------|
| Motion | SUVAT for v, s, t, a and u, including s = vt − ½at²; d = vt in any units; fall height; horizontal launch; rocket Δv; center of mass of two or three stated point masses |
| Forces and energy | W = Fs, Eₖ = ½mv², Eₚ = mgh and P = Fv or W/t for any unknown; W = mg on a named body; Atwood; applied force with friction; static-friction sliding threshold on an incline; P = mgh/t; energy-conservation speed; Kepler period; vis-viva speed when the semi-major axis is stated; rotational KE; θ = (ω₀+ω)t/2 |
| Circuits | Q = It for I; Q = CV for Q, C and V; R = ρL/A; τ = RC; RC charging and discharging; capacitors in series and parallel; ideal-transformer voltage and current; parallel-plate capacitance with a stated dielectric; coaxial capacitance; a spherical capacitor; drift speed; mutual inductance; tan φ = (X_L − X_C)/R; average AC power when the phase angle is stated; quality factor from bandwidth or from series L, C, and R; capacitor energy U = Q²/(2C) and U = QV/2 |
| Fields | E = V/d between plates; F = qE; W = qV (eV with "in eV"); solenoid B = μ₀NI/L; loop center and toroid B; solenoid self-inductance; cyclotron frequency; Hall voltage; electric and magnetic energy densities; magnetic moment μ = IA and τ = μB sinθ when the angle is stated; force per unit length between two parallel wires; electric dipole field on its axis; skin depth from conductivity or resistivity |
| Waves and optics | resonance of a string or pipe; speed of sound in an ideal gas from γ, P, and ρ; thin-film thickness for constructive or destructive reflection at normal incidence; Snell for θ₂; diffraction grating angle; lens power; lenses in contact; lens-maker focal length; telescope angular magnification; compound-microscope magnification when the tube length and near point are stated; Rayleigh criterion; mirror f = R/2; magnification m = −v/u; electromagnetic-wave intensity; plane-wave intensity I = P/A; E = cB and B = E/c; Poynting magnitude EB/μ₀; longitudinal rod speed from Young's modulus; shear-wave speed; numerical aperture; grating resolving power R = mN |
| Thermal | PV = nRT for any unknown; PV = NkT for any unknown; ideal-gas density ρ = PM/(RT); Boyle, Charles, Gay-Lussac and the combined law; Q = mcΔT for any unknown; water mixtures; latent heat; linear, area and volume expansion; isothermal work; mean free path; v_rms, mean and most probable speed; ⟨E_k⟩ = 3/2 kT; diatomic U = 5/2 nRT; adiabatic T V^{γ−1}; Mayer's relation C_p − C_v = R |
| Fluids | absolute pressure; apparent weight when submerged; floating fraction; capillary rise; density ρ = m/V for any unknown |
| Modern | photon momentum; threshold frequency and wavelength; stopping potential; photoelectric KE; fraction and mass remaining; decay constant; activity; mean life; net blackbody power P = εσA(T^4 − T_0^4) |
| Upper level | hydrogen transitions (λ and ΔE); hydrogen-like levels E = −13.6 Z²/n² eV when Z is stated; Bohr radius; hydrogen-like radius n²a₀/Z; Bohr L = nℏ; L² = ℏ²ℓ(ℓ+1); L_z = mℏ; normal Zeeman shift; pair-production threshold; quantum-oscillator levels; relativistic p, E and K; E² = (pc)² + (mc²)²; velocity addition; Lorentz transformation of one coordinate and of one time; Schwarzschild radius; gravitational time-dilation factor; Boltzmann ratio; S = k ln Ω; energy-time uncertainty; an orbit's period from its height; Fermi energy; Fermi-Dirac and Bose-Einstein occupation; Planck's law as spectral radiance; rectangular-barrier tunneling probability; Drude conductivity; Hall coefficient; nuclear radius R = R₀ A^{1/3}; Hawking temperature; Hawking power; Bekenstein-Hawking entropy; stellar luminosity; flux from a stated luminosity; Hubble's law; critical density; Friedmann Hubble parameter when density, curvature, scale, and Λ are stated; virial K = −U/2; plasma frequency; Debye length; Alfvén speed; sound speed from the bulk modulus; quadratic drag force from C_D; BCS gap; Higgs mass; one-loop strong coupling |
| Round 3 | light travel time; gravitational force on a body at a named planet's surface; acceleration and net force from two opposing forces; recoil speed; push-off speed of either body; wave frequency from distance, time and wavelength; sound level from an intensity ratio; energy over days from a daily use |
| Sweep additions | time to the top of a throw; a level launch off a table or cliff; echo distance vt/2; hydraulic lift with the load on the large piston; mass from F and a; average force from a speed change; terminal drag; weight along a slope; drop speed from a height; speed from kinetic energy; work against gravity; efficiency in percent; spring compression from speed; current from power; charge and energy from Q and V; point-charge field; force on a moving charge; spring constant from a hanging mass or a force; pendulum length from its period; frequency and period from a count; string tension in a horizontal circle; critical angle to air; focal length from lens power; pressure from a weight on an area; water pressure at a depth; upthrust on a fully submerged volume; surface gravity on a named planet; E = mc² |
| Round 5 | time for two bodies heading toward each other to meet, d/(v₁ + v₂); a block on a frictionless table pulled by a hanging mass, a = m₂g/(m₁+m₂) and T = m₁a; a force along an incline, a = F/m − g(sin θ + μ cos θ); speed on a circle from its period, 2πr/T; a rolling sphere's, cylinder's, hoop's or shell's total kinetic energy; a spring's maximum speed Aω and acceleration Aω²; g a height above a named body, GM/(R + h)²; the normal force over a hump, m(g − v²/r); a string's tension at the bottom of a vertical circle, m(v²/r + g) |
| Investigation | a pull at an angle with kinetic friction, a = (F cos θ − μ(mg − F sin θ))/m, and a push down at an angle; a constant-velocity push μmg; the tension in a tow bar, m·a; a speed change from a force over a time; scales in a lift reading N; perpendicular velocities added, √(v₁² + v₂²) (a boat across a river, a plane in a crosswind); a two-stage trip's distance or time; a stopping distance with a braking rate; a chase's catch-up time; two legs' displacement and bearing; a level launch speed d√(g/2h); Snell with light from air and an angle to the surface; the critical angle between two media; wavelength in a medium; an image's height (inverted when real); a virtual image's distance as its size and side; a mirror image from a radius; a double slit with its words; collision energy lost; an explosion's second fragment; a rebound's average force; Torricelli's outflow; Bernoulli's pressure drop; a hydraulic lift and continuity from diameters; a volume from an apparent weight; a pendulum's frequency; a mass from a spring's period; sound intensity from a point source; the speed of sound in air at a temperature; a wave's travel time; decay time from a fraction ("1/16 of"); percent and fraction after n half-lives; a half-life from two activities; time dilation with "speed of light"; force from power and speed; lift time with an efficiency; pump power; spring launch speed; energy lost in a bounce; work-energy speed, from rest or a moving start; a pendulum's bottom speed; weight at a height; orbit radius from a period; angular momentum conservation; current with internal resistance; energy from power and time; resistance from power; capacitor discharge time to a voltage; heating time from a power; linear expansion between two temperatures; refrigerator COP from heats; photoelectric max KE; a photon's energy from its wavelength; photons per second, Pλ/(hc); de Broglie wavelength after acceleration through V, h/√(2mqV); E = mc² for mass lost in a reaction |
| One formula | physical and conical pendulum periods; torsional pendulum; thin rod about its center or one end; springs in series and in parallel; reduced mass; coefficient of restitution; gravitational fractional frequency shift; decay time from N₀ to N; speed to just complete a vertical loop; sound level; shear, bulk and Poisson; gear speed and gear ratio; Newton's law of cooling; absorbed or reflected radiation pressure; Otto efficiency |

## Numbers and units

- **Answers** are written by the rule every card follows, but for a gas law's (below)
  (`services/stem/rounding_rule.py`, owner 2026-11-18 and 2026-11-25): two decimal places with zeros kept (`66.61 m`, `0.58`), three
  significant figures only below 0.1 (`0.0649`), in full below 10⁹ and a power of ten only
  for a huge or tiny value, or when the question asks for scientific notation
  (`services/stem/question_form.py`). The instant reply's card is the finished one. That is the card's
  precision: the Substitution ends on the value it reaches, unrounded (`a = 4.905 m/s²`
  over a card of `4.91 m/s²`, `R = 31.0357 m` over `31.04 m`, `R_p = 1.78723 Ω` over `1.79 Ω`;
  `working_steps._unrounded`), or the card's own value when nothing rounds (`v = 15 km/h`
  over `15 km/h`), as a textbook closes its working before the boxed answer: only the card
  rounds (the owner's rule, 2026-11-11, as in maths and chemistry). A row no reader can work
  closes on the solve's own value, unrounded (`answer_values`), never on the card's: "v =
  17.8" over a card padded to 17.80 for 17.76 (P8, 2026-11-21). Since 2026-11-23 the last row
  also writes the card's rounding after the value, as a textbook does (`t = 4.82488 s ≈ 4.82
  s`), whoever wrote the working (`chat/rounded_end.py`, a finalize pass after the card's
  numbers; the owner's phone read `4.82488 s` over `4.82 s` as two answers). A card of several values
  takes each from the working line that reached it (`chat/worked/card_numbers.py`). A value the working
  reaches on the way is whole when it ends within six figures (8372, 0.0025) and four
  figures otherwise (sin 70° = 0.9397, 2π = 6.283; `display.latex_working`); until
  November 2026 those printed six figures (`0.939693`). One formatter does
  this, `display.py`; a solver never picks its own format. A 5 rounds up, as a class rounds:
  490.5 N is 491 N (`services/stem/school_rounding.py`, the rule every subject shares).
- **A gas law's card keeps its data's significant figures** (owner, 2026-12-03; a chemistry
  class grades the gases): Boyle, Charles, Gay-Lussac, the combined and ideal-gas laws carry
  `graded_in_figures`, and their checked card shows the fewest figures a stated value has
  (`physics/data_precision.py`): 25 °C counts as 298 K, "1 atm" limits nothing, between two
  and four figures. 10.0 L at 2.00 atm and 300 K holds 0.812 mol, never 0.81.
- **Givens** are echoed with the figures the user typed, up to six. A given is never rounded
  to answer precision.
- **Constants** (c, e, mₑ, h, G, ε₀, …) are CODATA values from Pint, read once in
  `constants.py` and pinned by a test; no solver or extractor types one. A binder substitution
  prints a constant to six figures (`expression.PHYSICS_NOTATION`). The one 273.15 is
  `services/units.CELSIUS_OFFSET_K`, shared with chemistry.
- **Units** are upright, with their symbols: m/s², kg·m², J/(kg·K), Ω, °. In LaTeX the unit
  is a `\mathrm{…}` run holding that plain spelling, because MathText draws a `\mathrm` group
  as written.
- **Working rows** never show calculator notation: `6.6261e-34` is typeset as
  `6.6261 \times 10^{-34}`.
- **Energy from a power and hours or days** is answered in joules with the kilowatt-hours
  beside it, as a bill writes them: 100 W for 5 hours a day for 30 days is
  5.4 × 10⁷ J (15 kWh).
- **A long time in seconds** also reads in the unit a person counts it in, beside the
  seconds: a 400 km orbit is 5545 s (92.4 min), and each of min, h, days and years takes
  over from twice its size (`answer_checks._readable_time`). An asked unit wins.
- **Symbols say what they are, across topics.** A lens or mirror's distances are d_o and d_i
  (1/f = 1/d_o + 1/d_i), never u and v, which a student reads as speeds; an energy density
  is u_E or u_B. A symbol is the same in Given, Formula, Substitution and the picture.
- **Vectors keep the question's notation.** A question that writes its vectors as columns
  (`\begin{pmatrix}5\\2\end{pmatrix}`, or as the phone and a scan flatten one: "[ 5⏎2]",
  "[5; 2]" beside a vector's unit or name, "(5, 2)^T") is answered in columns, in its working
  and on its cards; one in î and ĵ stays in î and ĵ, one by size and angle stays so, and an
  interval ("sur [0 ; 5]") is no column (`turn_reading.vector_notation` reads the question,
  its units from a closed table; `WORKED_COLUMN_VECTORS_NOTE` tells the model). A column's
  unit is written after it and each entry on its card is rounded by the card's rule
  (`services/stem/column_vector.py`). An impulse no solver checked is worked as a textbook works
  it: the momentum before and after, each on its line, then their change, final minus
  initial, and a force only when one is asked (`reply_policy.PHYSICS_VECTORS`, beside the
  worked contract through `SubjectHints.worked`; a verified impulse keeps its solver's
  working). The owner's ball question, 2026-11-25.
- **A unit named in words** is its symbol before any extractor reads it (`numbers.
  unit_names_as_symbols`): "30 Newtons" is 30 N, "100 grams" 100 g, "a 12 volt battery"
  12 V, each the unit table's own reading. An extractor reads the symbols its pattern lists,
  so "a net force of 30 Newtons" had no force for F = ma. A length, a time, an angle, a
  count and a temperature scale stay in words, as every reader reads them, and so does a
  unit of two words ("30 newton metres", "6 newton-seconds"): its first word alone was a
  force of 30 N. A liquid's density in g/mL, g/L or kg/L, and a constant's own unit
  ("k = 9.0e9 N·m²/C²", "G = 6.67e-11 N m²/kg²"), are table spellings: read by its first
  letter, a stated k was a force of 9e9 N. A stated constant's label (`k`, `k_e`, `G`) is
  a given, not algebra.
- **Thousands grouped by a space** ("1 200 kg") are one number or a count and another
  (1 and a 200 kg), so the question declines (`counted.unclear_part_or_count`); a LaTeX
  thin space between digit groups (`1\,500`) is one number.
- **A stated constant is the one the answer uses**: "k = 9.0e9 N·m²/C²" gives Coulomb's
  law 0.6 N where CODATA's k gives 0.599 N.
- **A part of a divided body** ("cut in half: the weight of each half") is not the body the
  question states, so a solve fed the whole's values declines.
- **A speed's units are the table's**: "60 miles per hour for 4.5 hours" is mi over h, so
  d = vt is worked in the question's units (270 mi). Split as text at its slash, a speed
  written in words had none, and the train went to the model.
- **Everyday spellings** are read before any extractor: "accelaration", "velocty" and
  "whats"; kph and kmph as km/h; °F, whose change is worked in kelvins, never as a raw
  °F difference; mAh and Ah; weeks; µs and ns; amu, and a bare "u" written
  apart from its number before "of" or the end of a sentence ("0.003 u of mass"), never
  "2u" or "u + at"; photons/s; "1/16 of" as an exact fraction (denominators of 2s and 5s
  only); "for a week" as one week. "How many kWh" asks in kWh, but "how many moles" is a
  count, not an asked unit.
- **A law's own unit** ("photons/s", "Bq") is printed as the law names it, never as the
  unit of a like given: a photon rate beside a frequency is not in Hz.
- **A price is not a given.** "$0.15 per kWh" or "costs 12" is read past, so it never fills a
  variable.
- **Scene labels** are formatted from the true values. Re-rounding a label that a solver had
  already rounded put 59.0 N on the picture beside a 59.1 N answer.
- **Scene coordinates** are written to six significant figures (`physics/scene_numbers.py`),
  never to fixed SI decimal places, so micrometre orbits keep their shape and a path's numbers
  stay short. Vertical launches receive padded
  horizontal bounds, and static scene bounds include vector anchors and endpoints in all
  quadrants. Height diagrams place the body above the ground by the stated height.

## Pictures

A motion block can request distance, speed, velocity and acceleration together.
Each stage has a duration. It can supply one steady speed, two endpoint
velocities or a signed acceleration. A duration alone continues the velocity
just reached. Without an initial speed only acceleration can be plotted.
The server samples the common timeline and counts distance across reversals.

With teaching figures enabled, a physics question can get a visual without
a calculation or a drawing request. The same figure reader selects the setup
for homework and conceptual questions. It can return several distinct blocks
for a comparison. Each setup is checked separately against the whole question
and duplicate drawings are removed. A missing picture on a teaching turn
leaves the explanation intact.

`scene_drawing/quantity_roles.py` assigns roles in input order, excluding
exercise labels, then checks each dimension and range. The picture reader
and renderer share the assignments in `scene_drawing/role_bindings.py`.
For a measured setup the reader can select a complete numbered assignment.
The renderer regenerates the choices from the question and checks the index.
It also accepts explicit roles. Distinct dimensions identify measurements
uniquely. Repeated dimensions require the original order, with counts and
measured quantities each kept in sequence.
For a single vector resolved along the axes, an ideal horizontal or angled launch or a
standing mode on a fixed string, `measured_lessons.py` sends the original
measurements to the existing solver or wave renderer. A mode can use a
count written in words. An explicit number of fixed ends must be two.

For a comparison, the reader identifies both arrangements and their order.
`paired_lessons.py` uses one set of givens for both. A pair of mirrors shares
the object distance and focal length magnitude. Virtual rays extend behind
the mirror to an upright image. Resistor networks share the supply and each
individual load. On a uniform return trip, displacement ends at zero and total
distance reaches twice the outward length.

For an unconstrained straight-line fit to two ordered measurement lists,
`lab_plot.py` checks the selected names and units against the source, pairs
the readings by index and computes the line by least squares. The model
supplies no coordinates or coefficients.

The press, orbit, mirror, refraction and echo renderers use the same physics
solvers as the
worked answers. An echo takes two of the one-way distance, round-trip time
and speed. Buoyancy can use the usual freshwater density when the medium
is unambiguous and the student gives no density.

A motor uses orientation roles in place of measurements. The end view in
`schematics/motor.py` derives the field, currents, forces and rotation together
and refuses incompatible constraints. When the orientation is free, it
prefers north on the left and anticlockwise rotation. Particle, prism and
unmeasured hydraulic illustrations use qualitative labels.

A verbal requirement may omit its symbol. A separate explanation can finish
a part without a numeric answer so the next calculation streams immediately.

`scene_drawing/timed_path.py` connects successive positions, retaining pauses
and signed returns to the start. East or north is positive. It assumes uniform
travel on each leg and does not infer a path for mixed axes or acceleration.
A battery with two to four identical lamps of stated resistance uses the native
circuit layout. A follow-up changing only the series or parallel connection
keeps the same lamps and source. The drawing shows the connected circuit
before any hypothetical disconnection.

A verified answer carries its picture (a question in parts, one per part), a `simulation` fence (schema v2,
`schemas/simulation.py`). The server samples every position and every frame. The phone walks
the samples and never re-derives motion. Two kinds of picture exist:

- **Scenes** have bodies on one clock. They cover projectiles and falls (with the ledge, R, H and
  θ marked), inclines, free-body boxes, Atwood machines, levers, vector sums, orbits (with the
  planet to scale), circular motion on a string, springs, pendulums, collisions, recoils and
  charges. A list of quantities sharing a verb can supply one scene from the original givens
  when no single reading matches. Straight-line motion of one body marks signed displacement
  and constant acceleration where applicable. A body at rest after braking has no acceleration
  arrow for the whole run. v2 adds:
  - box bodies;
  - tethers and a pulley;
  - a central body;
  - angle arcs;
  - solids and fluids;
  - labels on the derived arrows (`mg = 49.1 N`);
  - strobe ghosts;
  - vectors that ride on a body;
  - stages: a still scene whose arrows and arcs carry a `stage` (0–5) is built in that order
    when it appears, each arrow growing from its tail, its labels and arcs fading in once it
    is whole, with Play to build it again (Reduce Motion shows it finished). A vector resolved
    into components (`resolve_vector`: a force, velocity, acceleration, displacement, momentum
    or field, its angle from the horizontal, the vertical or a bearing) is drawn as the vector
    with its angle, then its horizontal component, then its vertical one. The server numbers
    the stages; the phone never orders a picture itself.
- **Diagrams** have no bodies. The phone lays them out from the spec:
  - `schematic`: a requested setup with strokes, captions and optional synchronized
    tracks, all in a 320 × 200 drawing area. The model selects a system and identifies
    quantities. The server checks the givens and constructs the marks in
    `scene_drawing/schematics/`. Pipe flow, moving sound sources, forward diode current
    and hydrogen transitions have playback. Transformer windings, double-slit fringes,
    the electromagnetic spectrum and stellar parallax have fixed labels. A standalone
    question can supply a named hydrogen transition
    or three labelled double-slit lengths even if the picture read is empty. A follow-up needs a matching read.
    Parallax requires a role read distinguishing the angle for one AU from the full
    shift across opposite orbital positions. The phone checks bounds and frame counts. The diagram
    does not confer a verification badge on the answer.
    The same drawing format also handles direct verniers with 1 mm main divisions,
    paired cylinder levels in mL, the displacement fraction of a homogeneous block,
    point-source shadows, round-trip echoes and bottom-heated convection. A split
    bar magnet and a coil use example orientations only when none is specified.
    The coil view shows the current on the front turns. The two drawings of
    convection use opposite directions when the heater moves to the other side.
  - `circuit`: a source and a load of parts, series or parallel groups. A network is drawn
    as the question states it: every resistor, its group's total as the group's label and,
    when the current is asked, the battery and the current it drives. It is never one
    equivalent resistor;
  - `rays`: lenses, mirrors and an interface, with rays traced here;
  - `wave`: frames of displacement over fixed samples, with nodes, antinodes and the ends that
    hold the wave;
  - `field`: electric field lines, each the polyline the server traced, with one arrowhead per
    line, the charges or plates and the neutral points (below); or a current's magnetic
    field round a long straight wire, drawn by its solve (`solvers/wire_field.py`): the wire
    end-on, a dot for a current out of the page or a cross for one into it, circles round it
    farther apart farther out, each turned by the right-hand rule. A current with no page
    direction is drawn out of the page; a page direction (toward or away from the viewer, ±z
    too) is the current's when the nearest word before it is the current's, and one tied to
    the field, said in a clause whose subject is the field ("the magnetic field … is into the
    page"), or tied to nothing, draws nothing, as does a current said to run in the page ("along
    the page", "north") or one of zero or below (`page_sense.running`). The first circle leaves
    the wire's label room under it; a label wider than that is left off.

  A charge's radius in a magnetic field is drawn as the circle it goes round (the `orbit`
  scene, F = qvB toward the centre), turning the way F = qv × B makes it: anticlockwise for a
  positive charge in a field into the page, the other way for a negative one or a field out of
  it, anticlockwise when no direction of the field is stated, and nothing when the direction is
  one it does not read, one said of the charge's motion or force ("moves into the page"), or
  the charge's sign is unknown: a named particle decides over an unsigned size, and a sign word
  counts only in the charge's own phrase, never "the negative x direction" (an en dash before a
  charge is its minus; `field_lines/stated.py`). A sense the question states ("moves in a
  clockwise circle") is the picture's, and one its field and charge contradict draws nothing
  (`page_sense.turning`). Both senses ride on the intent's `scene_setup`, never
  as a value of the law, and a picture never costs the checked answer: a label too long is
  left off, a charge at rest draws no circle.

  A diagram draws only measure lines and carries no moving bodies, and the schema refuses
  either.

Every picture has an `alt` sentence for screen readers and a `title_key` the phone translates.
An unknown key falls back to the English `title`, so a newer server never blanks an older app.
Fields a scene does not use are left out of the JSON, so a stored v1 reply serialises as before.

A solver that knows its situation draws it: `motion_scenes.py`, `force_scenes.py`,
`circuit_scenes.py`, `optics_scenes.py`, `wave_scenes.py` and `field_scenes.py`. A catalog law
solved as arithmetic has no solver to draw it, so `solvers/catalog_scenes.py` looks the picture
up by operation and reuses the same builders. A string's tension is the circular scene with
its string, and a recoil is the collision scene started from rest. An operation not listed
draws nothing. Work done (W = F d cos θ) is not listed: the law says the angle between the force
and the displacement, never which way either points, and a box drawn pushed along the ground
showed a box raised by a rope moving sideways (textbook round, 2026-11-25).

Every other physics question (one no solve read, or one whose solve drew no picture, its answer
card being none) gets the picture it is taught from, asked for or not (owner,
2026-11-25: "Diagrams must be drawn"; 66 of 77 Grade 11 questions that needed one drew none, 61
of them because the student had not written "draw"). Beside the reply, one short structured call
(`scene_drawing/figure_read.py`, on the formal reader's lane, `physics_setup`) says what the question's picture
is, as the blocks a reply would describe (up to three, one per picture asked): a scene, the question's arrows, the forces on
one body, a bar's moments, a motion's graph and, asked for, a field. The server holds it to the
question exactly as it holds a reply's block (`scene_drawing/build.py`), and `chat/figure_turn.py`
adds it once the reply is done, under the empty heading the reply gave its kind ("### Diagram"
over "---", `chat/picture_section.py`) or else under the reply, waiting at most `figure_wait_seconds`, so a
picture never delays the first word. For a requested picture with no usable description,
`scene_drawing/known_setup.py` checks a self-contained problem for a powered resistive load,
a vertical release from rest, or the relative angle between force and displacement.
The last drawing uses displacement as its reference axis, with no assumed ground or body. A solve that drew its own picture keeps it, and a reply
gets no second picture of a kind it already holds (a solve's scene still gets the motion
graphs asked for). A picture whose labels contradict the values this reply states (judged at
the reply's rounding, `chat/figure_values.py`) is left out, and a follow-up that changes the
problem is drawn only from the server's rewrite of it. A message about the last reply's practice card (an answer to it, a pick of
its options, a question about it), in every subject, gets no picture: the card's problem is the
reply's, which the read never sees, and the student's own earlier problem was drawn beside it
(STEM round, 2026-12-03). A new problem posed after the card keeps its picture only when the read calls it a new question, or the server solved it. With teaching
figures on, a physics
question that asks to see nothing gets no setup contract in the reply's prompt: the read draws
its setup. Three blocks are the read's own:
- `forces` (`scene_drawing/forces.py`): the body and the forces on it, one word each. The server
  reads the situation itself (`force_pictures.py`) and draws its free-body diagram only when the
  forces it reads are the ones named: a ball "held on a slope ... let go" reads as held to the
  server and sliding to the read, and draws nothing. A ladder against a wall is its own picture
  (`force_ladder.py`): the ladder from the ground to the wall at the angle stated to the ground
  or to the wall (else θ), its weight W at its middle, N₁ up and friction f toward the wall at
  its foot, N₂ off the wall at its top, and friction f₂ up a rough wall. It is drawn only when
  the forces asked are the ladder's, the words set it against the wall, and every statement of
  friction binds to the surface its words name ("a smooth horizontal floor", "0.5 at the
  floor", "between the ladder and the wall is 0.3"); an angle's reference must be joined to
  it ("to the ground", "with the wall"). Anything else on it or acting on it (someone, a load,
  a rope, a push), a weight not its own or not at its middle, a floor with no friction, or
  friction it cannot place draws nothing. A ladder's picture never makes a turn physics. Forces said to act on another thing no body word names, and
  several diagrams of one body asked at once, draw nothing;
  "a free-body diagram for each mass" of two masses over a pulley is the rig, each mass with
  its tension and weight. `"components": true` (on this block or on the incline scene) adds the
  weight resolved along and into the slope (`scene_drawing/weight_parts.py`): on the incline
  scene sized from the reader's mass and g, `mg sin 30° = 49.05 N` then `mg cos 30° = 84.96 N`;
  on the forces block in symbols, `mg sin 30°`; and with no angle stated, `mg sin θ`.
- `beam` (`scene_drawing/beam.py`): a bar's marks left to right, each distance a length the
  question states (or the letter of one it asks for), each force a stated force with the
  direction its own clause gives it, or a hung mass (down), or an unknown's letter. Every force
  and mass the question states is on the bar; a weight's sentence need give no direction
  ("a 500 N person stands 1 m from the left end" is down), a force someone applies ("a man
  lifts the right end with 100 N") draws only with its direction written. A distance "from the
  left end" is the first gap or an "at", one "from the right end" the last mark's gap, and a
  bar's own weight is the value its words join to it ("a beam weighing 200 N", never "a rod
  carrying a mass of 3 kg"). A support (`"support": true`, on
  words that rest the bar on something) gets its unknown force up, a load at it or not, R₁ and
  R₂ in order, two of them sized by moments against the known forces when every place is one
  the question states; a uniform bar's own weight
  (`"centre": true`) acts at its middle, only for a bar the words call uniform whose stated
  length its marks span; a bar supported at its ends has its far support at that length. It
  is drawn to scale, with dimension lines, the pivot as a wedge and lettered points.
- arrows by their components (`scene_drawing/components.py`): `{"name":"A","components":"[4
  5]"}`, held to a vector the question writes, number for number, in a unit of the picture's
  quantity or none; every written vector of that kind is drawn.

A question that asks for several pictures (a free-body diagram and s–t, v–t and a–t graphs)
gets a block for each, in the order asked (at most three), and each picture is added unless
the reply already shows one of its kind; a solve that drew its scene still gets the graphs
asked for, and a setup's scene goes above graphs the reply ended on. A question in many
parts (live, 2026-11-27: a block on a 30° slope and an Atwood machine, ten parts each, drew
nothing) is read for its pictures as the statement before its first part
(`services/stem/question_parts.statement_before_parts`, numbered lines or lettered parts) when the
whole question, its asks, times and distances, reads as no one scene; a value listed again
as a symbol's ("Given: m = 10 kg" after "a block of mass 10 kg") and a starting speed of 0
beside "from rest" are the same values said twice. The motion of a block sliding down a
slope or of an Atwood machine from rest is its own motion block, `{"kind":"motion","of":
"incline","graphs":["displacement","velocity","acceleration"],"time":"5 s"}`
(`scene_drawing/setup_motion.py`): the span is a time the question states, the words start
the body from rest, and the acceleration is the scene's solver's, from the reader's reading
of the setup; each graph is drawn from rest (s = ½at², v = at, a), an Atwood machine's two
masses one graph each, upward positive, titled with the mass. A block its friction holds,
equal masses, a block moving at the start or a span the question does not give draw no graph.
The Atwood scene draws each mass's weight beside the tension, sized to each other. A stage
that ends at rest ("decelerates uniformly to rest in 6 s") ends at 0, as "from rest" starts
there; one that comes "almost to rest" or "nearly stops" states no final speed, and draws
nothing.

A graph of one school law between two quantities, asked to be seen, is its own block,
`{"kind":"relation","law":"ohm","values":{"resistance":"5 Ω"},"x":"voltage","from":"0 V",
"to":"10 V"}` (`scene_drawing/relation_graph.py`): Ohm's law (I against V, or V against I, for
a resistor, its current in mA or µA when small; never a filament lamp, a diode, a thermistor,
a non-ohmic, non-linear or semiconductor part, or a cell's own line, by its internal resistance,
emf or terminal voltage), Boyle's law (P against V at a constant temperature, between the axis's
stated ends, or else from half the smallest volume stated, the asked state's P₁V₁/P₂ among them,
to 1.25 times the largest; a second state that does not keep PV is another gas) and a decay (the mass or activity left
against time, named by its half-life, to the time stated or four half-lives). Every value and
each end of the axis the block names is one the question states, a stated value of a kind the
law takes and the block leaves out (a second state's 300 kPa, an 80 g the curve does not start
from) draws nothing, the words name the law's setting, and the server works every point out
from its own law. An oscillation (`"law":"shm"`: a spring, a pendulum, simple harmonic
motion) is x = A sin ωt over two periods or the time stated, A cos ωt when it is released from
an end (pulled, pushed or displaced and released, even "0.05 m from equilibrium"; −A from the
negative end), or its velocity or acceleration (`"y"`); an angular frequency (rad/s, or s⁻¹
beside ω) is ω = 2πf; a frequency and a period that disagree draw nothing. A heating or cooling curve (`"law":"heating"`, `scene_drawing/heating_curve.py`) is
the temperature, in the question's °C or K, against the heat supplied (or the time at a stated
power): a straight rise through each phase, Q = mcΔT, and a flat step at each change of phase
the temperatures pass, Q = mL, water's 0 °C and 100 °C known; a phase on the way with no stated
specific heat, a change of phase with no latent heat, a latent heat with no temperature for it
or a stated constant the curve never reaches draws nothing. A constant listed with no unit after
its own label ("c_ice 2100, L 334000") stands for its value. Any other law draws nothing (STEM
round, 2026-12-06: the I–V line, the decay curve and the P–V curve each got "I couldn't draw
this graph"; physics round, 2026-12-17: the SHM x–t graph and the heating curve).

Beside a picture asked for and drawn, a sentence that only denies or offers it comes off
(`chat/picture_talk.py`, from the owed-picture pass): one that says the app cannot draw or show
a picture ("The app has no scene for a block sliding down an incline", "I can't draw diagrams
here"), that the app's picture appears with the reply, or that offers one on the reader's
say-so ("I can draw the graphs if you want them as pictures"), naming a kind the reply shows
and holding no number, "=" or "but". Every other sentence stays whole and as written: the
user's own app, a chart of their data, teaching, and words about a kind not drawn. A refusal to
animate ("I cannot create or display animations", "It only produces a static diagram") is a
denial too, an offer of a flowchart in the picture's place ("…, or provide a Mermaid flowchart
of the process") goes, and an offer of code to draw or animate it goes with a program that draws
(matplotlib, turtle, a canvas) and its "Here is the code:" lead, unless the message asks for
code ("plot it using matplotlib"). A paragraph that presented a picture that went and now
leads into nothing (a heading, another such lead, the end) goes, and so does a heading left
straight over the next. A reply with no picture keeps its words, its denials and programs
aside, and gets the line that says none was drawn; a picture nobody asked for that a pass
took out takes its lead with it and gets no line (chemistry round, 2026-12-02).

An illustration of a setup without measurements ("animate two carts colliding and
sticking together", "a ray diagram for an object between F and 2F of a convex lens", "a
transverse wave with its wavelength and amplitude", "a battery with two bulbs in parallel")
is drawn from school defaults and titled "Illustration (no values given)" (`title_key`
`illustration`; `scene_drawing/illustration.py`). The figure reader names it
(`{"kind":"illustration","of":"lens","object":"between F and 2F"}`) with only what the words
say: a collision's type, a horizontal launch, a frictionless slope, where a lens's or a
concave mirror's object is, a circuit's wiring, parts and count, a transverse wave; a scene
block with no values, or a circuit block whose values are not the question's, is read the
same way, its wiring and never its values. An explicit request or a standalone teaching turn can use it
when the question states no quantity (a lens's "2F" mark aside): a value stated has its
own picture or none, never defaults drawn over it. A collision of no type, an object at or
inside F or put nowhere, a longitudinal wave, refraction, a diverging lens and a throw straight up
draw nothing in this fallback (a standing wave's harmonics are their own block, below).
Wave optics binds numbered indices by subscript. At Brewster incidence, the reflected and
transmitted rays meet at a right angle. Slit patterns use the small-angle approximation,
with the horizontal axis in millimetres and intensity relative to the central peak.
The single-slit first minima are half the central width from the centre. The ideal
double slit has a bright maximum at each integer multiple of the fringe spacing.

An explicitly requested ray at a single boundary can be drawn even when Snell's law
gives no transmitted ray. With two ordered refractive indices and one incidence angle
from the normal, the interface shows total internal reflection above the critical angle.
The reflected ray stays in the first medium. At the critical angle the ray still grazes
the boundary.

Travelling wave diagrams preserve the stated propagation direction on both solved and
model-described paths. The wave speed stays positive. Opposing directions suppress a
single travelling wave diagram. The asked read also takes a transverse wave
by the values the question states (`{"kind":"wave","wavelength":"2 m","amplitude":"0.5 m"}`,
every stated length used, one left out marked by its letter). A description the reply writes
in another fence than ```draw (```json, ```circuit) is tried as one and never shown, on a turn
that asks to see a subject picture.

When a question states both a kinetic and a static coefficient, the server checks nothing that
takes one: whether a released block slides, or a push starts it or keeps it moving, is the
question, and reading either from the words gave verified wrong answers. The model answers it,
unchecked; a normal force, which takes neither, is still checked. A frictionless surface beside
a stated coefficient ("down a rough incline, μk = 0.25, then onto a frictionless floor") is
refused too. A frictionless pulley says nothing about the surface: a block resting on a table, a
level surface or a slope is never an Atwood machine's hanging mass.

A picture drawn in characters (rows of tildes boxed in bars, slashes) comes off every physics
reply, picture or none (`sketches.without_sketches`); beside a drawn picture, so does one
written outside any fence (three or more lines of slashes, with their indented labels; a line
holding maths, "=", "$" or TeX is never one), unless the user asked for one ("as ASCII
art") and no server picture stands in for it; a data table in characters stays whatever its
frame (`+---+`, light, heavy, rounded or double box lines), any block whose rows hold words or
numbers in two cells between bars. On a turn whose prompt asked the reply for a ```draw block,
a sentence that names it ("the ```draw block", "the `draw` block", "this draw block") comes off
(`chat/prompt/prompt_leaks.py`); never on another turn, and never when the user's own words speak of
a draw block or loop (p5.js and Processing have one), and "draw block diagrams" is English.

The forces block's server forces are the arrows it draws, never the words beside them: a block
held on a rough slope by a push draws no friction arrow, so a read that names friction draws
nothing. A vehicle is one vocabulary for both readers, one or many (a van, two buses): drawn
with its driving force and resistance, or not at all. A round body at rest or moving freely
(a ball on a smooth table) is weight and normal; one pulled, pushed or rolling on a rough
surface draws nothing. The body is the noun straight after "on" ("a uniform ladder of mass 20
kg" is a ladder, its own picture against a wall and nothing on the ground). A beam's every force is held to its own mark by the
evidence nearest it in its own part of the sentence: a mark's letter, "left end" for the
first mark and "right end" for the last, and each distance given to the mark on the side it is
measured to ("a 3 kg mass 1.5 m to the left of the pivot" is the left mark's; "1 m from the
left end" is its own mark's, the end being where it is measured from; a bar's "30 cm long" or
"a 4 m uniform beam" is no mark's). So two forces swapped, a see-saw's masses swapped or two gaps swapped draw
nothing. A resultant is left off when the question asks for one body's velocity relative to
another's ("relative to", "with respect to", "as seen by", "the relative velocity of A and
B") and the other is a drawn arrow, its name matched by its last word ("A" is "Car A"), or the
arrows are named too little to tell; a boat "relative to the water" keeps its resultant, the
answer. A follow-up's picture ("What if the mass is 5 kg?") is held to the whole problem it
follows and the message, never the message alone. The figure read's block is held to the
whole problem, from its oldest message on (`figure_read.problem_fences`), and no earlier line is
ever left out: any may set the problem's world or a condition the later lines leave unsaid
("Imagine we're on Jupiter.", "from the top of a 45 m cliff"). So
a line with a value no part uses ("animate the pendulum" after a quiz answer of 0.314 s) draws
nothing rather than a picture of another setting (review of #2782). An illustration with
typical values is drawn only when the whole problem states no value, so a bare "draw it" never
gets one over a problem that states its values.

A request to animate a drop from rest can use the same vertical trajectory as the verified
fall calculation. The scene reader checks the release height, gravity and rest condition. A requested playback interval or set of observation times uses the position solver through the last requested instant.
For colliding carts the moving collision scene shows the approach and impact. Vector diagrams
still illustrate questions about the velocity or momentum arrows themselves. A request for
just a numerical answer and its unit omits the optional scene and worked steps.

Asked to see, a standing wave's harmonics are the read's own block, on a string, an open pipe
or a closed one (`{"kind":"standing_wave","holder":"string","length":"1.2 m","harmonics":[3]}`,
`scene_drawing/standing.py`). The holder is the one the words name, drawn only when the solver
reads the same words' ends alike (`catalog/waves.standing_mode_factor`, the narrow table the
resonance law is checked by, and the law's `pipe`); the length is the one length they state;
the harmonics are the ones the message names or counts ("the first three"), else the
problem's. An explicit overtone counts allowed modes above the fundamental (2n + 1
for a pipe closed at one end, n + 1 for an open pipe or fixed string). A standalone request
with a length, wave speed, known ends and a single mode can draw displacement without a model block. With no length stated ("the 2nd
and 3rd harmonics" state none), each harmonic is drawn on a typical 1 m string titled an
illustration, only when the words, the parts included, state no value at all. "Open at one
end" is a pipe closed at the other. A pipe closed at both ends (no ends the picture draws), a
rod, a rope, a string free at one end, or ends the solver gives no checked answer ("one open
end", "half-open", a "tube") draw nothing.

A setup whose asks the readers decline ("Find the current and the voltage across each
resistor", a pendulum "released from 10°" asked its period) is not read again without its
asks: the readers leave out conditions they do not read (a pendulum in water, a damped one, a
capacitor or an open switch in the circuit), so a statement read alone drew a swing on the
ground or a steady current (review of #2782). Such a picture draws nothing. A body in a
fluid (`force_floating.py`) is drawn only from what its words state, clause by clause: one
that floats or is at rest has the upthrust equal to its weight, one that rises (a helium
balloon unless told otherwise) the larger, one that sinks, falls or descends the smaller. A
state word in a question, a condition, a negation or an excess ("will it float?", "determine
whether it floats", "does not sink", "too dense to float"), two states that disagree, a rope
or a hand on it, or a body resting on or against something (a box on a floating barge's deck)
draws no fluid picture.

A request to see the forces on a body ("draw the forces on a box sliding down a 30°
incline with friction", "show the forces on a hanging mass") needs no number: when nothing
solves, `force_pictures.py` reads the situation (an incline, with a push, a rope or sliding up
it, friction against the motion; a hanging body, a body in the air, a box on a level surface
pulled or pushed) and draws its free-body diagram with symbol labels (mg, N, f, T, F) and only
the angle the user gave (θ otherwise). `force_rigs.py` adds two masses over a pulley, a block on
a table pulled over a pulley by a hanging mass, a car on a flat or banked curve seen from behind
(its acceleration a toward the centre, never a separate "centripetal force"), and a ball on a
string at the top or bottom of a vertical circle. The turn carries that picture and no result:
no card, no number. A plain-text sketch the model drew beside a server picture is removed. A
situation neither knows (a pulley on a slope, a cart in a loop of track, two ropes, a spring)
draws nothing.

For an isolated block with a checked incline reading, `force_drawn.py` uses the solver's
path and labels when the force set and angle agree. A static-friction threshold decides
whether the block starts moving. A held block shows the balancing force. Once it slips,
the static coefficient alone cannot supply the kinetic force or a numeric acceleration.
A measured simple pendulum shows its length and tension toward the pivot. Illustrations
leave off the length measure.

For a requested animation on a frictionless level track, `scene_drawing/work_motion.py`
checks the applied force, mass, direction and displacement against the work reading.
The body must start from rest and remain in contact. The force travels with the body
while the displacement measure stays fixed. The same checks can recover a missing
description for a self-contained question. Follow-ups still require the earlier setup.

An electric field's pattern is the one picture a reply describes ("draw the field around a
positive and a negative charge" names no number for a solver to read). On a physics message
the turn's read says asks to see a diagram that no solve drew, the reply gets physics' draw
contract (`field_lines/contract.py`) and says what to draw in a ```draw block: point charges
in a row, each with its sign and, when the question states it, its amount ("2q", "3 μC"), or
two oppositely charged plates. The server checks each block whole (`field_lines/describe.py`:
an unknown key, a fourth charge, or an amount or sign the question does not state, each held
to a charge the question writes with its unit and sign by `field_lines/stated.py`, and it
draws nothing), lays it out and traces it (`field_lines/picture.py`, `trace.py`): each line follows E
by fourth-order Runge–Kutta from a charge, as many lines as the charge's size, so lines start
on + and end on −, crowd where the field is strong, and leave a neutral point between like
charges (found by bisection and marked); plates are uniform strips whose closed-form field
gives parallel lines that fringe a little at the ends. The phone draws the polylines and
computes nothing (`components/rich/diagrams/FieldDiagram.tsx`). A picture the vocabulary
cannot say is described in words: the physics pack forbids a sketch in characters, a table
of slashes or a Mermaid diagram (`reply_policy.PHYSICS_NO_SKETCH`), and a drawn picture takes
the place of any the reply drew anyway (`sketches.py`).

A problem no solve drew a picture for (a question in parts, which no solver reads) gets its
setup's scene from the figure read above, which names it beside the reply. Only with teaching
figures off does the reply name it itself, the same way: the reply names the scene and the question's values it uses, never a
coordinate (`scene_drawing/contract.py`), and the server holds each value to one the question
states, with its unit and kind, each used once, and every other stated value one the scene may
leave aside (`scene_drawing/values.py`, `describe.py`); the setup itself is the physics reader's
own reading of the question (`scene_drawing/setup.py`), and the scene is drawn from the reader's
values through the kind's own solver or the builder it draws with (`scene_drawing/kinds.py`):
projectile, incline with friction, Atwood machine, 1-D collision, pendulum, orbit, refraction,
lens, concave mirror and banked curve. A lens's or a mirror's scene is any reading of its image
(where it is, how tall), the reader's lens for a lens and, for a mirror, any reading the
concave-mirror words hold, with no lens, convex or plane mirror beside it (an image's height is
read with no mirror flag; the scene sets it). An object inside F gets the virtual image
(`solvers/optics_virtual.py`): the rays spread from the lens or mirror and are traced back,
dashed, to the upright image on the object's side of a lens or behind a mirror, a solve's
picture too. A mass hanging from one spring (`hanging_spring`) is a scene: it bobs below a
ceiling, released from its lowest point, at the period of its stated stiffness or of the one its
weight's stretch gives (k = mg/x); a spring the words never hang, or two springs, is another
oscillator. The stretch and the swing are lengths the words label ("stretches 4 cm", "pulled
down 3 cm"), each the one its word names; a pull is never read as the stretch, nor a spring's
length as its swing, and a stretch the reply does not describe is not drawn. A hanging mass's
own solve draws it hanging too (`scene_setup` "hanging_spring", set by `request_context` from
the one hang rule, `guards.hangs_from_a_spring`, for its period, frequency and maximum speed); a
mass on a table, a floor or a slope, or a rig with a pulley, slides on the floor, and a period
said of no spring (a pendulum's, a wave's) draws no spring. A standing wave is not a scene: no reader tells a string from a pipe (a standing wave
asked to be seen is the read's own block, above). A solve's own scene wins; a question gets one picture of its setup. A block on
a level table pulled over a pulley by a hanging mass
(`table_pulley`) is drawn from the reader's two masses with the rig `force_rigs.py` draws. Two bodies a
stated distance apart moving toward each other (`meeting`) are walked by the meeting solve's
line scene to where they meet; a chase, a pair the words never send toward each other, a body
that changes speed or turns round, or one that starts after the other ("2 s later", "a head
start", "waits"), is another motion, and only this scene reads a time in a condition as no time
asked about (for one body, "Where is it 2 s later?" asks). A question that asks something the
readers decline ("when and where do they meet?") is read, on the student's request to see it,
as its setup sentences with the kind's own question; an asking sentence that sets a condition
or compares ("what if the first were twice as fast?") draws nothing, and the request itself
may say how to show it ("draw it with labels").

A circuit block's wiring is the reader's: a pair in parallel in series with a third resistor is
`"arrangement": "series_parallel"`, never three in series, and a circuit is drawn only when
every resistance and voltage the words state is in its network ("what if the battery were
12 V?" beside a 6 V block, an 8 Ω replacing the 4 Ω, a 12 V supply the block leaves out, are
other circuits). A network no solve reads (a question that asks several things at once, "find
the equivalent resistance, total current and the current in each", or writes its resistors as
a list, "2, 3 and 5 ohm") is the circuit reader's own reading of the setup
(`extractors/circuits.stated_network`): all in series or all in parallel, its resistors the
block's, its supply the one voltage stated. On either path every resistance and voltage the
question states is the block's, and a lamp, a bulb or another device the question gives no
resistance, a meter or a switch beside the resistors makes it another circuit; one cell's
internal resistance beside one load is drawn as its own resistor r (`scene_drawing/
cell_circuit.py`), its emf held to one cell and never a terminal voltage, a p.d. or an emf
asked for (`extractors/circuits.names_another_part`; "a 6 Ω lamp" is one of the resistors). The
circuit reader's own reading is never taken for a question that changes the circuit ("if the
voltage is doubled", "the 5 Ω resistor is removed"). A question that also asks to draw ("Find the
angle of refraction and draw the ray.") is read for its setup without that request
(`scene_drawing/setup.without_picture_requests`): the picture answers it.

Two blocks joined by a rope on a level floor, one pulled by a force, are drawn one free-body
diagram each (`force_joined.py`): the back block with m₁g, N and the tension T forward, the
pulled one with m₂g, N, T backward and F forward (a read may name F a push or the rope's
tension), and friction f on each unless the floor is smooth or frictionless. Over a pulley, on a
slope, a pull at an angle (in degrees, θ, "above the horizontal"), a block over the edge,
hanging or falling, a spring, a second pull, a push, pulls both ways, blocks nothing pulls, a
pull on the rope or on the rear block, or touching with no rope is another situation. The
weights are m₁g and m₂g, the pulled block m₂; a question that names the blocks m₁ and m₂ keeps
its own names, and mg on each when it does not say which is pulled.

A picture made only of the question's own arrows has no scene: two cars meeting at a junction,
two balls about to collide head-on, forces on one point, a walk in legs, a boat and the current
(live, 2026-11-25: "Car A ... 20 m/s due North. Car B ... due West at 16 m/s ... First draw a
diagram of the cars before collision" got "I couldn't draw this diagram"). On a message that asks
to see a picture, the reply may describe them in a ```draw block (`scene_drawing/contract.py`,
`VECTORS_DRAW_CONTRACT`): `{"kind":"vectors","layout":"bodies"|"tail"|"chain","quantity":
"velocity"|"force"|"displacement"|"momentum","arrows":[{"name","size","direction","mass"}],
"resultant":true,"after":"together"}`. The server holds each arrow to the question
(`scene_drawing/vectors.py`): its size a quantity the question states, of the quantity's kind;
its direction one the question gives that very value (`scene_drawing/headings.py` reads "due
North", "to the left", "moving left", "30° east of north", "N30°E", "a bearing of 060°", "30°
above the horizontal" as the angle the arrow points, a wind or a current named for where it
comes from, so "a wind from the west", "a west wind" and "a westerly" point east; it gives each
to the nearest value in its clause, else its sentence, and pairs "respectively" in order, so
"swims due north at 1.5 m/s across a river flowing due east at 2 m/s" cannot be drawn swapped;
of equal values, the one whose direction agrees), or an angle to an earlier arrow the question
states ("at right angles"); the mass the question gives that body (tied the same way, or one
stated for "each"); the name the question writes for that body, else none. A picture of bodies
is of them before they collide: a velocity stated after the collision is no arrow of it. Every
other value of the kind the question gives a direction is drawn, and one arrow that does not
check draws nothing: a picture missing an arrow says something else. The server lays it out (`scene_drawing/vector_layout.py`): `bodies` puts
each body behind the point it heads for with its velocity riding on it (a compass picture on N
and E axes, a line of left and right on a ground line); `tail` and `chain` draw the arrows at
their true relative lengths, in stages, from one point or head to tail; `resultant` adds their
sum and its angle, and `after: "together"` adds the bodies moving off as one at the velocity
momentum gives them (in the unit the question states; none when the momenta cancel), both worked out here and written as a card writes numbers; an after the
question does not say (they stick, lock, hold on) is left out. `tests/behavior/physics_diagram_corpus.json`
holds 29 questions that ask for a diagram and 7 look-alikes; `physics_diagram_eval.py` sends
them to a running API.

Where one formula covers different apparatus, a hidden variable that only the picture reads
says which one it is:
- `pipe`: an open pipe and a string share n·v/2L, but a pipe's open end is an antinode;
- `mirror`: a concave mirror and a lens share 1/f = 1/u + 1/v;
- `free_fall`: the speed at the bottom is path-free, but a roller coaster drawn as a straight
  drop shows the wrong motion.

## Clients

`docs/fixtures/physics_replies.json` holds real direct replies and the plain answer each
carries. Three tests read the file:
- `test_physics_reply_contract.py` proves the server still writes those replies. Regenerate
  with `UPDATE_PHYSICS_FIXTURE=1` to accept an intended change.
- The web test (`physicsReplyContract.test.ts`) proves the answer card reads as the plain
  answer on a page with no math renderer (`answerNotation.readableLatexAnswer`).
- The mobile test (`physicsReplyContract.test.ts`) proves copy and read-aloud carry the
  answer, and that `30^\circ` reads as thirty degrees.

## Scanner

A photographed problem goes through the same pipeline as a typed one.

1. The camera's physics tab sends the crop on **Send** with the physics caption. The turn
   asks physics' photo reader (`PhysicsPhoto` in `subject.py`, through
   `services/subject_scan.read_scanned_problem`).
2. `read.py` asks `vision-chat` for the problem as written, then turns any LaTeX into the text
   a student would type: `2 \times 10^{-6}\,\mathrm{C}` becomes `2 × 10^-6 C`, `30^{\circ}`
   becomes `30°`, and `\mu` is µ before a unit and μ elsewhere.
3. The reading is stated under the caption as `I read this as: …`, in the prompt and in the
   stored message (so a follow-up or a regenerate finds the problem, and the chat shows what
   was read under the photo). The turn verifies that reading
   (`_physics_request_text`), and the model writes the reply with the photo, since it may hold
   a diagram the text does not.

A physics caption is physics, never math: math neither OCRs the photo nor claims the
confirmed reading. A photo with no reading gets the unverified physics note.

## Quality bar

`app/tests/modules/physics/corpus.py` holds school questions with hand-worked answers
(g = 9.81 m/s², CODATA constants), must-decline traps, and non-physics negatives.
`test_physics_corpus.py` asserts three things:
- a verified answer always matches its expected value;
- traps decline and negatives are not physics;
- coverage never falls below `COVERAGE_FLOOR`.

The **STEM sweep** (`app/tests/behavior/stem_sweep.py`) checks the whole chat path, not just
the solver. `stem_corpus/physics/` holds 753 turns: textbook questions across 19 areas,
everyday look-alikes, questions that must be declined, `holdout.json`, written after the
fixes below so the coverage number stays honest, `investigation.json`, the September
investigation's 286 questions (multi-part ones list every `parts` value the card must
hold), and `investigation_lookalikes.json`, the everyday sentences its new readers must
leave alone. For each turn it routes the prompt as a
chat turn does and reads the verified answer card (1% tolerance, or half the card's last
place for a rounded decimal card, which the rule writes to two places: 0.15 for 0.1549 is
3% off and right; any unit of the same kind).
It also checks the reply's Given / Required / Formula / Substitution / Answer order (an older
reply's Find counts as Required), flags
calculator notation and an invented zero given, and validates every `simulation` and `graph`
fence against the schema and its own bounds. `test_stem_sweep.py` fails on a wrong number, a
misread turn (a physics question answered as math, or hijacked by a location or settings
reply), a reply out of shape or a broken picture. It holds coverage entry by entry
(`stem_snapshot.json`): 609 of 625 answered, and 193 of 194 with the picture a student would
want. Only a
`projectile_motion` scene beside a path graph (x–y or height–time) counts as the same
picture twice; a v–t graph beside a fall says something the fall does not.

    uv run python -m app.tests.behavior.stem_sweep physics --show

The first run found five wrong verified answers, each now in
`test_physics_sweep_regressions.py`:
- "how long must the runway be" was answered as a time;
- "how long until it reaches the top" was the whole flight;
- a ball rolling off a table was timed as d/v;
- an echo's distance was not halved;
- a hydraulic lift put the car's weight on the small piston.

It also found 17 textbook questions the solver did not recognise; these are now catalog laws.
The nine it still left to the model (recoil, push-off, opposing forces, a decibel ratio,
energy over days, a frequency from d/t and λ, light travel time, gravity at a planet's
surface, two equal charges) are answered now. Their questions and look-alikes are in
`round3.json`.

A fifth round (`round5.json`) put 286 fresh questions through the chat path and found 37
verified answers that were wrong, numbers given to questions that must decline, or parts
dropped. 28 are answered right now and nine declined; none is wrong. Among them: a throw
"straight down" read as up, "30° below the horizontal" read as above, a horizontal throw
with no height timed as a throw up, two trains' speeds read as one train's u and v, a block
on a table solved as an Atwood machine, a push up an incline left out, a radius taken as a
turn's distance, a rolling sphere's spin left out, a spring's "max speed?" answered with its
period, series and parallel resistors summed as series, "three 9 Ω resistors" read as one,
boiling water answered with its warming alone, a height above Earth read as its radius, a
hump's normal force taken as mg, a student's own answer used as a given, a side question's
planet used for the main question, and a question in parts answered one part at a time.
Each is in `test_physics_sweep_regressions.py`.

The September investigation's four strict gaps are closed, each routed to physics and
verified: a river crossing's resultant speed (it was searched on the web), a two-stage
sprint, a pull at an angle with kinetic friction, and refraction with the angle given to
the surface (maths claimed the last three). Its missed clusters are answered too:
momentum (explosions, energy lost, rebounds, bodies named in the ask), optics, a spring's
maximum speed and acceleration, fluids, decibels, a half-life to 1/16, time dilation,
two-stage trips, chases and right-angle legs, and photon, de Broglie and mass-defect
energies. The sweep went from 468 to 574 of 597 answered with no wrong number, and it
found two wrong verified answers on the way, both now declined or answered whole: a
two-stage trip answered as its first stage, and "how many photons per second" answered
with one photon's energy. The laws and their near misses are in
`test_physics_investigation_gaps.py`; the everyday look-alikes are in
`sweep_corpus/physics_investigation.json`.

Still left to the model, by design or for now: series-parallel networks other than one
resistor in series with a parallel group (that one is read, solved and drawn nested, from
`extractors/series_parallel.py`), heating through a phase change, a lap's average velocity (zero, not d/t), Doppler with both parties
moving, a question in parts that needs a law the catalog has no binding for, a plank
balanced with its own weight
at the pivot, and a rod's force at the top of a vertical circle (a string's is the server's:
a negative tension there is a string gone slack).

## What it refuses

A refusal is a decline to the model, labelled unverified, never a guessed number. The
pipeline refuses:
- a question longer than 4,000 characters (it still gets the physics note);
- a number it cannot read whole;
- a stated value of a kind the solve uses, left unbound, and a stated force, speed, length
  or angle of a kind it never uses;
- a statement that asks nothing, and a "what if …" that names no quantity;
- a fall with no stated height (a horizontal throw, a roll off a table, a throw down a well),
  except a throw straight up that comes back to the hand; a throw whose direction is unsaid;
- a chase whose chaser is not read or is the slower, a series-parallel network of any
  other shape ("in parallel with both" is (R₁ + R₂) ∥ R₃, not R₁ + (R₂ ∥ R₃)), heating
  through boiling or melting, the average velocity of a lap, and a downward launch's peak
  height;
- a trip in two stages answered for one stage, two legs that are not along compass axes
  at right angles, and the total path walked, which is not a displacement;
- a law outside its `requires`: a pull that lifts the block, a motor more than 100%
  efficient, an electron accelerated past 2% of its rest energy;
- a count of photons over a stated time;
- what `law_refusals.py` rules out from the question's own words: a fall at g that something
  else acts on or carries (`release.fall_disturbed`, the reader the drawn drop shares): drag
  named in a statement or a condition ("if air resistance acts", "taking air resistance into
  account"; never one that only asks about it, nor "drag-free"), a parachute or a skydiver,
  for a law of the body's speed or place, never its energy at a height (mgh); a slope it moves
  along; a carrier moving sideways or rising (a vehicle's: a stone thrown horizontally from a
  cliff is a launch); a stated acceleration that is not its g; then a speed said to be constant answered by a law of a changing
  speed ("a constant 20 m/s for 5 s covers 200 m"), and a height the body reaches read as
  where it starts ("how long to first reach 15 m" was a launch from 15 m);
- a school g when the question names two bodies whose g differ ("weighs 50 N on Earth: its
  mass on the Moon?" took the Moon's g for the weight), a sideways launch read by the
  one-line SUVAT laws, and a dropped body given a launch speed;
- a follow-up that changes the motion, not a number ("what if it takes 10 s to stop
  instead?" after a steady 20 m/s), and a clause that scales a stated value ("if the
  amplitude is doubled, what is its maximum speed?");
- a wave's speed for an ask about the medium's own motion ("the maximum speed of a
  particle", "how fast does a point on the string move"), which needs the amplitude;
- a result whose kind is not the asked one, and a price ("find the cost"), which no law
  answers;
- a Doppler speed with no direction, or one speed when both parties move;
- a magnification from a virtual image's distance, or a convex mirror's focal length, whose
  sign the conventions disagree on, asked alone. A virtual image's distance itself is answered
  as a size and a side ("virtual, on the object's side of the lens"), with no sign to
  disagree on, and so is a diverging (concave) lens's image, whichever sign its focal length is
  written with: 20 cm from a lens of focal length −10 cm is 6.67 cm, virtual, on the
  object's side, magnification 0.333, upright (owner, 2026-11-13). Asked together with its
  size, any mirror's or lens's image is worked real-is-positive and carded as sizes, its side
  and nature in words (`extractors/optics_image.py`);
- values listed "respectively" for inputs told apart by words ("primary and secondary coils
  with 100 and 500 turns respectively"); a list the law fills in order still binds;
- a question in another language, and a number its writer reads otherwise ("1.200 kg"
  from a Spanish user is 1200 kg; "1 200 kg" from anyone): the readers are English
  grammars, so "Deux résistances de 10 ohms … en parallèle" was one resistor's 0.5 A
  (`turn_reading/readable.py`; chat drops the result whole, `chat/whole_question.py`);
- every refusal listed under Physics in `FEATURES.md` (an unstated collision type, a
  convex mirror's image asked alone, an absolute temperature written as bare "degrees", and the rest).

A multipart reply can draw each checked physics diagram under the part it explains, even when the model supplies only prose. A concave mirror with a known focal length can show parallel rays meeting at the focus without assuming an object distance.
