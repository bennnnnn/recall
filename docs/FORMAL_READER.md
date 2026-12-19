# Formal reader: the model writes the question down as maths, the server computes

Owner (2026-11-16): "Don't try to solve the problem by having different wordings. We need a
system that understands different wordings. A checked answer need not be verified as long as
it is correct. A list of different wordings in all the languages is bad."

## The idea

Models rarely misread a STEM question. They slip on the arithmetic, the algebra or the units.
So the work is split by what each side does well:

1. **The model reads.** Any wording, any language. It writes the question down as maths
   (`services/formal/problem.py`): each given value with its unit and the question's own
   words for it, the unknowns with their units, the equations of the science that join
   them, the target and the unit asked. It names no catalog law and matches no phrase. It
   also gives its own final answer.
2. **The server computes and checks** (`services/formal/solve.py`, in the SymPy pool):
   - every given's words are in the question and say its number (a count in words, "dos
     resistencias", up to twelve);
   - a constant the question does not state is a standard one (`formal/constants.py`);
   - an equation is plain arithmetic in the setup's symbols, walked as a tree
     (`law_binding/expression.parse`), never executed, and writes no value of its own
     (only factors like 2 or 1/2);
   - both sides of every equation are the same kind of quantity (pint), and a sine's
     argument has no unit;
   - SymPy solves the system; a value the physics rules out (a negative time) is set
     aside; the solution satisfies every equation when put back;
   - the answer is in the unit the question asked for.
3. **Agreement.** The server's answer and the model's own are compared (1%). In every
   measurement below, a setup whose answer agreed with the model's was never wrong.

The physics reader is `modules/physics/formal_read.py`. Maths and chemistry would bring
their own prompt over the same engine.

## Measured (2026-11-16, OpenRouter, `app/tests/behavior/formal_eval.py`)

Questions: the physics holdout (written after the fixes, never tuned on), 45 of them
reworded the way students type (`formal_corpus/physics_reworded.json`: text-message style,
values reordered, an irrelevant aside) and 30 of them translated into Spanish, French,
Amharic and Russian (`formal_corpus/physics_translated.json`). The measure is a correct
final number (1%, any unit of the same kind), not a verified one.

- **today**: the app's own solver when it answers, else the reply model alone.
- **formal**: today's solver when it answers; else the server's answer to the model's
  setup when it agrees with the model's own; else the reply model alone.

