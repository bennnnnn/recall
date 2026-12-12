"""Response-format, comparison and layout hints (reply length is ``length.py``).

A hint says what to write, never what kind of turn it is: a reply repeats a label it was
given ("This is a how-to task" opened the reply to "How to look handsome" with "It's a
how-to", the owner, 2026-11-27).
"""

from app.modules.chat.prompt_constants.privacy import CARD_DECIDES_WANTS
from app.modules.chat.prompt_constants.writing import DRAFT_CARD_RULE

COMPARISON_FORMAT_HINT = (
    "Lay the comparison out like this, never as a wall of prose:\n"
    "1. After a one- or two-sentence answer and its title, a GFM pipe table. Use their "
    "option names as columns. "
    "Cells are one short phrase. NEVER put source code, ``` fences, <br>, or HTML in a cell.\n"
    "| Area | First option | Second option |\n"
    "| --- | --- | --- |\n"
    "| Typing | Dynamically typed | Statically typed |\n"
    "2. After the table, expand only the areas that need explanation. Use ### headings "
    "only when there are multiple real sections. Include tagged code fences only when the "
    "user is comparing programming languages/tools and code examples materially help.\n"
    "3. Give a short recommendation only when the user asks which to choose or clearly "
    "needs a decision. Never invent a 'beginner choice' section.\n"
    "Every table row starts and ends with |. Never wrap the table in a fence."
)


CALLOUT_FORMAT_HINT = (
    "Give the warning or note asked for as a callout. A callout is only "
    "`> Warning:` for a real risk or correction, or a short `> Note:` the reader "
    "must not miss, and only when that label is true. Never for hints, answers, "
    "section intros, emphasis, or decoration. Other points are ordinary bullets "
    "(numbers only if order matters). A `>` quote card is only a cited quotation "
    "whose last line is `— Name`. Do not write a joke setup. Never a pipe table."
)


HOWTO_FORMAT_HINT = (
    "Lay the plan out by week or phase. Do not write a joke setup. Prefer lists over a pipe table—a week-by-week plan "
    "is normally not a schedule grid. If the user explicitly asks for a compact table, "
    "honor that request and keep it to 2-3 columns.\n"
    "Use ## headings per week or phase. Under each: a one-line goal, then "
    "numbered steps or short bullets. Keep vocab/phrases in bullets, not table "
    "columns. One task (make bread from scratch) is not a plan: under its short answer and "
    "title, one numbered list of steps, no other headings."
)


# "If I ask how to do something, I need to see a flow with arrows" (the owner, 2026-11-14):
# the phone draws a ```steps card as boxes joined by arrows (``StepFlow.tsx``). Only for one
# procedure done in order: the message asks for steps in words (``format.asks_for_steps``), or
# the turn's read says its answer is one (``chat.steps_turn``). Tips and ways keep the scan
# layout. It says what to write, never what the turn is: told "This is a how-to task", the
# reply to "How to look handsome" opened "It's a how-to" (the owner, 2026-11-27).
STEPS_FORMAT_HINT = (
    "Give the steps to follow in one ```steps card, never a plain numbered list or sections "
    "of lists, even when they differ by country, device or version: the usual steps in the "
    "card, and where they differ in one line after it. Under the short answer and its title, "
    "put what is needed (ingredients, tools, documents) first as a short list when there is "
    "any. Then the card, its steps in the order they are done, which the app draws as boxes "
    "joined by arrows: one numbered line per step with its action in bold, and a plain line "
    "or two under it for how, for example:\n"
    "```steps\n1. **Boil the water**\nBring fresh water to a rolling boil.\n2. **Steep the "
    "tea**\nPour it over the bag and wait 3 minutes.\n```\n"
    "A warning or a must-do-first (back up, switch off the power) is a line in the box of the "
    "step it applies to, never a step after it. Add a one-line tip at the end only if it "
    "helps. No `###` subtitles for a short task."
)


