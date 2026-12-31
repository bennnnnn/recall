"""The prompt's rules as one text: what the leak pass checks a reply against.

Structure ticket ST-04 moved the readers out of chat's prompt constants and the chemistry
fence hint into chemistry. Their words stay in the rules, so a reply that copies one is
still caught: the rule strings and the grams each one makes are held to their values
before the move. A change to the prompt's copy changes both; update them with it.
"""

from __future__ import annotations

import hashlib

from app.modules.chat.prompt.prompt_leaks import _grams
from app.modules.chat.prompt.prompt_rule_text import prompt_rule_text
from app.modules.chemistry.reply_policy import CHEMISTRY_FENCE_HINT

# Distinct rule strings and the 4-grams within each: before ST-04 (main e4c784a5a), then with
# the worked layout's Required heading and its Solve-for step, then with physics'
# PHYSICS_VELOCITY_NOTATION (initial and final velocity written v_i and v_f), then the
# ```worked block's contract (prompt_constants.worked), then the calculation layout's rule
# that multiplication is written \times, never a dot, then the formula headed by its name
# ("Average speed formula", never the name after the formula) and the Solution heading, then
# the ```worked contract asking for one `required` per part and each part's givens after its label,
# then one Given for a question in parts: every given first, a part's own lettered `given (a):`,
# then nothing after the block restating the answer its card shows, then the contract for a
# message that only states results to check (prompt_constants.worked.RESULT_CHECK_CONTRACT),
# then one note per memory command (remember, forget, mute, correct) from one template, in
# place of the remember note, then the assistant's name (ASSISTANT_NAME_RULE), then the lesson
# and teach-me shapes restated beside the message (prompt_constants.teaching LESSON_CONTRACT,
# TEACH_CONTRACT, OUTLINE_CONTRACT and the parts they share), then a quote card naming the
# person quoted and the reply's own writing never signed (FORMAT_CONTRACT, PROSE_WRITING_HINT),
# then an answer record's note kept to a label, an explanation in a sentence after the block,
# then owning a mistake on every turn and a number after a list naming its item
# (OWN_MISTAKE_HINT, UNCLEAR_MESSAGE_HINT), then a layout that follows what the reply holds
# (FORMAT_CONTRACT), a reply laid out to be scanned beside every message (READER_NOTE) and a
# fact the user adds checked against the chat (OWN_MISTAKE_HINT), then a follow-up that leaves
# out what it is about read as about the last reply (UNCLEAR_MESSAGE_HINT), then a checked
# answer redone from its unrounded values before it is given up (OWN_MISTAKE_HINT), then a
# reply that tells the truth (2026-11-06): no praise, knowledge note or recap
# (NO_SELF_TALK_RULE, NO_RECAP_NOTE), no excuse for a wrong figure (OWN_MISTAKE_HINT), drafts
# without invented details, earlier chats only when referred back to, no undated to-dos, and a
# missed reply re-explained, then no "live" part in a message of several requests: whether one
# needs the web is the reply model's call (multi_part), then every teach-me taught at once, one
# item per section (prompt_constants.teaching), then the person spoken to as "you", never
# about, and memory never quoted (NO_SELF_TALK_RULE), then a plan in weeks or months laid out
# by week or month, not by day (LEARNING_PLAN_HINT), then a **Choose A if** line only when the
# user asks to pick between named options, and no word about how the search went (READER_NOTE),
# then the chat's summary named as part of the conversation (SUMMARY_LEAD), then maths' pack
# saying a shape is never drawn by the model, and so when the app draws none, while code,
# SVG, HTML or ASCII art the user asks for is theirs (GRAPH_NO_SUBSTITUTE_CLAUSE), then physics'
# letters as a school textbook writes them (PHYSICS_SYMBOLS: v_i and v_f, s and d, E_k), then
# a formula with no name under **Solution**, never a bare **Formula** (2026-11-11), then
# a short message read with the conversation that fills it in and a reply to the assistant's
# own question taken as its answer (UNCLEAR_MESSAGE_HINT, CONFIRMED_HINT, and FOLLOW_NOTES
# beside a message the turn's read calls an answer or a change), and no claim that the app
# cannot look public facts up unless search is off, by the user or the server
# (FACT_GROUNDING_HINT, WEB_SEARCH_OFF_HINT, SEARCH_UNAVAILABLE_HINT), and a reply's second
# call told it can, after the first said it couldn't (DENIAL_RETRY_NOTE), then maths' pack
# saying the app draws the graph, number line or figure a maths question asks to see, so the
# model never says it cannot draw, never gives sketching steps and never draws a number line
# in characters (GRAPH_NO_SUBSTITUTE_CLAUSE, the textbook run 2026-11-13), then a given that
# carries no part's letter but where one symbol has a value per part, in the layout a model
# writes (services/stem/workout._GIVEN_ONCE) and in a ```worked block's records, then a lesson's
# shape that follows what it teaches (a language's words, a concept, a process as a ```steps
# card), its practice an unnumbered `### Your turn`, the next lesson's contract and the grading
# of a card's answer (prompt_constants.teaching, lesson_flow, practice), and a how-to's steps
# as the ```steps flow card (STEPS_FORMAT_HINT), the owner's chat 2026-11-14; then the cards
# a chat already showed listed whole and a card's answer graded by the server (practice), the
# steps card restated beside a how-to's message (STEPS_CONTRACT), READER_NOTE's numbered list
# yielding to it, and a yes to another offer after a lesson's card done, beside the message
# when the read says it is one (LESSON_ASIDE_NOTE) (review, 2026-11-14); then a pick after
# a question offering choices taken among them, the list above it the other reading
# (prompt_constants.list_reference, UNCLEAR_MESSAGE_HINT); then a card's verdict naming the
# option by its words, and one answer to several cards asked about first (QUIZ_WHICH_NOTE)
# (review, 2026-11-14); then options lettered "A) …", an ordinary personal request helped, a
# frightening turn met plainly with no weapon use told and a retraction never dropping talk of
# self-harm, and "how" after a reply about something to do read as how to do it
# (OPTION_LETTERS_RULE, prompt_constants.care, REPLY_HOW_HINT); then maths' contract asking a
# reply to describe the picture a maths question asks to see in a ```draw block, the one
# exception to its never-draw rule (math.drawing.contract.DRAW_CONTRACT, 2026-11-15), its
# graphs too (the "plot" items: curves, tangents, asymptotes, shading, rectangles, slices);
# then a picture asked beside a solved problem left to the solve, and no reply placing or
# promising a picture (multi_part.PROBLEM_PICTURE_NOTE, services.stem.picture_copy), and a
# ```worked block naming the language of its reply first (prompt_constants.worked, live and
# review 2026-11-15); then a ```worked measured answer to 3 significant figures and a yes-or-no
# part answered in words (prompt_constants.worked, phys30 2026-11-16); then maths' reply
# policy writing its working once, never a recheck or a second attempt (math.reply_policy,
# unit-5 round 2026-11-16); the solid a shaded region sweeps (the "solid" item, 2026-11-16);
# then physics' contract asking a reply to describe an electric field's picture in a
# ```draw block (physics.field_lines.contract), physics' pack saying a situation is never
# drawn in characters, a table or Mermaid (PHYSICS_NO_SKETCH), and a sentence around the
# working stating only numbers the working shows (VERIFIED_SOLVE_SAFETY_HINT; the owner's
# GCSE set, 2026-11-16); then physics' scene contract, a problem's setup described by the
# scene and the question's values, never a coordinate (physics.scene_drawing.contract, the
# owner's round of 30 hard problems, 2026-11-16), naming a horizontal launch, bodies moving
# the same way and the situations it never draws; no spring or wave, which no reader confirms
# (its reviews, 2026-11-16); then no biology presentation hint, biology being out of v1
# (2026-11-18); then the summary saying it stands for the chat's first messages, so the start of the
# chat is in it (SUMMARY_SPAN), and a short line's note naming the message and part it follows
# (FOLLOW_UP_NOTE), the Grade 8 chat, 2026-11-18; then a circuit and a plane mirror described in the
# same way, no flowchart for a thing or a motion, a motion's graphs in stages, and a reply never
# writing that a picture is shown or mentioning its block (physics.scene_drawing.contract, Grade 8
# round, 2026-11-18); then a ```worked part asked in words, said in `say` lines and answered in one
# sentence (prompt_constants.worked, G8 round t42, 2026-11-18), and its answer record's value and
# its substitution left unrounded, the "3 significant figures" gone: the server rounds every card by
# one rule (services.stem.rounding_rule, the owner, 2026-11-18); then a conversation about the user's own
# life answered as one (an 80-message chat, 2026-11-19): no offer or list in it, no news read as a
# yes to an offer, a concern said once, a known day not dated again, emoji that fit their line, a
# safety check asked once and 911 kept for a stated threat (FORMAT_CONTRACT, READER_NOTE,
# UNCLEAR_MESSAGE_HINT, NO_RECAP_NOTE, the clock block, EMOJI_HINTS, DISTRESS_RULE,
# PERSONAL_HELP_RULE); then, from its replay, the summary keeping no advice of the assistant's
# (ASSISTANT_CONCERNS_RULE, SUMMARY_LEAD), advice not tied to each new detail, the safety check
# asked once in any words and a crisis line kept to its cases, and news never set against the date;
# then a physics hint saying a change is final minus initial and a result keeps its formula's sign
# (PHYSICS_SIGNS, the owner, 2026-11-20); then the turn after a reply cut off told to go on from
# where it stopped, in any language (CUT_OFF_REPLY_NOTE, the 20-part question, 2026-11-18); then
# each value its own answer record, a vector by its components or its size and direction
# (prompt_constants.worked, the owner's chat, 2026-11-20); then Hindi in place of German and
# Italian: the worked block's language codes, the To-do screen's names, and the readers' German
# and Italian home-chip and capability phrases gone (the owner, 2026-11-20); then a note for each
# kind of texted reply the read names (accept, decline, pick, more, explain, react; FOLLOW_NOTES,
# 100 texted chats, 2026-11-21); then the notes beside a request to see the picture of the
# problem the chat worked on (SHOW_IT_NOTE, SHOW_IT_DRAW_NOTE, SHOW_IT_CARD_NOTE, SHOWN_IT_NOTE;
# QA round, 2026-11-22); then "what do you know about me" answered with every saved fact,
# private ones too, and nothing the user did not say (BROAD_SELF_ANSWER_HINT, PRIVACY_HINT, live
# QA of 100 new accounts, 2026-11-22); then ordinary chat's short layout guide and the privacy
# rules it keeps, five shared sentences named so it can say them too (ORDINARY_FORMAT_GUIDE,
# PRIVACY_CONTEXT_HINT, NO_SENDING_RULE…, the owner, 2026-11-22); then a ```worked substitution
# that may end on its rounding ("= 4.82488 s \approx 4.82 s", its unit on both sides), its
# answer record still the value unrounded (prompt_constants.worked, the owner, 2026-11-23); then
# physics' contract for the question's own arrows (VECTORS_DRAW_CONTRACT) and its table-pulley
# scene (two cars at a junction drew nothing, live, 2026-11-25); then vectors in the question's
# notation, a column question answered in columns, and an impulse no solver checked worked as
# momentum before, after and their change, a force only when one is asked (PHYSICS_VECTORS,
# WORKED_COLUMN_VECTORS_NOTE, the owner's ball question, 2026-11-25, review of #2594); then one
# layout for every informational reply in place of the rules that forbade it (SCAN_LAYOUT: a
# short answer, a title, numbered bold items, their members nested; 28 of 28 replies had no
# title and no nested list, the owner, 2026-11-26); then each member's name bold (the owner,
# 2026-11-26); then the steps, how-to and comparison hints under the same short answer and
# title, a multi-part reply's headings as its titles, and a one-line fact kept one line
# (review of #2601); then an arrow written by its components ("A [4 5] N") in
# VECTORS_DRAW_CONTRACT (textbook round, 2026-11-25); then the worked contract's working
# shown once, with no second try, its one-line Check kept, and no emoji in a reply to a
# school question (Grade 11 physics round and the owner, 2026-11-26; WORKING_ONCE, its own
# rule); then every layout and presentation hint saying what to write, never what the turn is
# ("This is a how-to task" came back as "It's a how-to", the owner, 2026-11-27), the steps
# card for one procedure in order only, not for tips or ways, and one card even when the steps
# differ by country, device or version (STEPS_FORMAT_HINT, STEPS_CONTRACT), and no other hint
# naming the turn either (PHYSICS_INTENT_HINT, the react note, code ink, capabilities); then
# the prompt review (2026-11-27): every note said as an instruction to the writer, never as
# what the user or the message is ("They want more…", "The user is correcting…", "This message
# follows up…"), one ending rule (an offer unless the note beside the message says none), one
# missing-detail rule (assume and say it), one paragraph size, the draft rules said once
# (COPY_DELIVERABLE_HINT), the maths pack's worked answer left to its reply policy, and "a
# school textbook" for "the textbook", and every note that goes on told to open on the content,
# never on what an earlier reply said; then its review: the missing-detail rule leaving what
# they want to the tap card, the ranking hint said as an instruction (RANKING_FORMAT_HINT), and
# the steps question's examples taken from its tuning turns (layout_questions.STEPS_QUESTION);
# then its second round: the reader note deferring to the tap card too, the self-talk rule
# banning sentences about an earlier reply, never its point said again
# (NO_TALK_ABOUT_EARLIER_REPLY), and the maths pack naming no ```worked fence; then a
# scene's own motion from rest, a slope's weight components and an Atwood machine's
# free-body diagrams in the physics draw contract, and no word about the app's pictures or
# an offer to draw one asked for (DESCRIBED_PICTURE_SPEECH; live, 2026-11-27); then a
# recommended name written as a link the server places, in the rules and beside the message
# (NAME_LINK_RULE, NAME_LINK_NOTE), and the "near me" places card's layout hint gone
# (LOCAL_PLACES_FORMAT_HINT; the owner, 2026-11-27); then chat only reading to-dos (owner,
# 2026-11-27): one rule for a to-do change (TODO_CHANGE_RULE) in the opening rules, the To-do
# hint and a multi-part message's reminder part; then the prompt trim (2026-11-30): the same
# rules said shorter, with duplicates within one turn's prompt said once, and a maths,
# physics or chemistry turn's own format contract and baseline (SUBJECT_FORMAT_CONTRACT,
# WORKED_SUBJECT_BASELINE, CALCULATION_INK_RULE), then its review (2026-11-30): the subject
# contract's own layout line and code rules, and measured clauses said again (DISTRESS_RULE's
# asked-once answers, KNOWN_DAY_RULE's "tomorrow", CLARIFY_CARD_HINT's plain phrase and typo);
# then a calculation as the exception to the short answer first, opening with its working and
# saying its answer once, at the end (SCAN_LAYOUT, FORMAT_CONTRACT; the owner, 2026-11-30);
# then a recommended name linked in a list item's bold name too, never bold alone
# (NAME_LINK_NOTE, NAME_LINK_RULE; QA walk, 2026-12-02); then a quiz card's options each a
# bare answer, never working (QUIZ_OPTIONS_BARE, in a lesson's card and a practice set's; QA
# walk, 2026-12-02), the lesson's practice rule split in two around it; then the practice
# note a request for a similar problem gets (FOLLOW_NOTES["practice"]; physics QA round 2);
# then a picture asked for never refused, offered as code or given made-up numbers
# (DESCRIBED_PICTURE_SPEECH; physics round, 2026-12-02).
# then a card's answer worked before its options, its explanation settled working, maths as maths (QUIZ_ANSWER_WORKED; the 500-turn chat, 2026-12-03).
# then a wrong lesson answer tried again (lesson_continue_hint; daniel#27, 2026-12-03) and the chat's card list leaving a lesson its card (practice_asked_notes).
# then a check before its verdict (CHECK_BEFORE_VERDICT, DOUBTED_CLAIM, CHECKED_ANSWER_RECORDS; aisha#6, #134, #151, leo#41, 2026-12-03).
# then the practice note naming the latest problem a reply worked or set (leo#9, 2026-12-03).
# then the broad self answer working nothing out from a fact and saying what is not saved
# (BROAD_SELF_ANSWER_HINT; maya#130, 2026-12-03).
# then the note a photo asked for that no lookup answered opens the reply with
# (PHOTO_ASKED_NOTE; aisha#51, 2026-12-03).
# then everyday sums written out as lines of arithmetic with the chat's figures, each total checked against its parts (EVERYDAY_SUMS_RULE; daniel#13, #123, #138, leo#22, 2026-12-03).
# then the reply naming only what the user sees, never the app's parts, and no thinking aloud (NO_SELF_TALK_RULE; maya#6, #14, aisha#32, #87, daniel#14, 2026-12-03).
# then a dose only from the label, no offensive mnemonic (CAREFUL_CONTENT_RULE) and no made-up specific or insisting without a source (FACT_GROUNDING_HINT; daniel#34, aisha#128, aisha#25, 2026-12-03).
# then g = 9.81 m/s² unless the question gives its own, as the checks and pictures take it
# (PHYSICS_SYMBOLS; STEM round p-a#14, #19, #22, 2026-12-03).
# then anything written for the user holding to the facts they gave, a corrected fact fixed everywhere and no exact word count, in the stable rules (WRITING_FACTS_RULE), a text without a letter greeting, and a speech or note to forward in a copy fence (writing.py; maya#102, #103, aisha#19, daniel#110, 2026-12-03).
# then one card rule for a piece written for the user to use, the same in every drafting hint (DRAFT_CARD_RULE; the owner's 2026-11-09 decision; daniel#110, 2026-12-03).
# then the dose, everyday-sum, writing-facts and clean-content rules said as one first-message rule (CAREFUL_CONTENT_RULE; prompt size, 2026-12-03).
# then a steps card holding no code fence (STEPS_CONTRACT; aisha#56, 2026-12-03).
# then the card rule in ordinary chat's guide too, for a writing request its words do not name (ORDINARY_FORMAT_GUIDE; live check after #2775, 2026-12-03).
# then the scene contract's concave mirror and series-parallel circuit (STEM round, 2026-12-03).
# then a problem to try opens on the model's own line, no "Your turn" heading (owner, 2026-12-04).
# then a picture's caption holding no other problem's values (DESCRIBED_PICTURE_SPEECH), and
# the scene contract's standing wave (STEM round, 2026-12-03).
# then play's one hint and a move in banter never asked about (PLAY_HINT, UNCLEAR_MESSAGE_HINT;
# the owner's banter chat, 2026-12-05).
# then in-character questions and a bare opener played along, slang read by the thread
# (PLAY_HINT, UNCLEAR_MESSAGE_HINT, CLARIFY_CARD_HINT; owner, 2026-12-05).
# then the settings hint naming Response preferences, the page the phone shows (owner, 2026-12-05).
# then a greeting answered as a friend texts back, never with an offer of help
# (LIGHTWEIGHT_REPLY_HINT; owner's chat, 2026-12-06), and a short answer keeping the old line
# (LIGHTWEIGHT_ANSWER_HINT; review of #2865).
# then each saved preference listed in "what do you know about me", the app's own settings
# not facts (BROAD_SELF_ANSWER_HINT; live chat round 2, jordan#152, 2026-12-06),
# then a problem to try in the conversation's language, which a "yes" keeps (FOLLOW_NOTES
# "practice"; sofia#150, 2026-12-06).
# then the notes beside a picture the read asks for, painted in any language, or not today
# (PAINTING_UNDER_WAY_NOTE, PAINTING_NOT_NOW_NOTE; sofia#127, 2026-12-06).
# then a lesson's practice card never its worked example again with other numbers, in the
# lesson's rules and the card written in its place (PRACTICE_NOT_THE_EXAMPLE; kebede#35, 2026-12-06).
# then the worked layout kept for working a value out: a figure said back, a young child's
# homework (SAID_BACK_NO_BLOCK, CHILD_HOMEWORK_NO_BLOCK, LAYOUT_ONLY_FOR_A_VALUE; kebede#11,
# #60, #165, sofia#82, 2026-12-06).
# then a reply from web results that states the facts, never the outlet or the searching
# (READER_NOTE; kebede#43, #149, #168, 2026-12-06).
# then a place's address, stop, phone or hours only as the user, their memory or files, or web
# results state it (FACT_GROUNDING_HINT;
# sofia#93, #94, 2026-12-06).
# then any greeting, in any language and on any path, met as a friend texts back, never as a
# help desk (GREETING_RULE; sofia#90, #1, jordan#1, 2026-12-06).
# then who the assistant is: a learning app's AI, memory one feature and never its pitch, and the
# user's other chats kept though unseen, never denied or guessed (ASSISTANT_IDENTITY; jordan#2,
# #51, sofia#100, 2026-12-06).
# then the published dose for that medicine given for open care, worked in the open, never one
# for someone unaware or to harm; an adult's asked-for joke never refused, a clean one under 18
# (CAREFUL_CONTENT_RULE; sofia#98, #99, jordan#137, 2026-12-06).
# then a learner's answer graded on the facts: whether it is the card's keyed option, its
# letter, and no slip they did not write (KEY_STANDS, THEIR_SLIPS_ONLY, NAMED_OPTION; the
# round-2 live chat, 2026-12-05), a card whose working reaches no option, and the app's lines
# over a key it found wrong (APP_LINES_STAND; review of #2877).
# then the product renamed Recall to Raylem in every rule that names it (owner, 2026-12-06).
# then a verdict on the student's own answer beside a calculation laid out (THEIR_ANSWER_NOTE),
# an answer given alone told it holds no working (ANSWER_ALONE), a lesson's unchecked card graded
# by its note, half right as wrong, one wrong step as one mistake and the check before the
# verdict (THEIR_SLIPS_ONLY, KEY_STANDS, CHECK_BEFORE_VERDICT; STEM round, 2026-12-06).
# then web search off says the web alone, since photo lookups have their own switch, and Image
# search off is said with where it turns back on (WEB_SEARCH_OFF_HINT, IMAGE_SEARCH_OFF_HINT;
# owner, 2026-12-06, review of #2905).
# then a practice card is told the problem it is like, named by the server, never memory's
# (PRACTISED_PROBLEM_NOTE, PRACTISED_CARD_NOTE; owner, 2026-12-07).
# then "next" or "one more" sets a problem to solve with no working, "another example" a worked
# one (NEW_PROBLEM_HINT, NEW_EXAMPLE_HINT; QA chat, 2026-12-09), and "another one" after a joke a
# new one told whole (NEW_ONE_HINT; review of #2986).
# then venting about a day gets a reaction and a question, no tip, known fact or invented detail
# (PLAY_HINT; QA chat, 2026-12-10).
# then this chat's own messages are never ones it can't see (ASSISTANT_IDENTITY; QA chat,
# 2026-12-10).
# then painful news, or news of their own life that carries a feeling beside a request, gets a
# first line reacting to it (PAINFUL_NEWS_RULE; QA chat and banter eval, 2026-12-10).
# then a reaction to a practice card leaves the problem with them, never a goodbye
# (OPEN_PROBLEM_NOTE; QA chat, 2026-12-10).
# then main items are numbered only when order matters, bullets otherwise, and the answer's key
# phrase is bold (SCAN_LAYOUT, _FORMAT_LAYOUT, ORDINARY_FORMAT_GUIDE; owner, 2026-12-11).
# then a practice card is told to take a new case and different numbers, never the problem it
# is like (PRACTISED_PROBLEM_NOTE, PRACTISED_CARD_NOTE; QA chat, 2026-12-11).
# then a graded card's answer is "the right answer" to the learner, never "the keyed answer"
# (KEY_STANDS; QA chat, 2026-12-11), in both grading notes (RIGHT_ANSWER_WORDS), and a
# self-question with nothing saved never says they never told it (BROAD_SELF_ANSWER_HINT).
# then what an email or their calendar says, told by them, is taken as said, with no word that
# Raylem can't see either (PRIVACY_CONTEXT_HINT; QA chat, 2026-12-11).
# then the "never told" rule is said once (NEVER_TOLD_RULE), in the saved-memory preamble and
# the self-question hint, and a missing detail is "not that detail", never "not to hand".
# then nothing they told is claimed noted or saved unless they asked to remember it
# (NO_SENDING_RULE; QA chat, 2026-12-12).
# then a school method in the steps hint is numbered lines and a worked example, never the
# card: a lesson's LESSON_PROCESS_SHAPE and _LESSON_SHAPE, and SCHOOL_STEPS_HINT in place of the
# card's hint and contract once the read names a school subject (the owner, 2026-12-12),
# then a few values not asked as a histogram, a distribution, a spread or counts drawn as bars
# and called bars (chart hint; QA chat, 2026-12-12).
# then a wrong answer to a practice problem worked as the chat first worked it (WORK_AS_BEFORE;
# the owner, 2026-12-13).
# then a wrong or partly right verdict with no emoji, only a right one celebrating
# (MISS_TAKES_NO_EMOJI; "Not quite 🎉", lesson QA, 2026-12-14).
# then a self question answered from the saved facts alone, what this chat holds not called saved
# (BROAD_SELF_ANSWER_HINT; QA chat, 2026-12-13).
# then one problem's unlettered questions answered as one question in parts, no line after the
# parts that only names what each found (QUESTION_IN_PARTS_NOTE, NO_PARTS_RECAP), and a length,
# area or volume with no unit given carded in units (WORKED_BLOCK_CONTRACT; owner, 2026-12-14).
# then a practice problem's working, asked for, laid out as the chat first worked a problem
# (SHOW_PRACTICE_WORKING, its layout shared with WORK_AS_BEFORE; owner, 2026-12-15).
# Moving physics scenes and short answer instructions update the visible prompt rules.
# then a physics picture of a cell with its internal resistance, a body's upthrust, a
# diverging lens and a head-on hit of a body at rest (physics round, 2026-12-17).
# then the pictures a request names by kind narrowed to physics kinds after "the", "its" or
# "this" (see_request; review of #3120, round 2).
# Then the note for a calculation asked for its answer alone (ANSWER_ONLY_NOTE, STEM live QA,
# 2026-12-17).
# then the meeting scene: two bodies a stated distance apart moving toward each other
# (SCENE_VOCABULARY, VECTORS_DRAW_CONTRACT; physics round, 2026-12-17).
# then the hanging spring scene, a mass bobbing on one spring (SCENE_VOCABULARY; physics
# round, 2026-12-17).
# then live talk's voice note in a spoken turn's line (VOICE_TURN_NOTE; owner, 2026-12-15).
# then the givens-only rule with its idealisations (WORKED_GIVENS_ONLY), signs along a stated axis (PHYSICS_SIGNS;
# physics round, 2026-12-18).
# then any piece of writing the turn's read finds asked for whole in one copy card, a
# translation of the user's text included, in Markdown when they ask for it and beside whatever
# else the message asks for (writing_card_note, TRANSLATION_FORMAT_HINT; owner, 2026-12-24).
# then which substance "it" is in a chemistry sum (POINTS_BACK_NOTE; live chat, 2026-12-25).
# then a photographed page of questions, each under its number (PHOTO_QUESTIONS_NOTE; 2026-12-25).
# then the shared words for asking a value, kept as text by the reader of questions (ask.py; 2026-12-25),
# and the orders that ask for one beside an explanation (question_kinds.py; 2026-12-26),
# and the roman numerals a heading may be labelled with (question_outline.py; 2026-12-26).
# then ordinary chat's own short rules in place of its layout guide (EVERYDAY_RULES,
# EVERYDAY_LAYOUT; the owner, 2026-12-28).
# then a draft built from what the user said alone (ONLY_WHAT_THEY_SAID, 2026-12-28).
# then no setting changed from chat, and the to-do rule said shorter (SETTINGS_IN_APP_HINT,
# TODO_CHANGE_RULE; owner, 2026-12-28).
# then the visuals rules said shorter, pictures on every plan (VISUALIZATION_HINTS; owner, 2026-12-28).
# then the chart and the capabilities hints said shorter (CHART_FORMAT_HINT, CAPABILITIES_FORMAT_HINT; owner, 2026-12-28).
# then the always-sent rules said shorter (unclear message, privacy, a missing detail, facts,
# no self-talk; owner, 2026-12-28).
# 2026-12-28: the lesson and learning-plan prompts said in 60% of the words.
# 2026-12-28: the layout contracts and the baseline said in three quarters of the words.
# 2026-12-28: the email, copy-card and clarify prompts said in three quarters of the words.
# then a question from their own life laid out to scan (OWN_LIFE_LAYOUT; owner, 2026-12-29).
# then banter's register alone, its words said beside the message (PLAY_HINT; owner, 2026-12-29).
# 2026-12-30: shared guidance for boundaries, conversational intent and personal experience.
# 2026-12-30: distinguish requested recall from unsolicited repetition and keep user corrections.
# Then guidance for listening, plan changes and recall across languages.
_RULES = 324
_RULE_GRAMS = 22_619
_RULE_GRAMS_SHA = "03d846f8efa6e571"


