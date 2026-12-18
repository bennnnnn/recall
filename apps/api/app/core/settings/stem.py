"""Maths, physics and chemistry: SymPy bounds and pool, model extraction, scan OCR."""

from pydantic import BaseModel


class StemSettings(BaseModel):
    math_tools_enabled: bool = True
    # Physics has its own switch: off, a physics question is the model's, unverified, while
    # maths keeps its tools (it rode on math_tools_enabled before).
    physics_enabled: bool = True
    chemistry_enabled: bool = True
    # A calculation no solver checked: the model writes its parts in a ```worked block and
    # the server lays them out as a verified reply (``chat.worked.worked_turn``). Off: the model
    # writes the layout itself, as before.
    worked_layout_enabled: bool = True
    math_max_expr_length: int = 256
    # Polynomial solve shape bound — refuse before the 5s SymPy pool, not
    # only by character length (x^40 is short and still pathological).
    math_max_poly_degree: int = 8
    # Dense enough for a smooth SVG polyline; larger dumps (300+) blow up
    # chat bubbles and FallbackMarkdown when the rich renderer dies.
    math_graph_max_points: int = 96
    # SymPy solve/simplify/integrate run in the SymPy process pool (core/sympy_executor.py:
    # they're sync and CPU-bound, so never on the event loop or a thread); this bounds how
    # long a single pathological expression can hold its worker, which a timeout kills,
    # before the chat turn falls back to an unverified reply. Every subject's solve:
    # maths, physics and chemistry.
    stem_solve_timeout_seconds: float = 5.0
    # Isolated 1-worker process slots (not one shared N-worker pool — a
    # timeout must SIGTERM only the runaway). Interactive slot wait is *not*
    # the 5s solve timeout; 1+1=x must not sit 60s behind an integral.
    sympy_max_workers: int = 3
    sympy_queue_wait_seconds: float = 2.0
    # Reading a message (its subject, plan and maths and physics intents) runs in the same
    # pool (core/readings.py). Normal messages read in milliseconds; past this the turn
    # reads no subject and the model answers without a verified solve.
    subject_read_timeout_seconds: float = 3.0
    # Pool slots solves may not fill, kept for those readings (core/sympy_slots.py): with
    # three workers, solves run two at a time and a reading always finds a slot. A
    # reading still uses an idle solve slot. 0 shares every slot, as before.
    sympy_reading_reserved_slots: int = 1
    # modules/math/image_extract.py's vision-chat call is a network round trip, not
    # local synchronous SymPy work — reusing stem_solve_timeout_seconds's 5s
    # budget (sized for CPU-bound solve/integrate) cut off OCR calls that
    # were still legitimately in flight.
    math_image_extract_timeout_seconds: float = 20.0
    # Gate-fired-but-regex-extract-None turns get one hidden structured
    # extraction call on a fast alias before the honesty note (the "Couldn't
    # verify under a correct ∫ x²" path). Only that already-failing path pays;
    # gate-miss and regex-hit turns make no LLM call. The result is never
    # trusted — it reaches the user only when SymPy verifies it. If the primary
    # structured provider times out or returns invalid JSON, the configured
    # secondary provider gets one bounded attempt before the path declines.
    math_llm_extract_enabled: bool = True
    math_llm_extract_timeout_seconds: float = 2.5
    # Algebra word problems ("three times as old", "tickets cost $5 and $8"):
    # a bounded structured call translates them into unknowns and equations,
    # with one provider-independent retry on timeout or invalid JSON. Results
    # reach the user only when every number is stated in the problem and SymPy
    # finds exactly one solution in the stated domain.
    math_word_problems_enabled: bool = True
    math_word_problem_timeout_seconds: float = 3.0
    # A maths turn the read says asks to see a picture (a figure, a graph, a number line)
    # gets one structured call that reads what to draw and the values the question states;
    # the server draws it from those values (``math/figure``), only when every number is
    # one the question writes. It runs beside the reply, which waits at most
    # ``figure_wait_seconds`` for it once its text is done. Off: no picture is read.
    figure_read_enabled: bool = True
    figure_read_timeout_seconds: float = 4.0
    figure_wait_seconds: float = 2.0
    # A maths turn that asks to see nothing still gets the figure when one helps teach it (a
    # shape it measures, angles, points, a number line, a line's graph): the same read, told
    # to draw only then, and the same checks. Off: only a question that asks gets one.
    teaching_figures_enabled: bool = True
    # The same maths turns let the reply describe its picture in a ```draw block (3D scenes,
    # word problems' shapes): the server checks every item against the question and draws
    # the rest (``math/drawing``), and the reply's checked picture stands in for the read's.
    # Off: no reply is asked for one, and a block a reply writes anyway is dropped.
    draw_descriptions_enabled: bool = True
    # A physics turn the solvers did not answer: a model writes the question down as maths
    # beside the reply, the server solves it (``physics.formal_read``, ``services.formal``),
    # and finalize waits at most ``formal_wait_seconds`` for it from the stream's end, the
    # second reader on a worked card it contests included (``chat.formal_tiebreak``). A reply
    # whose final value differs gets the server's (docs/FORMAL_READER.md). Off: the reply
    # stands as written.
    formal_reader_enabled: bool = True
    # A maths word problem (prices, proportions, rates, percents of an amount, ages): the
    # same reading, with maths' prompt (``math.formal_read``), in place of the rules on its
    # words. Agreement can normalize a card's format. Off means the reply stands.
    math_formal_reader_enabled: bool = True
    formal_read_timeout_seconds: float = 6.0
    # The most a worked reply is held after its stream ends for the server's answer, both
    # readings together (a worked reply's text is held whole until finalize): 4 s since
    # 2026-12-18 (owner), as the first reader, of another company than the reply's, was
    # sometimes out at 2 s. Main held 2 s for the first reading and 2 s more for a second,
    # so the worst case is unchanged; 411 of 413 logged waits were under 0.9 s (2026-12-17).
    formal_wait_seconds: float = 4.0
    # The second reader of a contested worked card (``chat.formal_tiebreak``) waits at most
    # this, and never past ``formal_wait_seconds`` from the stream's end.
    formal_tiebreak_wait_seconds: float = 2.0
    # A card is checked (green) when a model of another company than the reply's wrote the
    # question down, the server solved it to the card's value and nothing put the reading in
    # doubt (owner, 2026-12-18; ``chat.formal_turn``, docs/FORMAL_READER.md). Off: no formal
    # reading checks a card, as before; the readings still correct and replace as they did.
    formal_two_reader_check_enabled: bool = True
    # A practice card's question is solved by the checked solvers (``chat.quiz_check``): a
    # card none of whose options is the server's answer goes, and a key on another option
    # moves only when the card's own working reaches the server's. Finalize waits at most
    # ``quiz_check_wait_seconds`` for every card at once. Off: only the card's own working is
    # read (its second thoughts, its arithmetic).
    quiz_check_enabled: bool = True
    quiz_check_wait_seconds: float = 3.0
    # An answer to a shown card waits at most this long for the server's solves before the
    # reply begins (``chat.card_grading``); then the card's note grades by its key.
    card_grading_wait_seconds: float = 2.0
    # A physics turn a solver did answer is read the same way, and the solver's answer is
    # held to that reading: one that differs leaves the question to the model, unverified,
    # never the solver's value checked (``physics.cross_check``). The turn waits at most
    # ``cross_check_wait_seconds`` for it, twice that on the rare turn a second reader is
    # asked; with no reading in time the check stands. Off: every solver answer is checked,
    # as before. Its own wait: it holds the reply's start, not only its final card.
    physics_cross_check_enabled: bool = True
    cross_check_wait_seconds: float = 2.0
    # A chart of numbers the user wrote (bar, pie, line, histogram) is drawn by the server
    # from those numbers (``modules/charts``), only when every label and value is the user's,
    # in place of the model's own chart, which no check read. Beside the reply, which waits at
    # most ``chart_wait_seconds`` for it. Off: the model's chart stands, as before.
    data_charts_enabled: bool = True
    chart_read_timeout_seconds: float = 4.0
    chart_wait_seconds: float = 2.0
    # The word-problem translation and the extraction above run side by side;
    # this bounds them together. It sits a little above the longer of the two
    # (two 3 s translation attempts), so it only stops a call that outlives its
    # own timeout; a finished extraction is used when the translation runs long.
    math_model_intent_budget_seconds: float = 7.0
    # Dedicated math OCR (Mathpix). Empty keys keep the Gemini vision path.
    # Images always send metadata.improve_mathpix=false — student homework is
    # not opted into Mathpix QA storage.
    mathpix_app_id: str = ""
    mathpix_app_key: str = ""
    mathpix_enabled: bool = True
    mathpix_timeout_seconds: float = 8.0
    # Below this 0..1 confidence, a Mathpix transcription still needs Gemini.
    mathpix_confidence_min: float = 0.72