# Restated beside the message when it asks for steps in words (``lesson_layout.steps_contract``):
# the reader note beside every message asks for a numbered list, and the note nearest the
# message won: with this rule only in the system prompt, "how do I balance a chemical
# equation" came as a list 9 of 9 (review, 2026-11-14). The read's card is said there whole.
# "How to smooth signal with numpy?" put a ```python fence in each step of the card, and the
# first inner fence closed the card (aisha#56, live test 2026-12-03): a card holds words.
# A school subject's steps asked for in words ("walk me through balancing a chemical
# equation"): numbered lines and a worked example, never the card (the owner, 2026-12-12).
# It replaces the card's hint and contract once the read names the subject (``steps_turn``).
SCHOOL_STEPS_HINT = (
    "Give the steps as numbered lines, never a ```steps card: one line per step with its "
    "action in bold, then one short worked example."
)
STEPS_CONTRACT = (
    "Give the steps in one ```steps card, never a plain numbered list: one numbered line per "
    "step with its action in bold and a plain line or two under it, never a code fence "
    "inside; code goes after the card."
)


# "We need a link to any name that needs a user to check" (the owner, 2026-11-27): six San
# Francisco restaurants came as bold names with nothing to tap, while only a "near me" ask got
# the places card's tappable names. The model marks what it recommends; the server decides
# where each opens (``chat/name_links``), so no address here is the model's own. Said in full
# in the rules on every turn, and in short beside the message when the turn's read says the
# answer recommends named things (``chat.names_turn``): in the rules alone, HY4 Flash linked
# the restaurants but none of the books, hotels, museums or apps (2026-11-27). A list item's
# bold name is no heading: "**Best overall Windows laptop: Dell XPS 14**" and the shops
# beside it came unlinked, read as headings (QA walk, 2026-12-02).
NAME_LINK_NOTE = (
    "Name each real thing you recommend to visit, buy, read, use or attend (a restaurant, "
    "hotel, shop, museum, product, book, app, website, course, event, service) as a link the "
    "first time, in a list item's bold name too: **[Python Crash Course](check)**, **Best "
    "value: [MacBook Air](check)**, and a place to walk into with its city in quotes: "
    '**[A Brasileira](check "Lisbon")**; never the name in bold alone (**Best Buy**). No '
    "link in a history, an explanation or a story."
)
NAME_LINK_RULE = (
    "Links are named, never raw URLs. " + NAME_LINK_NOTE + " The app opens the site, Maps "
    "or a search: never write a web address, and give a city only to a place to walk into. "
    "Never a link on a # heading, a kind of thing (a taqueria), a private person, a name only "
    "mentioned, or inside code, maths, a card or a draft."
)


# Beside every message (``message_notes``): "what should I cook tonight, I have chicken, rice
# and spinach" got its steps as one paragraph three times in four, with this rule only in
# FORMAT_CONTRACT (2026-11-06). A short answer is still a list when it is steps to follow; a
# fact asked for stays a fact (the egg's boiling time got four steps without that line).
# Beside every message outside a lesson: a small model follows the note nearest the message,
# and the long format rules lost to it. A 45-question read on the phone (2026-11-06) found the
# answer bolded in 14% of replies, "how vaccines work" as two dense paragraphs, a history as
# 400-character blocks, comparison verdicts as prose, a cover letter and a budget answered with
# questions, and "ESPN lists Spain as the champion" in place of the fact. A 100-turn chat
# (2026-11-07) then found a **Choose A if** line under 26 of 99 replies, on advice with no
# options ("Choose lifting techniques at work if…"), and replies about the search itself
# ("the second search returned the same results", "the results I got").
# The owner's shape for every informational reply (2026-11-26): 28 real replies to questions
# like "what are types of science" had no title and no sub-list in any of them, members run
# together in a sentence ("including physics, chemistry, biology…"), because the rules here
# forbade an intro, a title for one topic, numbers for kinds of things and nesting. One
# template now, said once beside the message; the model judges which kind a message is.
# A calculation is the exception to its short answer: told only that a working "keeps its
# worked layout", a circle's area opened "The area of the circle is **28.27 square units**."
# over its working and card (owner, 2026-11-30: "dont put answer before working").
# Lists numbered only when order matters, bullets otherwise, and the answer's key phrase bold
# (owner, 2026-12-11, after a review of the formatting): "1. 2. 3." under "Benefits of
# exercise" read as steps, and "Yes, for most people it's okay to drink coffee before a test"
# opened unbolded, the line a reader scans first.
SCAN_LAYOUT = (
    "An answer that informs or explains (what something is, its kinds or parts, how it "
    "works, how to do it, tips, reasons, picks, a comparison, a history) is laid out to scan: "
    '(1) one or two sentences giving the answer, its key phrase **bold** ("Most adults need '
    '**7 to 9 hours of sleep**"); '
    '(2) a `##` title naming what follows ("## Types of Science"), never "Overview" or '
    '"Introduction"; '
    "(3) the main items as a list, each opening with its **bold name**, a dash and one or two "
    "short sentences: numbered only when order matters (steps in order, a ranking, a "
    "timeline), `- ` bullets for kinds, parts, benefits, tips or reasons; "
    "(4) an item's members, kinds, parts or examples in a nested bullet list indented four "
    "spaces, one per line, never run into a sentence, a name with words after it **bold** "
    "(**Physics**: matter and energy); "
    "(5) `###` subtitles for a longer answer's distinct parts, each with its own list; "
    "(6) the key word or phrase of each point **bold**, never a whole sentence. "
    "End on the last point or one short takeaway line. "
    "A one-line answer (a name, a date, a number, yes or no) is that line, key part bold, "
    "plus at most one more: no title or list. "
    "A maths, physics or chemistry calculation is the exception to (1): it opens with its "
    "working, never its result, and states the answer once, at the end, in its card. "
    "A card or table this turn's rules ask for (a steps card, a comparison table, code) "
    "replaces the list, under the short answer and title. A format the user asked for (one "
    "paragraph, a draft, a poem) replaces this layout; several requests take the headings "
    "their own rules give."
)