Corrected grading (a unit in the question's own script, "35 м/с", is read by its number),
second run:

| Set | Questions | App's solver reads | Today, Free (Qwen 3.7 Flash) | Formal, Free | Today, paid (smart-chat) | Formal, paid |
|---|---|---|---|---|---|---|
| English holdout | 89 | 89 | 89 (100%) | 89 (100%) | 89 (100%) | 89 (100%) |
| English reworded | 45 | 35 | 44 (98%) | 45 (100%) | 45 (100%) | 45 (100%) |
| Spanish | 30 | 0 | 27 (90%) | 30 (100%) | 30 (100%) | 30 (100%) |
| French | 30 | 0 | 26 (87%) | 29 (97%) | 30 (100%) | 30 (100%) |
| Amharic | 30 | 0 | 24 (80%) | 28 (93%) | 29 (97%) | 29 (97%) |
| Russian | 30 | 0 | 26 (87%) | 30 (100%) | 30 (100%) | 30 (100%) |
| **Translated, all** | **120** | **0** | **103 (86%)** | **117 (98%)** | **119 (99%)** | **119 (99%)** |

The setup was written by smart-chat. The first run (before the grading fix) gave the same
picture for Free: 101 (84%) today and 118 (98%) with the server's answer.

- **Safety:** across both setup writers and every set, 430 setups agreed with the model's
  own answer, and none of them was wrong.
- **Reach:** a setup was solved and agreed for 89–93% of the translated questions and
  71–80% of the reworded ones, with no word rule; refusals fall back to today's path.
- **English:** the solver reads the holdout whole and 35 of 45 rewordings; the model alone
  answered the other ten correctly, so English shows no gain on these sets.
- **Escalation** (the stronger model writes the setup again on a disagreement) changed
  nothing measurable; it is not worth its call.

Refusals, by count over both writers and all sets: `no setup` (the model left out the
target), a symbol no equation gives the kind of, `no real solution`, units of an equation, a
constant outside the table (`n_air` then; since 2026-12-18 air's or a vacuum's index, 1, is
accepted when the given quotes the medium's name in a refraction question; a spring's `k`
taken for Coulomb's), a quote the question does not hold, a unit pint does not read.

## Disagreements: who was right (owner's condition, 2026-11-16)

On the turns the app's solver did not answer (English rewordings and the four translations),
the server's answer (setup by smart-chat, its own answer agreeing) against the reply model's,
over two runs:

| Reply model | Same answer | Rounding only (both right) | Differ | Server right | Reply right |
|---|---|---|---|---|---|
| Qwen 3.7 Flash (Free) | 198 | 5 | 36 | **36** | 0 |
| smart-chat (paid) | 235 | 4 | 0 | – | – |

The 36 are the model's own slips: a projectile's range (28.6, 31.7, 32.4 or 54.7 m for
31.04 m), a time of flight (2.56 s for 2.638 s), a braking time (4.5 s for 4 s), a tension
(6,900 N for 6,786 N), a slide of 229.5 m for 22.94 m. A reply in Cyrillic units ("35 м/с")
is the same answer: the first run's grading counted 14 such replies as different, and they
are counted as the same here.

So the server is right in every disagreement, and finalize overwrites a card no right working
reaches (below): a card the reply's own arithmetic works out stands.

**Arabic and Hindi** (the kept experiment's questions, 40 each, `formal_corpus/translated/`,
one run): Free's replies go from 72% to 85% right in Arabic and 60% to 85% in Hindi, paid's
from 92% to 95% and 88% to 98%. Where the setup's own answer agreed with the server's, they
differed from the reply 20 times (15 Free, 5 paid), and the server was right all 20. The one
question the reply got right and the server wrong (a lens, in Hindi) was a setup whose own
answer disagreed with the server's: that is why finalize requires them to agree.

## In the app (physics, `formal_reader_enabled`, on)

- **When:** a physics turn (the turn's read says physics) that no solver answered and the
  server did not write itself (`ctx.verified_subject` and `ctx.instant_reply` both None).
  A turn a solver answered is read too, before its answer is checked: below.
- **Beside the reply:** the setup read (`physics_setup` lane, smart-chat) and the solve
  start with the reply (`chat/formal_turn.py`). Model calculations are held until finalize
  so the phone and saved chat receive the settled answer together.
- **What the setup writes** besides its givens and equations: `asked`, one entry per part
  ("a" to "h", "" for the whole question) with the model's own answer, and `checks`, the
  relations the question's values must keep (a stated balance, an equilibrium, MA ≤ VR),
  each with a few words saying why. A part whose setup answer is not the server's is left
  out.
- **At finalize** (`formal_answer` pass, after `working_check` has made the reply's answers
  cards), waiting at most `formal_wait_seconds` (4 s since 2026-12-18; 2 s before) from the
  stream's end, the second reader below included, one authority for the answer
  (`chat/worked/formal_cards.py`, G8 round 2026-11-18):
  - the question's values break a check (a lever "used to balance" 1200 N by 80 N at 2 m
    and 3 m): the reply opens with one line per broken relation in the reply's language
    ("These values can't all be right: a balanced lever has equal moments on each side,
    but here 2400 N·m ≠ 240 N·m."), and no card changes; a check holds within the rounding
    its givens are written to (each capped at 5%), "dropped from 12 m, it lands at 15 m/s"
    being 15.3 to two figures;
  - the setup lacks a value its one asked quantity needs, or rests on an assumption the
    question doubts (`missing`), and the reply still states a value of that quantity: it
    opens with one line naming what the question does not give ("The question doesn't
    state the coefficient of friction, so the number below rests on an assumption."); a
    reply answering in terms of it stands;
  - a single-part scalar physics reply with an accepted setup and worked rows uses the
    server's givens, equations, substitutions and answer, unless its own working reaches its
    answer card and the setup is no relation the server checked against the question
    (`from_relations`): a worked answer stands (the owner's rule). Closed app pictures already
    attached to the reply stay. For an answer-only request, the working is omitted. No
    rebuild replaces a reply to a verdict a number does not state ("constructive or
    destructive?", "does it float?"), nor one that writes a constant the setup put otherwise
    (g = 9.81 in the reply, 9.8 in the setup) (`formal_workout.rebuild_fits`); a name the
    setup spelled with an empty subscript prints bare, and values carry six figures.
  - for other replies, each card is held to the server's value for its part, card to card, in any
    unit of its kind (100 cm² is 0.01 m², 50 Ω a resistance), paired by the part's letter or,
    when the reply letters its parts its own way, in order within each kind. A card stands
    within its own rounding (and 0.5% of drift from a working that rounded on the way), for
    any standard value of a constant it uses (g as 9.8, 9.81 or 10: the book's g = 10 gave
    250 Pa, which the old check stamped 245); a card worked from numbers the reply never
    wrote read the question another way and stands too, and so does a card the reply's own
    working works out (its last line of arithmetic, on numbers the reply writes, comes to the
    card's value; a formula in symbols or a value stated alone works nothing out): the
    server never stamps its value over a worked answer it contradicts (owner's rule; the
    reading left a rocket's weight out and carded 50 m/s² over a working's right 40.2,
    textbook round 2026-11-26). Any other card, one no working reaches, gets the server's
    value, with "Worked out again from the values in the question:" above it, marked
    `verified: false`.
    The card check updates existing cards in place and removes duplicate answer cards.
  - a worked card the server's value contradicts is never passed over in silence
    (`chat/formal_tiebreak.py`; physics round 2026-12-17: a crowbar's 9900 N, its arms
    swapped, stood under the server's 81.8 N). A second reader independent of the first and
    of the reply's model reads the question (`services/formal/readers.py`: the first of
    `physics_setup_second` and `physics_setup` whose company is neither the reply's nor the
    first reader's; with none, no tie-break runs and the reply stands, unchecked; a smart-chat
    reply, read first by free-chat, has none), within `formal_tiebreak_wait_seconds` (2 s)
    and what is left of `formal_wait_seconds` on the deadline every wait beside the reply
    shares (a figure's wait spends it too). It is asked only for a reply the server may
    rebuild at all (the one test both rebuilds pass: a working, the chat's terms, every request the question
    makes answered, so an "Explain why …" beside the value keeps the reply), and only when
    every card the reply ends on pairs with a server value. Sided with the server on every
    contested card, the server's working takes the reply's place whole (the answer alone when
    the question asks for just the answer), under "Worked out again from the values in the
    question:"; sided with the reply, or undecided (no reading in time, a third value, the
    cards split, a second reading whose values break a stated relation), the reply stands,
    unchecked. A server value is never stamped over a working.
- **Wait and cost** (130 turns, smart-chat): median 0.99 s, p90 1.5 s, max 3.6 s for the
  setup read; $0.18 per 1,000 turns. It runs beside a streamed reply that usually takes
  longer, so finalize rarely waits; the wait it does take is logged (`formal answer: reply
  …, waited … s`). A worked reply's text is held whole until finalize,
  so this wait is the first text's too: logged on main (2026-12-17), finalize waited 0 s on 369
  of 413 turns, under 0.9 s on 411 and the 2 s then allowed on 2. The 4 s since 2026-12-18
  covers both readings: main's worst case (2 s, and 2 s more for a second reader) is unchanged.
- **The adapter:** `SubjectAdapter.formal` (`SubjectFormal`, guarded), so chat reaches it
  through the registry; maths has its word problems' reader (below), chemistry answers None.

## Maths word problems (`math_formal_reader_enabled`, on; owner, 2026-11-30)

Word problems were read by rules on their words, one reader a wording: a proportion took its
three numbers in order ("3 pencils cost $1.20. How many pencils can I buy for $4?" was a
checked 1.6), a price's card lost its dollar ("how much do 10 cost?" was a checked `4`), and
discounts, interest, change from a payment, a total shared in a ratio, two workers, mixtures
and the templates' ages, tickets and consecutive integers each had a reader of their own.
They are retired; notation stays deterministic (an equation, an expression, `15% of 80`, a
percent change between two numbers, a ratio to simplify, rounding, sequences, sets).

- **The reader:** `math/formal_read.py`, maths' prompt over this engine. A sum of money's unit
  is `currency:` and the currency as the question writes it beside that amount
  (`currency:$`, `currency:ብር`, `currency:ETB`): the given's own words must hold the mark,
  one currency a setup, the answer in the givens' (`services/formal/money.py`; no table of
  currency names). pint reads them all as one kind, so a price never adds to a length. A
  percentage is a fraction by its unit, never divided by 100 in an equation.
- **When:** a turn the read calls maths that no solver answered; a typed word problem asks no
  model before the reply (the pre-reply translation and extraction are skipped).
- A maths answer based on a model's interpretation stays unverified even when the
  calculation agrees with the draft, unless two models of different companies read it
  alike (below). Matching money answers still use the source currency.
- The reader can bind source quantities to server-owned percentage changes or
  one-dimensional average motion. Linear problems can also bind a multiplier and a
  fixed adjustment, including source numbers written as words. The server builds the equations and requires a
  complete, unique solution within the relationship's domain. Successive changes
  reuse the same intermediate quantity. Average speed sums leg lengths, and
  average velocity sums signed displacements.
- A complete supported calculation can replace the working and all its answer cards
  together. A multipart plan must ground each target in its matching question part. The app leaves it unverified because the interpretation
  came from a model. An open-ended equation can still correct an arithmetic slip,
  while a draft with coherent but different working keeps its own calculation.

Measured live (2026-11-30, port 8003, `formal_corpus/math_word_problems.json`: 20 problems in
English, Spanish and Amharic with $, €, ₹, ETB, ብር and shillings, each on Free and Pro):

| | Card right | Card wrong | No card | Checked (all right) | Money card in its currency, to the cent |
|---|---|---|---|---|---|
| main, Free | 18 | 0 | 2 | 11 | 2 of 11 |
| main, Pro | 18 | 0 | 2 | 11 | 2 of 11 |
| formal reader, Free | 18 | 0 | 2 | 17 | 10 of 11 |
| formal reader, Pro | 18 | 0 | 2 | 17 | 10 of 11 |

A card is checked only when it states the server's value to its own places or the rounding
asked, with its sign (209 is no 210, 5 is no -5; review of #2641); the one right card left
unchecked on each plan is an age the reading took as a pure number while the card said years.
The two with no card are replies in prose (the Amharic one, consecutive integers): a card is
never added. "3 pencils cost $1.20. How many pencils can I buy for $4?" 20 times on Free and
10 on Pro: every card a checked 10 (one Free reply in prose, right); with #2641's first
rules, 3 of 10 Free cards were 20. "How much do 10 cost?" 10 on Free and 5 on Pro: every card
right, 12 a checked `\$4.00`, 3 Free cards the model's own right value unchecked where it
wrote a dollar sign inside its maths. "A pack of 500 sheets costs $2. What is the cost of
one sheet?": a checked `\$0.004` on both plans, never `\$0.00`: a sum of money below ten cents
keeps its figures; from ten cents up it is written to the cent (≈ where it rounds), its
thousands grouped (`\$10{,}440.13`; owner, 2026-12-02).

- **Wait:** the setup read takes a median 0.95 s (p90 1.14 s, max 3.51 s, 93 reads) beside
  the reply; finalize waited 0 s on 92 of 95 turns (max 1.08 s). The first word is not later:
  on the problems the model wrote on both, a median of about 2 s against main's 2.43 s.
  Nine problems a rule answered instantly on main (0.7 s) are now the model's reply.

**Harder US grade-7 questions (2026-11-16).** 33 two-step questions (an average over two
legs, efficiency from a pulley's work, mixing water, a heater's time); the catalog solvers
answer 16. Three fixes came out of them, each for every question of its kind:
- a percentage is asked as `"%"` and written as the plain ratio (a setup with `* 100` is
  refused, as any number written into an equation is);
- a standard constant named with no value takes the table's when only one constant is of
  its kind (water's specific heat), and is refused when more than one is (a speed);
- a unit after a slash is all denominator (`J/kg*K` is per kilogram per kelvin).

Rerun on the translated and reworded sets afterwards (365 questions, setup by smart-chat):
299 answers used, all right; 112 of the 120 translated questions answered.

## Every checked answer held to a second reading (`physics_cross_check_enabled`, on)

The live QA round of 2026-11-22 rephrased textbook questions the way students type them and
found three checked answers wrong out of 100: the catalog readers bind values by unit and
keyword, so "slowing down at 3 m/s^2 for 4 s, at the end it is going 8 m/s" bound +3 m/s²
and started at −4 m/s, and "kicked sideways at 15 m/s off a 30 m cliff, its vertical
velocity after 2 s?" was a fall in one line (v = 2s/t − u = 15 m/s for 19.6). The solver
then certified the wrong reading. A solver value is never stamped over a reading that
contradicts it (owner, 2026-11-18), so every checked physics answer is now held to this
reader's reading of the same question (`modules/physics/cross_check.py`):

- **When:** a physics turn a solver answered with numbers (`PhysicsSubject.solve`), before
  the reply is written. The setup read starts once the solve verifies (the solve takes
  milliseconds) and the turn waits at most `cross_check_wait_seconds` (2 s) for it, and as long
  again for the second reader on the rare turn it is asked (below). Each
  separate question of a message is read on its own, one after another, as it is solved
  (the SymPy pool runs one solve per user at a time).
- **The comparison:** for each value the reading asks, the server's value for it (across
  its constants' band) and the setup's own answer; the solver's values are paired with them
  by kind (pint; an angle is its own kind), in any unit of the kind (a temperature also as a
  change: a 10 K rise is a 10 °C rise), within 2%. Work, acceleration, temperatures and
  other signed quantities retain their signs. Only velocities without a stated positive
  axis may use either direction convention; an explicit magnitude request keeps the
  positive sign of its result. Unicode unit powers are preserved before compatibility
  normalization, so `m/s²` and `m/s^2` compare as acceleration. The
  smaller side must be covered by the larger: a card may show more than was asked (both
  balls' speeds after a collision), a partial solve less than the reading asks.
- **Agree:** the check stands, the reply as before. **Disagree** (a value that matches none
  of its kind, or a reading that asks only for other kinds): the solver's block is dropped
  and the turn is an ordinary unverified physics turn, the model's own reply with the
  unverified note, held at finalize to the formal answer like any other (above). Never the
  solver's value checked.
- **Only a value the server solved is a reading.** A setup the server could not solve ("no
  setup", "no real solution"), or an ask it left unsolved, holds only the reading model's
  own arithmetic, and that never takes a checked answer away: a reader's 4.22 s for a cliff
  throw the solver had right at 4.82 s dropped the check on two of the owner's four live
  turns (2026-11-23). When the first reading is unsolved and its model's own arithmetic
  disagrees, a second reader from another company (`physics_setup_second`, free-chat) reads
  it, and a second solved reading that disagrees drops the check. Re-scored on the kept
  readings of the 422 questions below: 273 right checks kept and no wrong one, with a second
  read on 5 of 279 checked answers; the guess counting alone kept 269, two readers every time
  271 (`cross_check_eval`).
- **No reading** (late, failed, the spend cap, a setup that asks no value, units neither side
  reads): the check stands, as it did before. Measured, every such case was right (3 to 4 of
  about 280 checked answers a run, all late reads); dropping them too cost those checks and
  removed no wrong one. With the reading model down, the solvers are as they were before.
- **An unsolved setup** stands only when it raises no doubt, or the second reader asked on
  its doubt brings no solved reading against the answer (above). On its own, with no second
  reader, it let one wrong answer of the 422 through.

Measured (`app/tests/behavior/cross_check_eval.py`, 2026-11-22): 419 physics corpus
questions with one numeric answer reworded casually by Claude Haiku 5.5 (every number kept,
`formal_corpus/physics_casual.json`) and the QA round's three, solved offline as the turn
does, read by smart-chat:

| | Checked right | Checked wrong | Unchecked |
|---|---|---|---|
| main (no cross-check) | 274 | 7 | 141 |
| main + the two reader fixes below | 275 | 4 | 143 |
| with the cross-check | 269 | 0 | 153 |

- The reading's wait (eval, six at once): median 0.71 s, p90 1.19 s; 1% of reads came after
  2 s, and their checks stood. That wait is the cost on every checked physics turn, before
  its first word.
- Checks lost on answers that were right: 6 of 275 (2%), each a misreading by the setup
  model (a collision's signs, a refraction angle measured from the surface, a car that
  stops before the time asked). A second setup model (Claude Haiku 5.5) asked on every turn
  recovered none of them and read slower, so it is asked only on a doubt (above).
- Every wrong checked answer the reworded set holds was caught: the two above, a spring's
  average force read as its final one, a ball on Earth "ignoring the moon's 1.6 m/s²" timed
  with the moon's, and "accelerates at 2 m/s^2 for 3 s and ends up going 15 m/s" read with
  15 m/s as the start.

The two misreadings of the QA round are also fixed in the reader, each for its kind: slowing
or braking "at" a rate, in any tense, signs the rate (`catalog/suvat.py`), and the words for
a level launch are one set (`extractors/launch_direction.LEVEL_LAUNCH`, "sideways" added) for
the projectile laws, which read its 0°, and the one-line laws, which decline it.

## One model reader

This replaces the MODEL_READER experiment (`docs/MODEL_READER.md`): a model read into one
of the catalog's laws, run only in shadow. Its code is removed (`modules/model_reader/`,
`physics/model_read.py`, `chemistry/model_read.py`, the chat shadow and its trace fields and
settings, `law_binding/model_read.py` but for `excluded`, now in `law_binding/words.py`).

What stays:
- its 600 translated questions (Amharic, Arabic, Spanish, French, Hindi; 40 each of maths,
  physics and chemistry a language), now `formal_corpus/translated/`: `formal_eval.py`
  measures physics on them (the `-reader` sets) and maths and chemistry will be measured on
  them next; `test_formal_corpus.py` holds every id to a corpus entry;
- the catalog readers, the fast path: a question they read is solved with no model call,
  and the formal reader is never asked. They get no new wording rules;
- maths' own typed read (`math/tools/llm_extract.py`), the next to go, when maths has a
  formal reader (after the graph-drawing work merges).

## Not doing

- No wording lists, in any language: a miss is fixed in the engine or the prompt for every
  question at once (a constant in the table, a unit pint reads), never with a phrase.
- No number a student sees comes from the model's arithmetic when the server's disagrees,
  unless that arithmetic is right on its own numbers (the owner's rule: the server never
  stamps its value over a right worked answer; a slip, such as a value rounded too soon, is
  the server's to correct).

## Two models agreeing (owner, 2026-12-18)

One model's reading never checks a card: a reply and a setup by one model can share one
misreading. Two models of different companies reading the question alike can, physics and
maths alike (`chat/formal_turn.py`; `formal_two_reader_check_enabled`, on: off, no
reading checks a card and the readings correct and replace as before):

- **The reader:** the setup lane (`ROUTING.physics_setup`), or its second
  (`physics_setup_second`) when the setup lane's company wrote the reply, chosen once the read
  has set the reply's lane (`services/formal/readers.py`, `first_reader`). A company is the
  catalog entry's `provider` (`model_catalog.company`); an entry served only by the router
  (`openrouter`) has none, and an alias with none never counts as another company's (every
  text lane names one, `test_every_model_lane_that_reads_or_replies_names_its_company`). The
  answer names its reader (`FormalAnswer.reader`); finalize compares it with the model that
  actually wrote the reply, so a fallback to the reader's company only costs the check. No
  backup stands in for the reader: a read that is refused or rate-limited reads nothing
  (`services/formal/reader.py`, the refusal fallback off), as a backup of another company,
  maybe the reply's, would be named the chosen reader's (review of #3129).
- **The tie-break** of a contested worked card (above) is read by a third company's model:
  neither the reply's nor the first reader's (`tiebreak_reader`). The lanes hold two reader
  companies, so a smart-chat reply (Pro's maths lane), read first by free-chat, gets no
  tie-break and stands, unchecked: a company re-reading its own reading settles nothing.
- **No doubt of the reading** (`services/formal/doubts.py` `reading_doubts`, `FormalAnswer.doubts`):
  every number the question writes is one an answer is worked out from, a standard constant
  it states included (`services/formal/left_out.py`: an item's number, a unit's power, a
  digit in a name such as H2O and the precision asked are no values; an angle written in
  degrees is excused by the sine, cosine or tangent the question states beside its name and the
  setup used, and only the angle that ratio is stated for: never one whose ratio it merely
  happens to be (a 60 s wait is no angle for cos 60° = 0.5 s, a rope's 53° none for the 0.6
  stated as sin 37°; nor is water at 60 degrees centigrade, "grados centígrados" or "градусах
  Цельсия"; review of #3129), but a stated ratio is a value of its own: Haiku read "sin 37° = 0.6" and used the exact sine, and every ramp value moved from the
  book's, 6.34 for 6.32 m/s, live 2026-12-18; the physics prompt asks for the stated ratio), and no percentage given is written into a bare
  equation instead of the server's named relation: two models read "$80 after a 20%
  discount" as 80 × 1.2 alike (`test_matching_model_equations_cannot_verify_a_wrong_answer`),
  and no value the question gives breaks a relation the setup states (`services/formal/doubts.py`).
- **Shared misreadings** (review of #3129, `test_formal_shared_misreadings.py`): the right
  numbers in an equation of another quantity, which the server solves as well as any.
  - Each place a number is written counts: "rides 10 km at 20 km/h and returns at 10 km/h"
    read as (20 + 10)/2 used one 10 and left the 10 km out (`left_out.py`).
  - An answer of a quotient kind (a speed, a price per kilo, a density) that is the plain mean
    of the givens of its kind it is worked from is an average of rates by count, right only
    when what each is per (each leg's time) is equal: "walks to school at 6 km/h and back at
    4 km/h" averages 4.8, not 5. It costs a right mean of rates its check, never its value.
  - A number written as an ordinal ("the 3rd second", "3e seconde", "3-ю секунду") is a
    position, never an amount: a setup that takes it for t = 3 s solves the first three
    seconds (9 m for the 3rd second's 5 m) and is refused, as a time of day is
    (`services/formal/ordinals.py`). A pure count may still take it ("the 10th term"), and an
    ending that is the given's own unit is that unit: "charge 2e" in e is two elementary
    charges.
  - A quote held to a run of the question's words leaves no word out that the question writes
    elsewhere: "car B moves at 20 m/s" for "car A moves at 20 m/s and car B moves at 30 m/s"
    is kept whole, and refused (`services/formal/quotes.py`); so is one whose left-out word
    stands only in another sentence ("Two cars, A and B, …"), and one whose one-letter name
    is not the word right beside its value ("Q at 60 km/h" of "P at 60 km/h and Q at 40").
    A quote or a run is in the question only on its numbers' boundaries: "5 m above the
    ground" is not in "15 m above the ground".
- **The card:** the card states a value the server solved from that setup to the card's own
  places, signed, the server's own value and not a constant's range (`formal_cards._exactly`;
  a card of one place, 31.1 for 31.07, stays unchecked, and so does 36.10 for 36.06 m/s at
  g = 10, live 2026-12-18). A second form of the value in brackets is held to it too, at
  its own places: "84.00 % (0.848)" states 84.8 % beside 84 % and stays unchecked
  (`formal_cards._every_form_exactly`, review of #3129). A card that writes a unit states the
  server's value in that unit only: 0.26° is no statement of 14.93° (its radians), nor
  0.84 % of 84 % (`formal_cards._in_card_unit`'s `strict`). It is then `verified: true`, worked
  or not, and never replaced
  (`held_to_server`'s `solved`). The reader's own guessed numbers are not asked: two readers
  wrote a ramp's right equations and guessed 7.07 and 6.15 m/s for 6.32 and 5 (live,
  2026-12-18). Those guesses still decide, as before, which values may replace a card: a card
  that disagrees is replaced only by a value whose setup's own answer agrees, unchecked.
- **Angles a reader converts itself:** the server holds an angle in degrees in radians, so
  a side that writes pi beside an angle in degrees or an inverse function (`sin(theta*pi/180)`,
  `atan(r)*180/pi`) has its 180 read as pi radians and converts once (`solve._in_radians`); any
  other 180 is still a value an equation may not write. The physics prompt asks for no
  conversion. Haiku wrote `pi/180` on the cliff question and every reading was refused (live,
  2026-12-18).
- **Quotes and in-between symbols:** a quote whose words are stitched ("table top, which is
  1.25 m" where the question says "the table, which is …") is held to its longest run of the
  question's own words that holds its number (`services/formal/quotes.py`), so the number is
  still grounded and a number the question lacks is still refused. A symbol the setup uses
  without declaring takes its kind from an equation it is alone in, or from solving the one
  equation where it is the only symbol without one (`t` in `h = g*t**2/2`;
  `maths.infer_units`). Live on the ramp question, 2 of 8 Haiku readings were refused on a
  stitched quote and 3 of 10 readings on an undeclared fall time or acceleration
  (2026-12-18); those saved readings all solve now.
- **A part with a word for its answer:** a part the setup names nowhere ("is it rising or
  falling", read as a symbol no equation uses) is dropped from that reading, and the other
  parts are still answered (`solve._answerable`); an asked symbol only an equation uses is an
  unknown of its own. A reading that names no asked value, or the named relations missing
  one, is still refused. Two of six readings of a kicked ball's six parts were refused whole
  before (live, 2026-12-18).
- **A card padded with zeros:** a card whose last places are zeros its working never wrote
  ("alpha = 14.9°" carded 14.90°, Free and Pro alike, for the true 14.93°) takes the server's
  digits at its places, unchecked, when the server's value, across its constants' range,
  rounds to the figures the card does know (`worked/padded_card.py`). The working's 14.9 is
  not contradicted, so the owner's rule on working still holds; a zero the working wrote
  ("t = 2.40 s") and a precision the question asked keep the card as written.
- **What it cannot catch:** a misreading that uses every number in an equation of the right
  kinds and that both models make: a "from rest" read as a constant speed, d = vt, by both;
  "falls freely for 4 s, how far in the last second?" read as the whole fall, h = gt²/2 =
  80 m for 35 m (kept as a strict expected failure in `test_formal_shared_misreadings.py`).
  Nothing in such a setup shows it; only the question's words do. Agreement of two companies
  makes it rarer; it does not make it impossible.