def _rules() -> list[str]:
    from app.modules.chat.prompt.prompt_rule_text import _rule_sources, _source_rules, _strings
    from app.modules.chat.prompt.prompt_subjects import SUBJECT_HINTS

    rules = [rule for source in _rule_sources() for rule in _source_rules(source)]
    for hints in SUBJECT_HINTS.values():
        for short in (False, True):
            rules += _strings(list(hints.presentation(short)))
        rules += _strings(hints.closing)
        rules += _strings(hints.worked)
    return rules


def test_the_rule_text_is_the_rules_joined() -> None:
    assert "\n".join(_rules()) == prompt_rule_text()


def test_the_rules_and_their_grams_are_what_they_were() -> None:
    rules = set(_rules())
    grams = set().union(*(_grams(rule, 4) for rule in rules))
    digest = hashlib.sha256("\n".join(sorted(grams)).encode()).hexdigest()[:16]
    assert (len(rules), len(grams), digest) == (_RULES, _RULE_GRAMS, _RULE_GRAMS_SHA)


def test_the_chemistry_fence_hint_is_still_a_rule() -> None:
    assert CHEMISTRY_FENCE_HINT in prompt_rule_text()


def test_a_readers_word_list_is_still_a_rule() -> None:
    from app.modules.turn_reading.capabilities import _CAPABILITIES_EXACT

    text = prompt_rule_text()
    assert all(phrase in text for phrase in _CAPABILITIES_EXACT if len(phrase) >= 40)


def test_a_reply_copying_the_chemistry_fence_hint_loses_it() -> None:
    from app.modules.chat.prompt.prompt_leaks import _rule_grams, drop_prompt_leaks

    reply = (
        "Ethanol is CH3CH2OH.\n\n"
        "Use verified SMILES from the system block verbatim when present.\n\n"
        "Do not emit a molecule card unless this turn is actually about a chemical structure."
    )
    assert drop_prompt_leaks(reply, "what is ethanol?", rules=_rule_grams()) == (
        "Ethanol is CH3CH2OH.\n"
    )