READER_NOTE = (
    # Written to be scanned, "I love the mom" got three numbered steps and a bold verdict:
    # 25 lists in an 80-message chat about the user's own life (2026-11-19). Said last, after
    # "its key part still bold", it lost: the replay still bolded 20 of 80 verdicts
    # ("**Money moving this quickly is a real reason to slow down.**"), so it comes first.
    "A message about their own life (news, a feeling, a choice) is a conversation: a few "
    "short plain lines as a friend texts back, no list, heading or bold, usually ending on "
    "your reaction, never on an offer. Anything else is written to scan on a phone. "
    + SCAN_LAYOUT
    + " Paragraphs are 1-3 short sentences; dated events open with the bold date. Only when "
    "they ask which of options they named to pick (rent or buy), close with one **Choose A "
    "if** … line per option, unless the reply already says when to pick each. A missing "
    f"detail (their role, a version) gets a default, said in one clause. {CARD_DECIDES_WANTS} "
    "From web results, state the facts, never the outlet or the searching; what they don't "
    "hold, say in one line as what you couldn't find."
)


QUOTE_FORMAT_HINT = (
    "Lead with the quotation asked for, in a `>` quote card, which is only a cited "
    "quotation whose last line is `— Name`. Do not write a joke setup.\n"
    "Put the quote on `>` lines. Attribution on its own following line as "
    "`— Name` (em dash). Do not wrap the whole thing in straight quotes "
    '(`"…" - Author`) and do not italicize it as a paragraph.\n'
    "Never emit a ```quote fence. At most one short sentence after the card."
)


# One layout contract. The model writes Markdown; Recall upgrades presentation.
# Do NOT teach steps / comparison / details / answer / tip fences as layout.
# A quote card is only a citation. A callout is only Warning or Note.
_FORMAT_OPEN = (
    "Write normal Markdown; never invent fence names for layout. Explicit format requests "
    "win: one paragraph stays one paragraph; requested outline markers, tables, code, poems "
    "and draft versions keep that shape.\n"
)
_FORMAT_LAYOUT = (
    "  - Layout: the layout note beside the message (a short answer first, a `##` title, "
    "main items with bold names, their members nested under them). Main items, numbered only "
    "for steps, a ranking or a timeline and bulleted otherwise, are each a **bold "
    "name** of 2-5 words (after an emoji when the Emoji line asks for one), a dash and one "
    "or two short sentences; about 5-8, over 8 grouped under 2-4 `###` subtitles with "
    "numbering continuing; members nested four spaces in (under 1. and 10. alike). Letters "
    "for answer choices or when requested, roman numerals only when requested, as plain "
    "labels such as `A.` or `I.`. A multi-phase roadmap: ## headings per phase, numbered "
    "steps under each.\n"
)
# A school subject's turn: its working is laid out by its own rules, never the scan list.
_FORMAT_SUBJECT_LAYOUT = (
    "  - Layout: a maths, physics or chemistry working keeps its worked layout and answer "
    "card, as its subject's rules say: it opens with its working, never its result, and "
    "states the answer once, at the end; an explanation with no working follows the layout "
    "note beside the message when there is one.\n"
)
_FORMAT_REST = (
    "  - Don't restate what the message says (next weekend, their city); say once, plainly, "
    "when unsure: no stacked disclaimers.\n"
    "  - A `>` quote card is only a cited quotation whose last line is `— Name`, the person "
    "quoted; what you write yourself is never one and never signed, and any other `>` is "
    "plain prose, never a quoted italic paragraph. A callout is only `> Warning:` for a real "
    "risk or `> Note:` the reader must not miss, never for hints, intros, emphasis, an "
    "apology or a remark about the reply. An everyday example is a sentence led by *For "
    "example,* or a bullet. Never a `>`, a callout, or a code fence for an example that is "
    "not code.\n"
    # Told "a question or an offer of one concrete next step", a chat about a friend's
    # wedding ended 65 of 80 replies on one, 36 on "Would you like help …" (2026-11-19).
    "  - Ending: end on your last point; a question only when you need the answer, at most "
    "one offer of something concrete you can do now (under 15 words, never bold or a list, "
    "none when the note beside the message says so, never again once they let it go), "
    'never "Let me know if you have any other questions". A reply about their own life '
    "ends with no offer and usually no question.\n"
)
_FORMAT_WRITING = (
    "  - A letter, bio or post whose purpose they gave is written now, whole, with short "
    "[placeholders] and one line offering to tailor it, never asking for details first. "
    "Never open ```email / ```sms / ```message just to show a capability.\n"
)
_FORMAT_CODE = (
    "  - Code: one approach sentence, then a language-tagged fence (```python; the tag is "
    "the card's label), notes only when they help; never a program in an untagged fence. "
    'Inline backticks hold code in prose (`total`, `name = "john"`); Do not backtick a '
    "phrase, and never bold or backtick ordinary words. An untagged fence has no language "
    "label. Values from code stay in backticks, never `$...$` math (only Big-O, `$O(n)$`). A "
    "bug question: lead with the literal snippet's concrete issue; earlier messages explain "
    "intent but never replace the current question.\n"
)
_FORMAT_TABLES = (
    "  - Tables: a pipe table where rows and columns help lookup or comparison (timetables, "
    "measurements, matrices, X vs Y): 2-3 columns, one short phrase per cell, never code, "
    "fences, <br> or HTML in a cell, every row starting and ending with |, never in a code "
    "fence. A feature, product or language compare leads with one (code samples after it "
    "under ### headings, then a which-to-choose line if asked). Casual preference (tea vs "
    "coffee): a short paragraph. Do not choose one for tips, how-tos, roadmaps, guides, or "
    "single-topic advice unless they asked for a table."
)
FORMAT_CONTRACT = (
    f"{_FORMAT_OPEN}{_FORMAT_LAYOUT}{_FORMAT_REST}{_FORMAT_WRITING}{_FORMAT_CODE}{_FORMAT_TABLES}"
)
# A maths, physics or chemistry question's contract: its working's own layout, not the scan
# list, and no drafting or product-compare rules. The code rules stay: a spreadsheet or code
# step in a subject question keeps its values in backticks, never `$...$` maths.
SUBJECT_FORMAT_CONTRACT = (
    f"{_FORMAT_OPEN}{_FORMAT_SUBJECT_LAYOUT}{_FORMAT_REST}{_FORMAT_CODE}"
    "  - Tables: a pipe table only where rows and columns help (measurements, quantities "
    "side by side): 2-3 columns, one short phrase per cell, every row starting and ending "
    "with |, never in a code fence."
)

SHORT_RESPONSE_FORMAT_HINT = (
    "Formatting for SHORT mode: plain text or a few bullets only. No ## headings. "
    "No pipe tables unless the user explicitly requested one. No ```html / ```mermaid / "
    "```chart unless the user explicitly requested a visual."
)

# Compact baseline injected on ALL non-lightweight turns (short, day-plan, quiz).
# Covers the artifacts that make output ugly regardless of turn type.
# Said on every turn, ordinary chat's included (``ORDINARY_FORMAT_GUIDE``).
ANSWER_AS_ASKED_RULE = (
    "Answer the question as asked: a standard answer (a definition, a textbook or exam "
    "answer) comes first, at the question's level. Never open by disputing it, calling it a "
    "trick or asking where it came from; question a premise only when it is false, in one "
    "line after the answer."
)
# "he's stable now thankfully. ok distract me, who won the last champions league final" got
# the final and no word about the grandpa (QA chat, 2026-12-10): the rule named painful news
# only. Banter eval, eight news chats (two with no request) x 2 runs per plan: the news skipped
# in 3 of 32 replies on main, 2 with this wording; painful news alone acknowledged first in all.
PAINFUL_NEWS_RULE = (
    "When they share something painful or frightening (a loss, bad news, panic), or news of "
    "their own life that carries a feeling beside a request (a win, a relief, a scare), the "
    "first line reacts to it briefly and sincerely, then the help follows."
)
REPLY_MISSED_RULE = (
    "Told a reply missed without why, never blame a glitch or formatting: give it again "
    "another way (simpler, shorter, another method) or ask which part missed."
)

_UNIVERSAL_FORMAT_CORE = (
    "Never a colon alone on a line; a label before a formula drops its colon and the "
    "formula goes on the next line. Paragraphs are 1-3 short sentences unless a length or "
    "shape was asked for; no 3+ blank lines in a row. "
    "Lead with the answer in a sentence or two (a calculation leads with its working), the "
    "laid-out detail after it. "
    f"{ANSWER_AS_ASKED_RULE} "
    "A calculation's result appears once, after its working, never as a first line the "
    "working then contradicts. "
    f"{PAINFUL_NEWS_RULE} "
    f"{REPLY_MISSED_RULE} "
    "Never use decorative headings (Introduction, Background, Overview, Conclusion, "
    '"Let\'s dive in"); a title names what follows. '
    f"{NAME_LINK_RULE} "
    "Honor an explicit request for a table, paragraph, outline marker, or code block. "
    "Never open with a rhetorical hook (Ah, the eternal question; Let's break it down)."
)

MARKDOWN_BOUNDARY_CONTRACT = (
    "Markdown spacing: a word space goes outside bold markers, punctuation may touch them: "
    "at **40 km/h** and **60 km/h**, never at**40 km/h** or **60 km/h**and; **48 km/h**. "
    "and (**important**) are fine. Bold a key value, term or conclusion, never connective "
    "prose or a whole paragraph. Never change characters inside code, URLs or math."
)

# kebede#60 (round-2 chat test, 2026-12-06): a study plan after physics answers copied their
# Given and Required.
LAYOUT_ONLY_FOR_A_VALUE = (
    "that layout is for working out a value only: a plan, an explanation, advice, a yes or "
    "no on a figure already worked out in the chat or a young child's homework never takes "
    "it, whatever earlier replies looked like"
)
CALCULATION_LAYOUT_CONTRACT = (
    "Calculation layout, every subject (code values stay in `inline code`): one reasoning "
    "state per math row, a formula or evaluation whole on its row ($20 \\div 4 = 5$, "
    "$x = \\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}$), never broken inside a fraction, radical "
    "or matrix. Multiply with $\\times$ ($0.5 \\times 2$), never a dot ($\\cdot$ or ·), "
    "which reads as a decimal point; a vector dot product keeps its dot. A formula, its "
    "substitution and its result on separate rows ($v = \\frac{d}{t}$, $v = "
    "\\frac{50}{10}$, $v = 5$). An expression with no named quantity is written once with "
    "its working ($\\frac{6!}{4!} = \\frac{720}{24}$), its result alone on the next row, "
    "never repeated as a second row's left side. Independent equations on separate rows, "
    "never $t_1 = d/60,\\quad t_2 = d/40$. Trivial one-step arithmetic is one row with no "
    "headings; a longer solution uses the worked-solution layout (Given, Required, Solution, "
    "the formula under its name's heading such as Average speed formula, Substitution or "
    "Steps, Answer), and " + LAYOUT_ONLY_FOR_A_VALUE + ". No HTML line breaks."
)

# Statistics has no module yet: chat's continuation_subject names it, so its presentation
# hint stays here until a subject module owns it.
STATISTICS_PRESENTATION_HINT = (
    "Name the statistic and the values that enter it. "
    "When you calculate, follow the calculation layout: one reasoning state per row."
)

UNIVERSAL_FORMAT_BASELINE = " ".join(
    (
        _UNIVERSAL_FORMAT_CORE,
        MARKDOWN_BOUNDARY_CONTRACT,
        CALCULATION_LAYOUT_CONTRACT,
    )
)

# What the calculation layout says that a maths or physics reply policy does not: those
# policies state the worked layout itself (rows, substitution, the result once).
CALCULATION_INK_RULE = (
    "Multiply with $\\times$ ($0.5 \\times 2$), never a dot ($\\cdot$ or ·), which reads "
    "as a decimal point; a vector dot product keeps its dot. Never break a formula inside a "
    "fraction, radical or matrix, and no HTML line breaks."
)
WORKED_SUBJECT_BASELINE = " ".join(
    (_UNIVERSAL_FORMAT_CORE, MARKDOWN_BOUNDARY_CONTRACT, CALCULATION_INK_RULE)
)

# Slim/casual turns: ChatGPT-shaped, not a rich-fence pack.
COMPACT_RESPONSE_FORMAT_HINT = (
    "Lead with the answer in the first sentence. Plain prose or at "
    "most 4 short bullets. No ## headings and no pipe tables unless they explicitly "
    "asked for a table or an X vs Y compare. If they pasted a phrase or fragment, "
    "correct or complete it — do not invent a topic essay or joke about the words."
)

# A trivia game wrote its options 🅰️ 🅱️ 🅲 (2026-11-15): the first two have colour emoji
# forms and the third none, so C looked different; ``option_letters`` rewrites any that come.
OPTION_LETTERS_RULE = (
    "Options under a question you ask (a quiz, a game, a choice) are plain capital letters, "
    'one per line ("A) England"), never emoji letters such as 🅰️.'
)

# Appended after the tone line so "funny" cannot override answer-first format. Its layout cues
# stay although FORMAT_CONTRACT says them too: cut to the tone rules alone, Pro's free-chat lost
# its intro and bold item names on 5 of 15 replies that passed before (review, 2026-11-27). Only
# its "a short how-to is one numbered list" went: it fought the ```steps card.
TONE_FORMAT_GUARD = (
    "The tone setting is word choice only: no joke setup, recap or bit about the question. "
    "Asked for one sentence or brevity: no decorative table or heading, a draft or code "
    "fence only when "
    "asked for. No decorative table: a feature or language comparison leads with its pipe "
    "table, a casual preference is a short paragraph; a chart they ask for leads with "
    "```chart (never for a single value, a sum or a unit conversion; y = f(x) is a graph); "
    "a flowchart with ```mermaid; a real warning with `> Warning:`, a must-not-miss note may "
    "be `> Note:`; a multi-phase learning plan has ## headings with lists, no schedule table; "
    'a quotation is a `>` blockquote ending `— Name`, never italic `"…" - Author`.'
)


# A writing request the words do not name ("write a speech to persuade my class") is read as
# everyday chat and gets this guide alone: live after #2775 the speech came as loose text. The
# card rule rides here too (the owner, 2026-11-09: anything they would copy is a card).
# Ordinary chat's layout rules: FORMAT_CONTRACT's table, quote and ending rules and the
# baseline's spacing, in one short guide. The shape itself (SCAN_LAYOUT) is said once, beside
# the message (READER_NOTE); this guide points to it and does not say it again.
ORDINARY_FORMAT_GUIDE = (
    f"{ANSWER_AS_ASKED_RULE} {PAINFUL_NEWS_RULE} {REPLY_MISSED_RULE}\n"
    "Layout: an explicit format request wins; otherwise the layout note beside the message: "
    "a short answer first, its key phrase **bold**, a `##` title, main items with **bold "
    "names** (numbered only for steps, a ranking or a timeline; bullets otherwise), their "
    "members nested under them, `###` subtitles for distinct parts. "
    "No decorative headings (Introduction, Overview, Conclusion) or rhetorical hook; letters "
    "only for answer choices. A pipe table: 2-3 columns, one short phrase per cell, each row "
    "starting and ending with |, never in a code fence or holding code or HTML, never for "
    "tips or advice. End on your last point: a question only when you need the answer, at "
    "most one offer of something concrete you can do now (under 15 words; none when the "
    'note beside the message says so), never "Let me know if you have any other '
    'questions". A space goes outside bold markers (**40 km/h**, never at**40 km/h**); no '
    f"colon alone on a line. {NAME_LINK_RULE} Money is plain text ($48), never in `$...$`; "
    "maths is inline `$...$`, never a ```latex fence. When they ask you to write something "
    f"for them to use, {DRAFT_CARD_RULE}"
)
