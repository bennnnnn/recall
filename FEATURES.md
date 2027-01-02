# Raylem — Feature Coverage & Roadmap

A reference of what the app does **today** versus what is **deferred** to a future version.
Raylem is a learning app that helps with everything: learn any subject (maths, physics and
chemistry worked step by step), and get help with questions, writing, plans and to-dos, with clean
formatted answers, multi-model support and, as one feature, memory of the user. Mobile = Expo (React Native). Backend = FastAPI +
Neon Postgres + Upstash Redis + LiteLLM (OpenRouter).

**Legend**
- ✅ Implemented
- ⚠️ Partial / with caveats
- 🔜 Deferred (planned)

---

## 1. Authentication (sign up & sign in)
- ✅ **Google sign-in** — single "Continue with Google" button (requires native dev build + the
  Google config plugin / iOS URL scheme to be set).
- ✅ **Sign up or I have an account** (owner, 2026-12-29) — the login screen asks this first; Apple,
  Google and email come after it, and the email page is that choice's, with no switch in it.
- ✅ **Account creation** — automatic on the first Google or Apple sign-in, or with an email and a
  password.
- ✅ **Dev login** — "Continue as Dev User" for Expo Go / local development (gated by
  `DEV_AUTH_ENABLED`, blocked in production).
- ✅ **Continue with email** (owner, 2026-12-29) — create an account or sign in with an email and a
  password (`POST /auth/email/signup`, `POST /auth/email`; `modules/account/email_password.py`). No
  code is asked but for a forgotten password: a 6-digit one emailed to the account at the address
  (`POST /auth/email/start`), typed with the new password (`POST /auth/email/code`; 10 minutes, 5
  tries, used once; `modules/account/email_code.py`). An account made with Google or Apple gets its
  first password the same way, its way in on a phone without that sign-in. An address with no
  account is emailed how to sign up, and the page answers the same either way.
- ✅ **Name after an email sign-up** (owner, 2026-12-29) — an email account comes with no name, so a
  page of its own asks "What's your name?" once, before the first tour, and can be skipped
  (`features/auth/components/AskName.tsx`). With no name the drawer and Settings show the email.
- ✅ **Store-review sign-in** — the same page: the one account App Review and Play review use
  (`modules/account/review_login.py`; off unless `REVIEW_LOGIN_EMAIL` and
  `REVIEW_LOGIN_PASSWORD_HASH` are set; docs/PRODUCTION.md).
- ✅ **Sessions** — JWT (HS256) access token (1h) + Redis-backed refresh token (30d), stored in
  secure storage; `POST /auth/refresh` and `POST /auth/logout` with access-token revocation.
- ✅ **Session recovery and account boundaries** — atomic secure credential pairs and Redis
  rotation; temporary failures preserve sign-in; startup offers Retry when validation is
  unavailable; old-account requests, cache writes and background sync cannot restore a
  signed-out account.
- ✅ **Auto sign-out on 401** — refresh is attempted first; definitive rejection signs out,
  while temporary refresh failures preserve the session for retry.
- ✅ **Sign out** — revokes server tokens, clears local storage, and signs out of Google.
- ✅ **Sign in with Apple** — iOS only (hidden on Android); requires Apple capability on App ID.
- 🔜 Passwords for everyone (only the store-review account has one), multi-device session management.
- ⚠️ **Simulator Keychain** — unsigned simulator builds cannot use Keychain (`errSecMissingEntitlement`). Configure Apple development signing and rebuild before verifying session persistence and native Google/Apple callbacks. Credentials stay in secure storage.

## 2. Conversations (chats)
- ✅ **New chat** — from the header `＋` and the drawer; created **lazily** on the first message
  (no empty "New chat" rows pile up).
- ✅ **Chat list** — grouped by **Today / Yesterday / This week**, then one heading per month
  ("November", or "November 2025" for another year), newest first, under plain headings (no count,
  nothing collapses); refreshes when the drawer opens.
- ✅ **Chats by day** — tapping a month's heading opens a calendar on that month: a dot marks each
  day the user wrote on (and the day a chat's heading files it under), a day lists its chats, and
  a tap opens one.
- ✅ **Open & load history** — full message history loads when a chat is opened.
- ✅ **Rename** — via the in-chat `⋯` menu (modal editor).
- ✅ **Delete** — via the in-chat `⋯` menu with a confirmation prompt (DB-level cascade removes its
  messages).
- ❌ **Search** — removed (owner, 2026-12-05): users scan the drawer's titles. The drawer's
  search field, the phone's `features/search/` and the API's `GET /search` are gone.
- ✅ **Pin** — pin/unpin a chat (chat `⋯` menu + drawer long-press); pinned chats show in a
  **Pinned** section at the top of the drawer. At most 20 pinned chats per account
  (`modules/conversation/pins.py`); one more is refused with `pin_limit`, which the phone
  words with the server's number.
- ✅ **Share / Export** — the chat `⋯` menu and the drawer long-press have **Share** and
  **Export as PDF**. **Share** makes a public link, ChatGPT-style
  (`{PUBLIC_SHARE_BASE_URL}/s/{id}`, an unguessable id), to a copy of the whole chat at that
  moment: later messages are not in it. The copy keeps the user and assistant messages as
  their reader sees them (no system rows, control cards or web sources; a photo or file is a
  `[photo]` / `[file]` line) with the title and the sharer's language (`modules/sharing/`).
  The link opens in the OS share sheet; the first share on a phone asks "Share this chat?":
  "Anyone with the link can read it. Your memory, files and other chats stay private." A link that
  cannot be made is a toast saying why, with Retry only when asking again can work (not at
  the 200 links' cap, past the hour's links, for a deleted chat or with sharing off). Anyone holding the link reads it without signing in:
  in a browser as a server-rendered page (`GET /s/{id}`: markdown, tables, code and KaTeX
  maths; a card the page cannot draw, such as a chart, graph, simulation, molecule, calculator
  or quiz, says "Open in Raylem to see this"; a sticky **Get Raylem** button to the App Store
  on an iPhone, else Google Play, `?ref=share_page`; Open Graph preview; `noindex`, a strict
  CSP, no cookies), or in the app when it is installed (universal / app links for `/s/*`,
  the read-only `app/s/[id].tsx`). **Settings → Data controls → Shared links** lists them
  (title, date) with Share again, Delete, and Delete all shared links. Deleting the chat or
  the account deletes its links; the data export lists them. `share_links_enabled` turns it
  off (every route answers 404). **Export as PDF** ends with "Shared from Raylem, the app
  that helps you learn anything." and the get-the-app link (`EXPO_PUBLIC_SHARE_URL`, marked
  `?ref=share`; without it, no link).
- ✅ **Manage from the drawer** — long-press any chat for **Share · Export · Rename · Pin/Unpin · Archive · Delete**.
- ✅ **Library** — drawer **Library** → paginated grid of the user’s verified attachments
  (generated images, uploaded images, and files — not web lookup / reference photos,
  which stay on the chat). Tabs: All / Images / Files; Images holds generated and uploaded
  pictures together, newest first (owner, 2026-12-07). Each account keeps
  at most 400 MB (free) or 4 GiB (Pro) in it, checked at presign
  (`library_storage_bytes`; over it, 409 `storage_full`). A web lookup's reference photos
  are part of their message and not counted; a resend's copy counts (it goes with its chat),
  so resending a file cannot store without limit. Settings → Account → **Library storage**
  shows what is kept of that total ("123 MB of 400 MB", `GET /attachments/storage`, the
  sum the presign checks) and opens Library.
  Search is a case-insensitive substring on filename, MIME type, and the **linked message
  body**. For generated images that includes the **previous user message** (the draw
  prompt) and the prompt stored on `original_filename`, not only the assistant
  `[Image: …]` marker. Tap an image for a fullscreen viewer: black page, Close on the
  left, More (⋮) / Download / white Share pill on the right, nothing at the bottom;
  swipe for the next photo (it loads the next page near the end), pinch or double-tap
  to zoom, and it follows the photo by id so a delete never acts on the wrong one.
  Toasts show inside the viewer. Long-press (or a screen reader's actions) for Use in
  chat / Open chat / Share / Delete. Share hands over the file through expo-sharing
  (Android's RN Share would send only a path); generated images get a slugged file
  name with a real extension. Tap a file to read it (PDF and text in-app; other types open on
  the device). The attach sheet also opens Library. Deleting a chat leaves
  its uploads and generated files in Library (Open chat hides when the thread is gone). Lookup
  photos stay on the chat only. Explicit Library
  delete removes the file. A failed thumbnail stays with Retry; the row is dropped
  only after the server confirms the file is gone. Opening Library warms the All page
  from the drawer tap (20s cache, same window as Memory); tab snapshots avoid a
  wrong-grid flash. Logout, chat delete, upload, and image-gen invalidate it.
- ✅ **Attachment reliability** — picker and Library completions
  stay in their account and conversation; pagination failures retain rows with Retry.
  Downloads use distinct cache files, verify cached files still exist, and clear on logout.
  Temporary storage failures preserve attachment records; failed object deletions remain
  queued for cleanup. Local upload retries cannot overwrite an existing Library file.
- ✅ **Photos leave without their metadata** — every picked photo (library, Files,
  scanner, profile) is uploaded as a re-encode with no EXIF, GPS or XMP, upright; PNG and
  WebP keep their format, the rest become JPEG, and a GIF keeps its frames with its
  metadata blocks dropped (`features/attachments/model/attachmentPrep.ts`).
- ✅ **Long pastes become a file** — one paste of more than 2,000 characters goes in as a
  "Pasted text" chip (its first words and length; a tap reads it all, × removes it) and is
  sent as `pasted-text.txt` through the attachment upload. The model reads up to 32,000
  characters of it inline, as much as a typed message, and the rest by retrieval; other
  documents keep their 12,000. One paste holds at most 200,000 characters (about 100
  pages): a longer one adds nothing and says so, and the API refuses it too. A typed draft
  over 32,000 characters shows a note and holds Send (`features/chat/model/composerPaste.ts`,
  `features/chat/model/messageLimit.ts`, `modules/attachments/pasted_text.py`).
- ✅ **Archive** — drawer long-press and in-chat `⋯` menu; archived chats show in a separate
  section and are excluded from the main list.
- ✅ **Multi-select** — drawer **Select** mode: tap rows to choose, then bulk **Archive** or
  **Delete** (with confirm).
- ✅ **Chat management reliability** — manual titles survive delayed
  generation; pin/archive updates are atomic; drawer and header changes stay in sync.
  Bulk partial failures preserve successful actions, and stale reads cannot restore
  deleted chats. Saved history and the wait for a new chat's title respect navigation and
  account changes. A drawer open shows the list it holds and reads it again (ETag) behind the
  rows once this phone changed a chat (a reply saved, a title, a pin, an archive, a delete) or
  once the list is past its 20 s stale window; the open chat's header title, pin and archive
  follow that list's row, so a rename or archive on another device shows with its next read.
- ✅ **A chat deleted elsewhere** — a chat the server no longer has (deleted on another device,
  or a draft chat its retention let go) goes as this phone's own delete takes it, whichever read
  or change finds it (opening it, a return to the app, a page, a rename, pin or archive, a send
  refused as not found): its drawer row, saved thread and files go, its unsent message goes to
  New chat's composer, the screen opens New chat, and "This chat was deleted." shows once.
  Deleting one already gone is a delete. A memory fact gone the same way leaves its page.
- 🔜 Chat-list pagination beyond the current 200-row limit; pins take priority within it.
- 🔜 Folders.

## 3. Messaging behaviour
- ✅ **Streaming** — token-by-token over WebSocket; the reply appears as it's generated.
  Ordinary turns show typing dots only (no “loading memory / working on it” staircase).
  Status labels are reserved for real extra work while it runs: web search, files, math,
  a reference-photo lookup ("Finding a photo") and image gen; the server sends
  `composing` once a tool is done, so its label never outlives it. Hard turns say what
  they are doing once it has run a second: "Thinking… 12s" while a model reasons
  (counted from when it was asked; its reasoning is never shown), "Planning the answer…"
  for a slow tool-selection round, and "Checking the answer…" (or "Finding a photo…")
  under a streamed reply whose last step runs before it saves; the label goes when that
  step ends, and at `stream_end` at the latest. After the first
  token, 20 s without new text shows "Still working on it… Tap Stop". A card fence
  (quiz, steps, array, any data-bodied registry fence) is a quiet placeholder
  until it closes, a table waits for its delimiter row, and verified-solve markers or
  text-written tool calls never reach the phone. Turn start overlaps waiting for the previous reply to persist
  with user/quota load (regenerate still waits first so it does not miss that reply).
  Attachment-chunk probes run only when they can apply;
  time/location answers skip a database checkout.
- ✅ **Stop generation** — cancel mid-stream (send button becomes a stop button, until the
  reply's text is all in: at `stream_end` Send works again, and a turn sent then goes out
  once that reply's `done` lands, or once a reload finds the saved reply when no `done`
  comes in 12 s; a reply whose save fails then says “This reply wasn’t saved.”); the partial reply
  is kept and marked incomplete (“Reply stopped.”). A reply the server cut off (a
  provider drop or the token limit) says “This reply was cut off before it finished.”, and
  the newest one offers **Continue**: a user message through the chat's send path, and the
  next turn's prompt is told the last reply stopped short, so it picks up where it stopped
  in any language. A model that thinks without answering (out of its reasoning tokens, or
  `chat_stream_thought_ceiling_seconds`, 75 s) gives way to the next model with thinking
  off, or the same one once more when it was the last; one that goes silent mid-thought
  gives way after `chat_stream_thought_idle_seconds` (10 s), not the 30 s idle wait; a message with eight or more
  numbered or labelled parts gets no thinking pass and says up front what the reply covers
  and what it can't do here. The kept text never changes after Stop: the cancel frame
  says how much the phone drew (`shown_chars`), the server saves that text made safe
  and laid out (no verified card, note or sources added), and a Stop
  before any text shows saves nothing. The count only trims what saves: the turn is
  charged what the server sent (a Stop with at most 120 characters sent is given back).
  A dropped connection is no Stop, over the socket or SSE: the reply finishes and
  saves whole. Over SSE the phone names each stream (`stream_id`) and says Stop for it
  with `POST /chats/{id}/stream/stop` (`shown_chars`), then closes it once that request
  lands (2 s at most); the stream reads that Stop once its client is gone, on any
  machine (a Redis key per user, chat and stream, `modules/chat/transport/sse_stop.py`). **New
  chat / leave does not abort SSE**; leftover events are ignored for the next thread. `GET /messages` waits for
  the in-flight SSE producer the same way it waits on WS.
- ✅ **Per-thread composer drafts** — text is saved per chat (and a separate New Chat slot).
  Opening another thread restores that draft and clears attachment and in-progress
  dictation so they cannot send into the wrong conversation.
- ✅ **Clarifying questions as a tap card, like ChatGPT** ([docs/clarify.md](./docs/clarify.md)) —
  when the best answer depends on what the user means or wants ("What is the best country?")
  and memory and the chat do not say, Raylem starts the answer (the strongest few options,
  one bold line each), asks "**But let me ask you one thing.** What do you mean by *best*?",
  and ends on a `clarify` card: 1-3 questions, 2-8 emoji-led choices each, the first one
  picked, and one full-width button named for what it does ("Find my best country"). The
  button sends one sentence ("Recommend the best country for me. Main priority: Making money.
  Geographic preference: Anywhere. Compare the strongest options…"), and the next reply opens
  with a direct recommendation for the user, then the full answer. Typing instead also works.
  Never for facts, problems, greetings, reminders, pictures or drafts with a purpose. The
  server checks the card before it is saved (`chat/clarify_card.py`,
  `finalize_text.settle_clarify`), shows it to the model in history as one "Asked:" line, and
  gives the next message what to answer (`chat/clarify_turn.py`).
- ✅ **Teach-me lessons (ChatGPT's lesson shape)** — “teach me X”, “help me learn X”,
  “I want to learn X” (and the teach verbs in the other app languages) and “help me
  understand two sum” / “walk me through quicksort”. A teach verb that also means
  “show”, with the picture as what it shows (Spanish “enséñame una foto de…”), gets no
  lesson when the turn's read says the message asks for a photo or a picture and nothing in
  it asks to be taught (`chat/lesson/lesson_layout.no_lesson_for_a_picture`). One idea (“teach me Python
  dictionaries”) gets exactly that lesson; a whole subject (“teach me Python”, “cooking”,
  “English”) first gets 5-8 topics in learning order and one question about where to
  start, and the answer (“3”, “start”, “I'm a beginner”) starts Lesson 1 there. A lesson is
  a complete reply: a one-line hook tied to the user's goal or level from memory (one fitting emoji),
  `### Lesson 1: <topic>`, then numbered sections that follow what is taught: a language's
  words get ten `**Meaning:**` / `**Example:**` sections; a concept gets the one idea, how
  it works and one worked example (never a glossary of its terms); a process its steps as a
  `steps` card, drawn as boxes joined by arrows (`StepFlow`), and a worked example; code
  3-5 sections explained line by line with its output, an `array` card for values over
  their indexes, cost in math ($O(n)$) and a comparison table. Then an unnumbered
  `### Your turn` (the server takes the number off one the model wrote) with a `quiz` card
  (pick an option, **Check answer**, see why; checked on the phone, nothing is sent) and
  one line previewing the next lesson. A how-to gets its steps as the same flow card when
  the turn's read calls its answer one practical procedure done in order (“how do I make a
  budget”, “how do I set up a printer”; `chat/steps_turn.py`), never a school method, which
  gets numbered lines and a worked example (owner, 2026-12-12), or the message asks for
  steps in words (“step by step”); tips and a goal reached several ways (“how to look
  handsome”, “save money”) get bullets, numbers being only for order (owner, 2026-12-11),
  and a how-to the read gives no answer for in time keeps the scan layout. A practice card never repeats one the chat's cards
  already showed: each is listed beside the message (question, code and options), and a
  card shown again whole gives way to a fresh one (`chat/practice_asked.py`). An answer to
  the last reply's cards (“b”, “the second one”, “35”, “1.2 times 10 to the 24?”) is read
  by the turn's read as the option it names, graded by the server against each card (the
  verdict names the option by its letter and words, “D (4, 3, 2)”, and the reply says the
  letter only when the message did; an option's whole words beat its letter) and
  never laid out as a calculation, except a wrong pick on a practice problem set after a worked
  answer, which is worked again with that answer's headings, letters and formula; the reply
  waits for that read. An ask to see how a practice problem is done ("Show me how", "how?",
  "explique-moi"), right after it or after its grade, is that problem, solved by the server and
  laid out as the chat's first working was, never in plain words (owner, 2026-12-15; the turn's
  read is asked so while a practice problem is open, `chat/practice_shown.py`). A card with nothing to
  work out (a turn the read calls everyday, no code and no maths sign in the card) is graded
  by its key, which its explanation was held to when it was shown. Any other card the app did not
  solve is graded by whether the answer is its keyed option, which stands unless the
  model's own working reaches another option or none (a lesson's card too, and a half-right
  answer is wrong); a slip is named only by quoting the learner's own line, a line whose own
  arithmetic is right is no second slip, and an answer sent alone (“8.20”, “C”) is told it
  holds no working, so the reply guesses no slip (`prompt_constants/practice.py`,
  `chat/card_grading.py`); when the app grades one pick wrong, an answer the verdict calls
  wrong, or says they picked, that is none of the card's options becomes the option they
  gave (`chat/pick_quote.py`). A wrong pick on a factoring or antiderivative card is graded
  with what it works out to (“multiplies out to 4x² − 21x − 49, not 4x² − 49”, or “is not
  fully factored”; “differentiates to …”), so the one fix names its own slip
  (`math/card_options.option_workings`). A question asked with the student's own answer or working (“I got
  83”, “area = 10 x 6 = 60 right?”) gets one line after the Answer saying whether theirs is
  right, on the values their line writes (`chat/their_answer.py`), and the recap pass keeps
  that line; maths' server-written reply leaves a result stated with a check asked (“… I got
  27, is that right?”) to the model, as chemistry's does. An antiderivative's options, a
  factoring card's factorisations (the same factors in any order) and a balance's coefficients
  are held to the solve too (`math/card_options.py`,
  `chemistry/card_options.py`). A question that only names an option (“why is 18 wrong?”,
  “is it 35 or 52?”) is answered, ungraded; one answer after several cards that says not
  which (“B”) is asked about first, unless the cards ask one question and it names at most
  one option.
  An answer or “ok next” after a lesson gets the next lesson's contract (a pick graded wrong
  gets a tutor's retry instead: “Not quite”, why and the right answer in a sentence or two, then
  the lesson's title and one fresh card on the same idea, never the lesson taught again,
  `prompt_constants/lesson_flow.py`; QA chat, 2026-12-13); a yes to another
  offer, a pick among offered choices or a question of its own gets a note to do that
  instead of a new lesson (`chat/decision/decided_turn.py`). Every practice card is held at
  finalize (`chat/quiz_check.py`, `quiz_hold.py`, flag `quiz_check_enabled`): its question is
  solved by the checked solvers, and a card none of whose options is the server's goes (a
  reply whose every card went gets one fresh card on the first one's idea, never one the chat
  asked before, held the same way in its place; only when that goes too does the reply say in
  one line that its practice was left out); a key moves to the server's option
  only when the card's own working reaches it; a card that thinks aloud, or whose working ends
  on no option, goes; options are shuffled (the key follows) and "Exercise N" counts on
  through the chat; the phone draws the card once the reply settles. A worked answer on a
  turn that asked for no practice loses its cards silently, as does an explanation in a chat
  that has shown cards before (the model copies them), and the practice offer follows
  where its own rules allow (`chat/practice_asked_for.py`, `chat/practice_offer.py`). A `quiz` or `array` fence whose JSON is broken still reads: the question,
  lettered options and a **Show answer** tap, or the list's values as text
  (`lib/lesson/lessonFences.ts` loose readers); a fence counts as finished once its braces close. The next turn grades a typed answer (“Correct! 🎉” or a
  short fix), then teaches Lesson N+1 from the preview once the answer is right; confusion re-explains the same
  lesson a new way, random input is not graded, and “everything at once” / a cheat sheet
  wins. A day or more after the last lesson, the next one opens with a two-line recap and a
  warm-up quiz. Each lesson keeps one ordinary memory line per chat (“Learning Python:
  reached Lesson 3, Dictionaries … Covered: …”, `lesson_progress` job, no LLM; a hand edit
  to memory after the lessons began keeps it out, and lessons taught while memory was off
  are not in it), so “teach me Python” in a new chat
  offers to pick up where they stopped. Its subject is the “teach me” the lessons answer
  (a count or schedule ends it: “python 2 hours a day” is Python); a new “teach me” and a
  Lesson 1 start a new course line; lessons that answered no “teach me” keep no line (the
  chat title never names the subject). Only that job writes the line: the extraction
  model never adds, updates or supersedes one, and consolidation never merges one. Prompt:
  `modules/chat/prompt_constants/teaching.py` and `lesson_flow.py`, the shape restated beside
  the message. The server holds the parts the app reads (`modules/chat/lesson/lesson_shape.py`): a
  lesson the model wrote without its title or card gets `### Lesson N: <topic>` (N one past
  the chat's highest lesson) and a `quiz` card written from the lesson by a cheap model,
  save a walkthrough found by its words alone that the card's call reads as no lesson
  (“good first cars that dont break down a lot”, maya#70), which stays as written; an
  outline gets bold topic names, its topics when it only asked about the level, and its
  question last. “I'm stuck on X” teaches a subject, never a thing of the user's own (“I
  don't understand the error”, “the email my landlord sent”). Procedures (“teach me how to
  install Docker” / “walk me through changing a tire”) are no lesson: they get the steps
  flow card when the read calls them one procedure or the message asks to be walked
  through, else a numbered list.
- ✅ **Follow-through, not templates** — a short “yes/go/sure” after an offer is
  not a greeting. A short answer (“no”, “got it”) to a question or lesson step
  loads the recent messages and continues the thread. “One sentence” / briefly beats chart, compare, and how-to
  layout. Sequence diagrams use `sequenceDiagram`, not a flowchart. Bare
  “write me an email” asks one purpose question; a named purpose still drafts
  now. Real/my chart data without numbers asks once instead of inventing a
  sample as the answer. “Continue” / “keep going” resumes the last reply where it
  stopped, never a restart or recap, and the window keeps that reply whole even past the
  token budget; “fix that” works on the last reply. A correction (“no, I said I'm
  vegetarian”, “actually I meant Python 2, not 3”) carries a short contract beside the
  user turn: apply it, drop the old assumption, no long apology
  (`prompt_constants/conversation.py`). “In detail” / “deep dive” gets the detailed length;
  one sentence for one part and detail for another gets each its own. A reply's last line
  loses a generic closer (“Let me know if you have any other questions”, “Hope this
  helps”), never inside a fence, a quote or a draft the user asked for
  (`modules/chat/generic_closer.py`). A photo too blurry or cropped to read gets what is
  unclear and a request for a clearer one (`attachments/vision_notes.py`).
- ✅ **Send stays busy until accepted** — after Send, the composer clears so the next
  draft can be typed, but Send and Attach stay disabled until upload/create finishes.
  A failed turn restores into an empty composer and does not overwrite a newer draft.
- ✅ **Regenerate** — re-run the last assistant reply.
- ✅ **Message folding** — long **user** messages collapse past ~320px with a fade +
  **Show more / Show less** (disabled while a reply is still streaming). Assistant replies do
  **not** fold (code blocks may still fold). Do not reintroduce assistant-body folding.
- ✅ **Copy** — copy a whole message (keeps code syntax, `$`, identifiers, and
  ` ```answer ` results; skips reminder/control JSON). Dedicated copy per code
  block. Read-aloud uses a separate spoken form (prose + the visible result;
  a short label for charts/diagrams; never control JSON). Copying a message (a reply or a sent
  one) shows the check and the toast "Copied"; on Android 13 and later the system's own
  clipboard popup says it, so the app adds no toast (`lib/clipboard.systemConfirmsCopy`).
- ✅ **Like / dislike** — thumbs up/down persist per message (saved to the backend and restored on
  load); tapping the active rating clears it, with no toast. A thumbs up says "Thanks for the
  feedback!". A thumbs down is saved at once and a sheet opens under the title "What went
  wrong?": five reasons as chips that wrap, any number picked (Wrong or inaccurate, Didn't
  answer my question, Too long, Hard to understand, Unsafe or offensive; a picked one is
  highlighted, a second tap unpicks it), a note "Tell us more (optional)" of up to 500
  characters (five lines tall at most, then it scrolls inside), and Submit, enabled once a
  reason is picked or the note has words; the note and Submit stay above the keyboard. Submit saves the reasons as codes and the note trimmed
  (`messages.feedback_reasons`, `messages.feedback_note`, migration 0148; `PATCH
  /chats/{id}/messages/{id}/feedback` takes `reasons` and `note` only with `down`) and thanks
  the user. Closing the sheet keeps the dislike with neither (with a note typed, it asks
  Discard or Keep editing first); any other rating clears both, and a plain down keeps them.
  The account export holds both. A `reply_rated` event counts the rating once, from the request
  that changed it (the thumb's, or Submit's when the thumb failed or landed later), and one more
  per reason, each with its code; never the note
  (`features/chat/components/FeedbackReasonSheet.tsx`, `features/chat/model/replyFeedback.ts`).
- ✅ **Per-message model** — the model used is recorded on each message.
- ✅ **Read a public source** — with web search on, chat checks up to three requested
  HTTP(S) links before answering. It handles plain and Markdown links, common bare
  domains the message says to read. A site only named ("what does Wikipedia say") is searched
  like any question, when the turn's read says so.
  The reader extracts static HTML, text PDFs, DOCX, XLSX, PPTX and text data such as
  CSV, Markdown and JSON. A source can be up to 10 MiB. The prompt carries selected
  excerpts, up to about 12,000 characters per turn. PDF page references count from
  the first physical page. For a scan, attach the document for the upload OCR path.
  Sign-in, paywalls, scripts and interactive page controls are outside the reader.
- ✅ **General web search** — two models read the message.
  a fast model reads it as the turn loads (`modules/chat/decision/turn_decision.py`, `live_read_enabled`,
  on) and says whether its answer depends on facts that change (news, scores, prices, rates,
  weather, who holds an office now, the latest or next of anything, whether something is out
  yet) and, if so, the query a person would type, written with the conversation in view. Its
  query is searched before the reply, which answers from the results in one call. When it
  answers that nothing changes, the reply is offered no `web_search`: the read is the one
  decider. Only when it gives no answer in time does the reply's own model call carry
  `web_search` (`tool_loop/reply_calls.py`, `reply_search_tool_enabled`, on) and may call
  it; the tool's description says when. The read sees the last
  two exchanges, quoted, and is measured on `app/tests/behavior/search_need_corpus.json`. The
  keyword rules that used to decide (about 110 regexes) are gone: "What is going on" opening a
  chat was searched and answered with a song, and "who won the last world cup" was answered
  from memory. Measured on 70 live prompts before shipping: greetings, small talk, maths and
  advice do not search; questions whose answer changed since training search 22 of 24 times
  (the reply's model alone: 10 of 24). A greeting, a verified solve or a turn the server
  answers itself is not offered the tool. Tavily (or the DuckDuckGo fallback, when Tavily
  fails) runs the search; one Tavily reservation per turn, shared by the read's search and the
  reply's own call. Past the plan's daily searches (Pro 40) a turn searches nothing and the
  tool tells the model the day's searches are used up; Free's searches follow its messages
  (one a turn). A Redis reserve failure (or a missing user) fails closed to
  **DuckDuckGo only** — DDG is uncapped (latency only). Search cache keys include `user_id`. A
  search that finds nothing or fails says so in the tool result, so the reply cannot look
  live from training data.
- ✅ **Voice input (STT)** — live dictation: in a dev build the composer mic streams over
  **WebRTC** to an OpenAI Realtime transcription-only session (`gpt-live-transcribe`, catalog
  alias `speech-dictation-model`; no model answers in it). The mic records from the tap
  (`expo-audio`) while the call connects, with the call's mic muted; once the call is up, at a
  pause, the call's mic goes live and the recorder stops 100 ms later, so nothing said while it
  connected is lost. When no pause comes and the handoff cuts the speech, a word both
  transcribers finished from that 100 ms is said once (up to two words, `takeText`); a word said
  again across a pause stays. That recording is transcribed under the take
  (`/speech/transcribe` with `dictation_call_id`: the take's own slot, `dictation.claim_slot`)
  and its words go before the call's (owner, 2026-12-05: no "Starting…"). The composer's row
  shows only the full-width wave, never the words (owner, 2026-12-05): a Cancel X in a filled
  well, the wave, and the composer's own Send where Send always sits. Send ends the take: the
  last audio is committed, and once the whole take's words land, about half a second later,
  the draft (typed text first, then the words) is sent, once; Send shows busy meanwhile. A take
  that heard nothing sends nothing, a failed transcription or a refused send says why and sends
  nothing, and a take with words missing (its start lost, a stretch failed, or the stop's last
  words never came) lands in the draft to be checked, saying so. The time limit or
  a dropped call ends a take without sending: its words land in the draft (after the draft,
  never over typed text). A cancelled take, a chat left mid-take or a failed send restored
  never finds half-heard words in a draft. The server mints the session and
  keeps its secret (`POST /speech/dictation/session`, `/connect`, `/end`;
  `modules/speech/dictation.py`), charges one `speech_transcription` slot per take (given back
  when nothing was heard, at most 10 times a day on the phone's word), and hangs the call up
  itself `SPEECH_DICTATION_MAX_SECONDS` (45 s, the phone's own limit) + 15 s after the connect by a delayed
  `dictation_hangup` job. Where WebRTC is missing (Expo Go, the iOS Simulator) or the call
  cannot be made, or the take ends before the call is up, the recording from the tap is the
  take (at most 45 s) and is uploaded to `/speech/transcribe`, charged to the take's slot when
  one was minted. Which
  transcriber writes it follows the app's language (`speech.service.STT_ROUTES`): English,
  Spanish, French, Portuguese, Russian and Turkish go to Whisper Large V3 Turbo through
  OpenRouter (`speech-stt-model`, `gateways/transcription_gateway.py`; billed per second of
  audio, $0.0002-0.0007 a minute by host); Amharic goes to OpenAI's `gpt-4o-transcribe`
  (`speech-stt-openai-large-model`, ~$0.01 a minute of Amharic), which writes it in Ethiopic
  script; Hindi, a clip with no language, and any clip a route before failed go to
  `gpt-4o-mini-transcribe` (`speech-stt-openai-model`, ~$0.003 a minute) as before. Whisper
  wrote Amharic as garbage and misspelt Hindi, and mini wrote Amharic in Latin letters, on
  2026-11-24. The app's language only picks the transcriber: the transcript is in the language
  spoken. Whisper is told no language (told the app's, it translated Russian and Spanish clips
  into English, 2026-12-01); OpenAI's transcribers get it as `language`, a hint they never
  translated to, and a code OpenAI refuses (Amharic's `am`) is sent as nothing: a prompt naming
  Amharic wrote spoken English in Amharic. Live dictation keeps the app's language as its hint
  (`gpt-live-transcribe` wrote other languages as spoken). Pro, **100/day**; on Free the mic opens
  the plans (the server refuses Free with 403).
- ✅ **Live talk (Pro)** — a **voice chain** on Raylem's own server (owner, 2026-12-15:
  much cheaper than OpenAI's realtime model, which it replaced). The ⋮ menu's Live talk row
  opens a socket (`/ws/live-talk/{chat_id}`, `modules/speech/live_socket.py`; protocol in
  `docs/LIVE_TALK.md`). **Listen:** the phone ends a turn after about 550 ms of quiet (its
  VAD), or at a tap. What the user said goes up the socket at each 250 ms pause and is
  transcribed while the phone still waits (`liveStreamEar.ts`, `live_early.py`; a phone that
  cannot stream its microphone sends a recorded clip), read on OpenRouter (`speech.service.live_talk_routes`; owner, 2026-12-18): in English,
  Spanish, French, Portuguese, Russian and Turkish by **Whisper Large v3 Turbo** first (0.4 to
  1.1 s a sentence, about $0.0005 a minute of speech), then Gemini; in every other language,
  Amharic and Hindi included, which Whisper writes wrong, by **Gemini 3.5 Transcribe** first
  (1.4 to 2.3 s, about $0.005 a minute; of seven transcribers only it wrote Amharic right and in
  Ethiopic); then the language's recorded-clip transcribers. A clip Whisper says is in a
  language it misreads (Amharic said with the app in English came back in Latin letters,
  labelled Swahili) goes on to Gemini. A clip bills only what was said. The call's
  streamed transcriber (`gpt-live-transcribe`, words as you speak, $0.017 a minute of call
  silence included, and wrong on Portuguese and Amharic; `modules/speech/live_listen.py`) is
  behind `LIVE_TALK_LIVE_TRANSCRIPTION_ENABLED` (off); the server's `ready` says which, and
  with it off the phone opens no WebRTC mic. Clips take none of the day's voice inputs. **Think:** the words run as the chat's **own turn** (`chat.run_spoken_turn`): the
  same model choice, memory, history, checked answers, quota, spend limits and save as a typed
  message, with one voice note in the user's line of each model call (`prompt_constants/voice.py`:
  short spoken sentences, no markdown, maths and units in words, the user's language; a system
  message after the history reaches Claude as the system prompt's, where Haiku laid out 9 of 9
  spoken replies, against 0 of 12 with the note in the line, 2026-12-18) and without the
  worked layout, drawn figures, charts and a lesson's card, which a voice cannot say. The turn
  is saved to the chat like a typed one, post-turn jobs included. **Speak:** the reply is cut
  into sentences as it streams (`modules/speech/sentences.py`: abbreviations, decimals, units
  and maths never end one; the first may end at a clause), each said as words
  (`spoken_reply.py`) and sent to text-to-speech at once, three side by side, the clips going
  back in order (`speech_queue.py`), so the first audio follows the first sentence; in
  Amharic, Russian and Turkish the reply is written first (up to 400 characters) and read in
  one go, which keeps its voice from changing between sentences. The voice
  is the reply voice, through Listen's engines; a checked answer's card is said.
  **Interrupt:** the stop button while Raylem speaks stops the voice (clips still being made
  are cancelled) and the reply (saved as far as it got, as a typed Stop) and listens again.
  Speaking over it does the same on iOS with the call's transcriber (its voice-processing mic
  cancels the phone's own voice). Android does not listen while Raylem speaks, so it never takes
  Raylem's own voice for the user (owner, 2026-12-18): there, and with the recorded clip, it is
  the stop button only. An interrupted reply charges only the voice that has played. A turn said over a reply starts once that reply has stopped
  and saved. Free opens the plans. Pro: **60 minutes per billing month** (from the day the paid
  period started; a free trial gets 10 minutes in all), counted from the call's **audio**:
  your speech and the reply spoken (`quota.charge_live_talk_seconds`), finished or failed; a
  call needs a minute left to start, a reply stops where the minutes do and the call ends
  after it. Each turn is checked as it arrives
  (session, plan, consent, spend limits, minutes). Every turn logs `live_talk_turn` (end of
  speech to transcript, transcript to first token, first token to first sentence, first
  sentence to first audio, end of speech to first audio sent, and `stt=live|early|clip`) and the
  call's transcriber its seconds and cost (`live_talk_listen`), and the phone's own end of speech
  to first audio heard (`live_talk_heard`). Settings → Account shows the minutes left. Tap the
  mic to mute; while Raylem thinks or talks that button is stop. No Listening/Speaking labels on screen; screen readers hear each
  phase as it changes. Without the microphone it says so in red ("Microphone is off") with Allow, which shows the phone's prompt again (Android after a first no), or Open Settings (iPhone, which asks once only); the same message says location or notifications are off (`lib/permissionOff.ts`; owner, 2026-12-29). A call
  has the whole screen: no header, no composer, no drawer swipe, only the face, and mute and end
  (✕) at the bottom, both white with a grey border; only ✕ ends the call. A tap on the face takes
  it down between those two and shows the chat: your words appear as you say them, Raylem's a
  sentence at a time, with no buttons under the replies until the call ends; another tap takes it
  back to the middle (owner, 2026-12-29). The orb is a glass
  ball in the user's accent, clouds of color always moving inside it (one Skia shader,
  `fluidOrb.ts`; owner, 2026-12-29); it swells and brightens only while Raylem's voice plays,
  with its loudness, and rests in its pauses (the clip's own sound, measured by the server,
  `voice_levels.py`, `liveVoiceLevel.ts`). With reduce motion on nothing moves. No OpenAI key or
  secret on the phone; it works in Expo Go too, on recorded clips.
- ✅ **Listen (TTS; "read aloud" in code)** — the reply's own language picks the engine, not
  the app's (`services/text/text_language.py`), and which engine reads each language is one
  setting (`speech_tts_engine_by_language`, `core/settings/media.py`): **Kokoro 82M** on
  OpenRouter (`hexgrad/kokoro-82m`, $0.99 per 1M characters at DeepInfra, asked first; $4 at
  Together, its fallback; first audio 0.43-0.55 s) for English, Spanish, French, Hindi and
  Portuguese, and **Gemini 3.8 Flash-Lite TTS** (`google/gemini-3.8-flash-lite-tts`, GA, on
  OpenRouter too, so no Google key (2026-12-18), through `gateways/gemini_speech_gateway.py`:
  streamed 24 kHz PCM made into a WAV; first audio 0.46-0.52 s; about $0.009 a minute, doubling on 2027-01-01) for Russian,
  Turkish, Amharic and any text that is mixed or unclear (measured 2026-12-15). tts-1 is gone:
  its first byte took 1.2-3.1 s and its Amharic was unintelligible, so **Listen in Amharic
  works now**. Gemini's clips are turned down 12 dB to Kokoro's loudness, so a change of
  engine or language keeps one volume. When an engine fails a clip twice its backup reads it
  (`ROUTING.read_aloud_backups`: Kokoro → Gemini Flash-Lite → Gemini 3.8 Flash TTS), and the
  rest of that reading stays on the backup. A lead too plain to name its language by its words
  ("Divide both sides by 3.") plays in the app's language when nothing contests it. No voice
  is given an emoji: the phone's read-aloud text drops them (`lib/emoji.ts`) and the server
  again before any provider (`modules/speech/spoken_text.py`). The phone sends a reply in clips
  (`POST /speech/tts` lead then rest, rest bound to the lead hash): the lead is the first
  sentence (60-140 characters), each later clip ~120-160 characters, fetched while the one
  before plays. **One reading, one voice:** the lead decides the engine, language and voice
  once (`reading`, `ListenReading`), and the phone sends that back with each rest clip. On the
  phone a later clip that fails is asked once more; failed again, the reading stops with a
  "Couldn't read the rest" toast whose Retry goes on from that clip. Each clip records its
  spend by its characters at its engine's catalog rate. Live talk speaks through the same seam
  (`speech.service.speak_with`).
  The natural (cloud) voice is Pro, with no daily count (each clip is charged
  to the day's tokens by its text's length); Free plays replies with the
  phone's own voice and never calls the server (which refuses Free with 403).
  Settings disclose AI-generated audio. Mic permission is not required.
  A lead that fails falls back to on-device `expo-speech` for the whole text (a speech 502 is
  not an API outage).
  Cloud clip playback needs a **dev build** (`expo-audio`); Expo Go still reads aloud via
  device TTS. JSON `POST /speech/tts` remains for non-streaming clients.
- 🔎 Physical-device barge-in and live provider verification remain release gates;
  offline tests cannot establish echo quality or interruption timing.

## 4. Formatting & rendering
- ✅ **Markdown** — headings, **bold**/*italic*, bullet & numbered lists (ink-colored
  markers), blockquotes, links, inline code (monospace on a light tinted pill, also in
  lesson cards; code such as `x = 5` is never drawn as maths), horizontal rules.
- ✅ **Code blocks** — a rounded card. A language-tagged fence shows that language
  in the top corner (Python, JavaScript). An untagged fence is a teaching snippet
  (`name = "john"`) and has no label and no guessed keyword colors. Copy floats in
  the opposite corner. Syntax colors mark keywords, strings, and numbers; names
  stay in the body ink. Horizontal scroll.
  Fenced bodies stay opaque to math/table beautification (`$$` in a Python string,
  a quoted GFM table, ASCII boxes in ` ```text `).
- ✅ **Syntax highlighting** — **Prism.js** token coloring for 40+ languages (comments, strings,
  numbers, keywords); heuristic fallback for unknown langs.
- ✅ **Tables** — styled (header shading, borders, cell padding).
- ✅ **Inline images** — Markdown `![alt](url)` images render (contained, rounded).
- ✅ **Image generation (every plan)** — Type an image request in the composer and send (e.g. "draw me a
  cat" or "Dog" then "Image"); the user bubble keeps that wording (not rewritten to "Generate
  image: …"). Daily caps: Free **3**, Pro **15**, stored as chat attachments. No separate
  prompt sheet, and the model must not send people to DALL-E / Midjourney. Stop
  mid-generation keeps the user message and shows canceled/failed + Retry. While it works, the
  card is a dot field with an accent wave (a Skia shader in builds with Skia; a band under a
  dotted cover in Expo Go), a stage line ("Sketching it out" … "Almost there") and an estimated
  percentage; tapping it starts a small dot game. Tap the result to
  view full-screen and save via the system share sheet. Only the server reads the request:
  the tap paints the bubble and typing dots first, and when a send might be a picture or a
  photo the composer then asks `POST /images/intent` (a picture is drawn under that bubble), which
  answers with the chat turn's own reading of the text and the chat's recent turns
  (`docs/fixtures/image_intent_cases.json`), and draws what it answers, so "show the steps"
  after a picture is chat. A maths, physics or chemistry turn is never a picture: "draw
  ethanol" gets the structure and "A lens has focal length 15 cm. Where's the image?" gets the
  optics; art ("a cartoon atom for our chemistry club poster") still draws. If the server
  can't answer within 3 seconds the send goes to chat, and the chat turn still draws a typed
  picture request.
- 🔜 **Music generation** — same composer-send path as image gen (no prompt sheet): user asks
  to generate a track, we generate a clip, store it as an audio attachment, and show a **compact
  inline player** on the assistant message (play/pause + scrub + duration — not a full-screen
  Now Playing UI). Pro + daily cap. Catalog alias + gateway (provider TBD); reuse
  `expo-audio` / attachment URLs. Do not start until image-gen’s storage/cap path is the
  template. Not TTS / not humming into the mic.
- ✅ **Math / LaTeX** — inline `$...$` renders in dedicated KaTeX Computer Modern faces (italic variables, upright digits/operators, superscripts, scalable continuous radicals, tight stacked fractions);
  display ` ```math` renders as **MathJax-SVG** (`MathSvgView` + `mathjax-full`, lazy-loaded
  and LRU-cached, themed via `currentColor`) on every build — no WebView — with a readable
  `MathText` fallback if conversion fails. Native builds use **Skia** for inline function
  graphs, the expanded pinch/pan graph explorer, number-line solutions, and shaded
  two-dimensional inequalities, with SVG as the Expo Go / stale-client fallback. Bare arithmetic (`12+3=15`) and identifiers (`x2`) are typeset as
  supplied — the renderer does not invent exponents. Server-side **SymPy** solves equations and samples graphs. Closed
  verified answers (`1+1=x`, factor a quadratic) return directly without an LLM
  turn. **Lessons** are server-rendered from verified `key_steps` for every
  supported equation/system/inequality unless the user explicitly asks for
  “just the answer”; an adjacent “how?” replays that same checked trace instead
  of asking the model to invent steps. Coverage includes equations (linear,
  pure-power, quadratic), linear and compound inequalities,
  2×2 linear systems, derivatives rule by rule, and indefinite integrals by
  method (u-substitution and integration by parts included). SymPy checks every
  line before it is shown; other explanations still stream.
- ✅ **Primary-school written arithmetic** — the API owns exact column traces for
  addition carries, subtraction regrouping across zeros, multiplication carries
  and partial products, and long division with bring-down rows/remainders. Decimal
  operands stay exact and terminating division shows placeholder zeros. Mobile
  renders the canonical trace in a dedicated Computer Modern card; “show steps”
  and an adjacent “how?” reuse it, while answer-only and hint turns cannot leak it.
- ✅ **Teaching pictures** — a closed request can draw place value and base-ten blocks,
  a number bond, a ten frame, an equal-group array, fraction bars, a fraction number
  line, an integer jump that starts negative, a decimal comparison, half-up rounding
  to a named place, polynomial or synthetic division, the unit circle at a standard
  angle, a quartile box plot, a frequency table, a stem-and-leaf plot, a short integer
  histogram, stated scatter points, a fair coin or die tree, or a point translation,
  reflection, rotation, or dilation. The picture is server-owned and the answer chip
  stays the verified value. “Just the answer” hides the picture. Multi-digit sums keep
  the column trace.
- ✅ **Check my work** — “check my work”, “where did I go wrong” or a bare column of
  worked lines: each line is checked against line 1 with SymPy (one unknown,
  polynomial sides up to degree 2). The reply marks every line, names the first
  slip (a sign lost moving a term, one side only, multiplying where dividing undoes,
  an inequality not reversed, a half-expanded bracket, a lost root, …) and
  continues from the corrected line with verified steps. “Don't finish it for me”
  / “just a hint” names the slip as a question and never shows the fix or answer.
- ✅ **Word problems** — no rule reads their words (2026-11-30). A model writes the
  problem down beside the reply, each value held to the question's words and a sum of money
  in the currency the question writes; the server solves it (`math/formal_read.py`, flag
  `math_formal_reader_enabled`). A card that agrees with the server's value is checked as
  the reply wrote it, a sum of money in its currency to the cent ($0.004 as it is); a card
  no right working reaches gets the server's value. With the reader off, ages, sums and
  prices get one structured call (`title-model`, flag `math_word_problems_enabled`) that
  translates the problem into an unchecked setup for the model, never a verified card. A process that never ends gets no setup. Raylem attaches geometry, graph, and
  algebra ` ```answer ` after the stream when the model did write. The composer **math keypad** inserts
  LaTeX on one 6 × 6 grid per page: Basics (digits, the four operations, x and y, fractions,
  roots, powers), Trig, Calc, Stats, then after Converter Symbols (relations, sets, geometry) and Greek, each with
  ⌫ in its top corner and ending in ← → ↵ (↵ starts a new line, for equations together). A key types into the box the caret is in; → leaves it. Converter shows
  the conversion in the space over its keys, each number beside its unit (tap a unit to change
  it), and sends a "convert … to …" question with **Send**; a draft waits under it, unchanged. While the keypad is open the composer shows a
  **live answer** under a draft made only of numbers as each key lands (`3+1×2` → `= 5`,
  `+2` → `= 7`), worked on the phone with exact fractions; nothing goes to the chat until **Send**,
  which still gets the server's checked answer. Letters, equations, inequalities and
  calculus get theirs from the server a moment after the last key (`x²=4` → `x = ±2`,
  `∫₀¹x dx` → `= 1/2 = 0.5`); a draft it cannot read whole, or offline, shows none. See [docs/math.md](./docs/math.md).
- ✅ **Recurring pay through a date** — questions such as “I make $3,400 every two
  weeks; how much by December 11?” use the device-local date and a deterministic
  calendar calculator, not a chat model or web search. The reply shows complete
  periods, remainder days, payment dates, the today-is-a-payday alternative, and
  daily proration so the counting assumption is never hidden.
- ✅ **Physics** — server-side extractors and pure solvers (see
  [docs/physics.md](./docs/physics.md)). Verified operations are the
  formula catalog, one entry per `physics_op`. Answers follow the card rule (two decimal places,
  three significant figures below 0.1, `services/stem/rounding_rule.py`), but a gas law's card keeps
  its data's significant figures as chemistry grades them (owner, 2026-12-03), with upright units, in the unit the question asks for
  ("in kWh", "in psi"); scientific notation is read whole (`2 × 10^-6 C`); a solve that skips
  a stated value of a kind it uses, leaves out a stated force, speed, length or angle, or
  answers a different quantity than the one asked, is declined. A student's own result
  ("I got 19.8 m/s") is checked, never used as a given, and a planet named in a side
  question ("would it be different on Mars?") does not replace Earth in the main one. A question the phrase extractors miss is read straight into a
  catalog law when it states the law's inputs and asks for its result (SUVAT for any
  unknown including u, d = vt in the written units, a dropped body's height, a
  horizontal launch, weight, Atwood, a pull against friction, lifting power, Kepler
  around a named planet, rotational KE; `Q = It` for I, `Q = CV` for any unknown,
  resistivity, `τ = RC`, RC charging and discharging, capacitors in series and parallel,
  an ideal transformer, `E = V/d`, `F = qE`, `W = qV` for a named electron or proton,
  a solenoid's field, a string or pipe's resonance, Snell for θ₂, a diffraction
  grating's angle, lens power, `f = R/2`, `m = −v/u`; the ideal-gas law for any
  unknown, Boyle, Charles, Gay-Lussac and the combined gas law, `Q = mcΔT` for any
  unknown, water mixtures, latent heat, expansion, kinetic theory (`v_rms`, mean and
  most probable speed, `⟨E_k⟩ = 3/2 kT`), a diatomic gas's `U`, absolute pressure,
  apparent weight, a floating fraction, capillary rise; photon momentum, threshold
  frequency and wavelength, stopping potential, decay constant, activity, mean life,
  the fraction remaining; hydrogen transitions, the Bohr radius, quantum-oscillator
  levels, relativistic momentum and energy, `E² = (pc)² + (mc²)²`, velocity addition,
  the Schwarzschild radius, the Boltzmann ratio and `S = k ln Ω`, energy-time
  uncertainty, and an orbit's period from its height); see "Adding a law" in
  docs/physics.md. An answer is in the unit its like givens share (two µF capacitors
  give µF). The STEM sweep (`app/tests/behavior/stem_sweep.py`, 753 physics turns) runs
  homework questions through the real chat path and fails CI on any wrong verified
  number, misread turn, reply out of shape or broken picture; it answers 574 of 597.
  Maths (458 turns, 339 of 362 answered) and chemistry (203 turns, 166 of 175) have their
  own sets.
  Mechanics:
  1D gravity kinematics, SUVAT in all four rearrangements plus s = vt − ½at², projectile (range,
  max height, time of flight, impact speed, launch angle from a range), scalar
  F=ma with resultants and components, KE / PE / work / power (including
  `W = Fd cos θ` and `P = Fv cos θ` when an angle is stated, the work-energy
  theorem, and mechanical-energy conservation for gravity or a spring), a physical
  pendulum, a conical pendulum, and the speed to just complete a vertical loop, momentum /
  impulse / 1D collisions, friction (`f = μN`, incline acceleration, `μ = tanθ`
  at the slipping angle, minimum force to move), circular motion
  (`a_c`, `F_c`, period, RPM and `ω = v/r`), springs and SHM (`F = kx`, `U`, spring and
  pendulum periods, `f = 1/T`, `v_max = Aω`), torque and moment balance.
  Beyond mechanics: **circuits** (Ohm's law, power, n-resistor networks,
  `Q = It`, `E = Pt`, `C = Q/V`, terminal voltage, one-junction Kirchhoff
  and a one-battery series loop, inductor emf and energy, RL growth and decay,
  sinusoidal RMS, reactance, series impedance, LC resonance, and average
  resistor power),   **waves** (`v = fλ`,
  `f = 1/T`, Doppler for a moving source or a moving observer of a stationary
  source, with a stated speed of sound and either party's speed in any unit, and the
  school form when both speeds are stated, plus a sound level and radiation pressure), **optics** (thin lens/mirror, speed-derived refractive
  index, magnification, Snell, critical
  angle), **thermal** (`Q = mcΔT`, `PV = nRT` for the missing pressure, volume,
  amount, or temperature, monatomic `U = 3/2 nRT`, isobaric `W = PΔV`,
  adiabatic `PV^γ` when gamma is stated, Carnot refrigerator and heat-pump
  COP, Newton's law of cooling, and Otto efficiency), **gravitation**
  (`F = GMm/r²`, orbital and escape velocity, surface gravity, potential,
  potential energy, orbital energy, and the circular Kepler period, with a
  named-body table), **fluids** (`P = F/A`, `ρgh`, upthrust, density, continuity,
  flow rate, horizontal Bernoulli, Bernoulli with both heights stated, and
  Poiseuille), **rotation** (`ω = θ/t`, moment of inertia, `L = Iω`, rotational KE,
  constant-α kinematics including θ = (ω₀+ω)t/2, `τ = Iα`, `τ = ΔL/Δt`, isolated `Iω` conservation,
  rolling without slipping, the parallel-axis theorem, and a two-gear train),
  **magnetism** (`F = BIL`, `F = qvB`, `Φ = BA`, and `sin θ` / `cos θ` when an
  angle is stated; Gauss for a sphere, shell, line, and sheet; Faraday's
  magnitude),   **materials** (`σ = F/A`,
  `ε = ΔL/L`, `E = σ/ε`, shear modulus, bulk modulus, and Poisson's ratio) and **modern** (`E = hf` or `hc/λ`, de Broglie, half-life,
  `E = mc²`).
  **What it refuses is the design.** An unstated collision type, a 2D collision,
  a convex mirror's image asked alone (the sign conventions disagree; asked with its size it
  is answered as sizes with the side and nature in words), an absolute temperature
  written as bare "degrees" (27 °C and 27 K differ elevenfold), efficiency from
  two temperatures (that is Carnot), a Doppler question with no stated
  direction, a price ("find the cost"), a magnification from a virtual image's
  distance asked alone, a moment of inertia for a "wheel" (the shape *is* the answer), a
  planet described but not named, buoyancy without a submerged volume, a
  Bernoulli question with neither horizontal flow nor both heights, an adiabatic
  process with no gamma, a Kirchhoff loop that is not one battery plus
  series resistors, a fall with no stated height, a series-parallel network, heating
  through boiling or melting, and a statement that asks nothing — all
  return no verified block rather than a plausible wrong number. Depth pressure
  says "gauge"; the magnetic force and flux state the perpendicular case when no
  angle is given; a pendulum period states the small-angle approximation; a
  level-ground range states equal launch and landing height; work and power
  state a parallel force when no angle is given; horizontal Bernoulli states
  that the height terms cancel. Those assumptions appear once,
  in the Formula section. Special relativity (Lorentz factor, time dilation,
  length contraction), entropy change, double-slit interference, Malus, Brewster,
  the infinite square well, hydrogen levels, and the Heisenberg relation are in
  the catalog. Still unverified, and answered without a verified block:
  the Schrödinger equation (wave functions), Planck's distribution, and general
  relativity beyond the Schwarzschild radius. Nuclear binding energy and mass defect are chemistry when the
  nuclear mass is supplied. A test keeps that list off the
  catalog. Every complete, single-request verified physics
  answer returns directly with Given / Required / Formula / Substitution / Answer,
  without waiting on the language model. A question in parts the result does not all
  answer, a yes or no about a value, and a side question go to the model with the
  verified block, so no part is dropped. Each answer carries its picture, and a physics scene the
  graphs of its motion asked for. A message of
  separate problems, each its own setup and question ("A car goes 100 m in 5 s; find its
  speed. A train goes 300 m in 10 s; find its speed."), is planned as one request per
  problem (`turn_prep/problems.py`): each is solved on its own and the reply is one question
  in parts, its one Given holding each value once, a part's letter only on the values of
  one symbol the problems give apart (a given is data, not a part). A comparison ("which is
  faster?") stays one question.
  - Trajectory ` ```graph ` fences are for SUVAT (position or velocity against time), a speed
    asked of a fall (`v(t)` beside the fall), and SHM.
  - A projectile or a drop is one labelled ` ```simulation ` scene instead of a path graph. It
    shows the ledge it leaves, R, H and θ as measure lines, and strobe ghosts.
  - Scene schema v2 also draws:
    - inclines that slide;
    - free-body boxes with labelled arrows;
    - Atwood machines on a pulley;
    - orbits with the planet to scale;
    - a ball on a string;
    - pendulums;
    - springs with an unstated amplitude, drawn at a display size;
    - collisions and recoils;
    - charges.
  - Circuits, ray diagrams (lens, concave or plane mirror, refraction) and waves (travelling,
    strings, open and closed pipes) are diagrams the phone lays out from the spec
    (`components/rich/diagrams/`).
  - Every picture has screen-reader alt text and a translated title.
  - 162 of the 163 STEM-sweep questions that want a picture get one (see
    [docs/physics.md](./docs/physics.md#pictures)).

  Trajectories and simulation scenes render in native Skia and autoplay;
  `=` stops and `<` restarts playback. A dot walks the sampled points, which the
  solver spaces by uniform time, so the motion is real rather than eased.
  Reduce Motion keeps the static curve. The solver gate is the union of those extractor cues, and every
  param declares an SI dimension (Pint reads a bare `pa` as a *petayear*, so a
  missing entry is a wrong answer, not a missing check). Moon/Mars gravity is a
  whole-token match (`marsh` stays Earth). See [docs/physics.md](./docs/physics.md).
- ✅ **Physics in any wording or language** (`formal_reader_enabled`, on) — a physics question no
  solver reads (another language, a wording the catalog does not hold) is written down as maths
  by a model beside the reply: its given values with units and its own words for them, the
  unknowns and the equations. The server solves it: every value must be in the question, the
  units of each equation must agree, SymPy solves, and the answer is put back. Finalize waits at
  most 4 s after the stream, a contested worked card's second reader included; a reply whose final value differs gets the server's card (in 36 measured
  disagreements the server was right every time), with a line in the reply's language and the
  card marked "not checked", unless the reply's own arithmetic works its card out: the server
  never stamps its value over a worked answer (owner's rule, 2026-11-26). On 120 translated questions, Free's replies go from 86% to 98%
  right. A card is checked (green) only when two models of different companies read the
  question alike: the setup is written by a model of another company than the reply's, it
  uses every number the question writes, place by place, takes no ordinal ("the 3rd second")
  for an amount and averages no rates by count, and the card states the server's exact value
  (owner, 2026-12-18; maths word problems too; `formal_two_reader_check_enabled`). See [docs/FORMAL_READER.md](./docs/FORMAL_READER.md).
- ✅ **Chemistry (typed verified pipeline)** — `ChemistryIntent` extraction and deterministic
  solvers, one module per topic for each, share one species model: formula, composition,
  charge, and phase. The catalog (`catalog.py`) is the one list of operations. Labelled
  templates read first; a question in its own words is read by the binder, on the law engine
  physics shares (`services/law_binding/`). The local table is all 118 elements. Verified
  work covers atom-and-charge balancing (including redox half-equations); amount conversions,
  an element's mass in a sample, average atomic mass from isotopes, and empirical and
  molecular formulas; mass, solution, and gas stoichiometry with limiting reagent, from a
  written equation or a reaction told in words ("how much water if i burn 4g of h2": the fuel's
  oxides, or the product named, balanced or declined), and its follow-ups ("what if i only had
  16g of o2"); solution
  concentration, dilution with the stock volume, mole fraction, and colligative properties;
  strong/weak acid–base pH, `Ka`/`Kb`, percent ionization, buffers after addition, titration
  regions, and a neutralization's unknown concentration; Dalton, wet gases, gas density,
  Graham's law, and Henry's law; calorimetry, `q = nΔH`, Hess, formation, and bond enthalpy, and
  two-point Clausius–Clapeyron; phase-aware
  `Kc`/`Kp`, ICE, `Ksp` from a salt's formula, and precipitation; zero/first/second-order
  kinetics and two-point Arrhenius; cell, Nernst, electrolysis mass and time, and a school
  galvanic cell; one-missing-product nuclear equations and mass defect; Beer–Lambert;
  electron configuration, oxidation state, formal charge, and single-center VSEPR
  (water 104.5°, ammonia 107°, carbon-centered HCN, and resonance counts); RDKit functional
  groups, CIP stereochemistry, and isomer class; a PubChem IUPAC name when that
  property is returned; five one-product named reactions; coordination names and
  first-row crystal-field spin and magnetic moment; calibration, gravimetric,
  standard addition, sample standard deviation, standard error, percent error,
  relative uncertainty, and chromatography Rf; IR and 1H NMR correlation ranges,
  the n+1 rule, and the molecular ion; and Michaelis–Menten. The gas laws, `Q = mcΔT`, and
  decay are physics' laws, answered in L, atm, kJ, and °C when a chemistry question asks
  them. mM, µM, nM, and kcal are read through Pint. Answers keep the precision the question
  was written in: the fewest significant figures among the measured givens (2–4), typed
  values echoed as typed. Balance, stoichiometry, VSEPR, titration, ICE, and galvanic
  answers also append a server-owned `chem_scene` the phone only draws. Complete typed
  questions return a textbook worked solution: Given / Required / named Formula / Substitution
  (with units, each conversion its own row) / Answer; a procedure (balancing, a table
  lookup, a configuration) shows its rule under Method and checks it under Working. The
  answer is one server ` ```answer ` fence tagged `notation: chemistry` so formulas and
  units are not typeset as algebra. Curved-arrow mechanisms
  and biochemical pathways stay model-only. RDKit / SymPy + PubChem still verify structures, descriptors, elements,
  and compounds. Structures use ` ```smiles ` (alias ` ```chemistry `); the server attaches
  ` ```molecule3d ` for the first two valid molecules. Chemically aware 2D layout remains
  smiles-drawer; interactive 3D renders on a native Skia canvas, with an SVG fallback for
  Expo Go or a stale native client. See [docs/chemistry.md](./docs/chemistry.md).
- ✅ **Pictures without asking** (`teaching_figures_enabled`, on) — a student need not ask to see
  a picture. A maths question that asks for none still gets the figure that helps teach it: a
  shape, solid or circle it measures, angles, points, a number line or the line it asks about,
  read beside the reply by the same figure read (told the user did not ask) and drawn from the
  question's own numbers, so a number it never wrote draws nothing. Arithmetic, algebra,
  money, statistics and "just the answer" get none. A chemistry question about one molecular
  compound ("What is ibuprofen?", "the molar mass of glucose") gets its structure: a read
  names the compound in the user's own words, PubChem gives the structure and RDKit holds it
  to one molecule worth drawing (a salt, a mixture or a one-atom molecule draws nothing).
  A physics question gets the picture it is taught from: its solve's scene, or, when the solve
  drew none or nothing solved it, the one a read beside the reply names (a scene, the
  question's vectors, the forces on one body, a bar's moments, a motion's graph), every value
  held to the question by the server, and nothing when they do not hold
  (`physics/scene_drawing/figure_read.py`, docs/physics.md#pictures). Measured on
  `app/tests/behavior/teaching_pictures_corpus.json` (`teaching_pictures_eval.py`): over four
  runs, maths 59 of 60 figures, chemistry 44 of 44 structures, no picture for any of the 108
  look-alikes. Each picture waits at most 2 s after the reply's text.
- ✅ **Geometry diagrams** — ` ```geometry` JSON fences render labeled shapes (rectangle, circle,
  triangle, trapezoid, sector, …) via native SVG (`react-native-svg`; works in Expo Go).
- ✅ **Function graphs** — ` ```graph` JSON fences plot y=f(x) from server-computed point arrays
  via native SVG.
- ✅ **Charts** — `chart` / `vega` / `vega-lite` fences render inline via a sandboxed WebView
  (Vega; needs a dev build). One contract: the chart hint shows bar, line, scatter with a
  regression best-fit layer, histogram, pie and box plot (`docs/fixtures/chart_shapes.json`, every one
  drawn in the phone's tests); the phone also reads a `series` chart and a Chart.js config. Data
  must be inline: a body it cannot draw, or one Vega draws no marks for, shows a note, the data as
  a table and the source, never a blank card. A chart of a formula is sampled by SymPy into a
  ` ```graph` (`modules/math/chart_formula.py`); the phone never evaluates one. A chart of the
  user's own numbers is not a maths turn. A bar, pie, line or histogram chart of numbers the user
  wrote (this message, or an earlier one "graph it" points back to, or a line holding the
  user's numbers in words those rules miss that the turn's read calls a graph, never on a money
  or physics turn, whose graph is a curve) is the server's
  (`modules/charts/`, `modules/chat/chart_turn.py`, `data_charts_enabled`): one fast structured
  call reads the data beside the reply, every label and value is held to the user's words (each
  number next to its own label, all on the same side; a histogram's whole list, in order), and
  the server writes the chart in one of the contract's shapes, in the place of the model's own.
  Finalize waits for it at most 2 s (`chart_wait_seconds`). A reading that adds, drops, changes
  or mis-pairs a number draws nothing. One numbering is the server's: a line or bars over a
  list with no names ("my quiz scores were 72, 78, 85, 81 and 90") has its points numbered 1 to
  n in the order written, when the read counted it too and its values are the whole list (never
  a pie, never over names or x values the user wrote). And one sum: a bar or pie category
  the user gives the rest of a total to ("I make 640 a month: food 160, phone 45, the rest to
  savings") is the total the read names, less every category (one rest; the total written in
  the message, taken by no category, not beside the rest's own category, every other number
  left a year; parts and total all amounts or all percentages; a model chart's own sum is
  never drawn); a pie the server draws leaves out the categories at 0,
  which have no slice, and draws none for a negative one. A model chart taken out with none in
  its place takes its caption with it: the last sentence of the prose line just before it,
  when that sentence names a chart (bold or italic too). A heading, list item, table row,
  quote or code line stays, and so does the first part of a caption wrapped over two lines. With the server's chart in, the model's charts of those
  kinds give way to it, so there are never two; with none, a model chart read as one series
  (a temporal axis, a Chart.js body) is held to the same check and drawn from its checked
  numbers, or taken out (on a line the read charts, once the read asks for the chart; when it
  asks none, the reply stands unjudged). One of several series is not judged and stays, as a kind the user
  names that is not one of the four (a scatter, a box plot, a line plot) is left to the model. `app/tests/behavior/chart_corpus.json` holds charts, refused readings and look-alikes.
- ✅ **HTML/CSS/JS preview** — `html` fences get a sandboxed WebView preview ("run" → modal) plus
  "open in browser" (needs a dev build; see the code-execution policy below). Run may load
  scripts/styles only from `cdn.jsdelivr.net`, `unpkg.com`, `cdnjs.cloudflare.com`, and Google
  Fonts — not open `https:`.
- ✅ **Rich blocks** — callouts only for a real `> Warning:` or a short `> Note:`
  (GitHub `[!WARNING]` / `[!NOTE]` too), key-value, comparison, step lists, and
  email/message/social "copy" cards. Each is read and copied, never edited in place
  (owner, 2026-12-28): a change is asked for in chat.
- ✅ **Fence ownership** — [fence/registry.ts](apps/mobile/lib/fence/registry.ts) marks each
  fence `model` / `server` / `legacy`. New turns: Markdown plus a small model-facing
  set (`copy` / drafts, `mermaid`, `chart`, `math`, lesson `quiz` / `array`, `steps` for
  a lesson's or a how-to's steps,
  chemistry source). Server attaches
  verified `answer` / `graph` / `geometry` and `sources`. A name the reply recommends to
  look up (a restaurant, hotel, museum, product, book, app, course, event or service) is a
  link in the normal layout, which the model marks (`[Zuni Café](check "San Francisco")`,
  `NAME_LINK_RULE`) and the server places (`chat/name_links.py`, `chat/reply_links.py`): its
  own site when a search result of the turn is on a host that names it, else a Google Maps
  search for the name and its city (the town said once: a city that starts with the name
  drops that part), else a Google search. A web address the model wrote that
  no result gave opens the name's own site from the results or keeps only its words, never a
  search; a heading, a kind of thing, a bare URL, a name's second mark and a mark inside a card
  or draft keep only their words, and maths, code and a target that is no web address are left
  as written. While a reply streams the phone draws a mark the server will link in blue, not
  yet tappable, and any other mark as its words; the server's link is tappable once the reply is
  saved. Every link a reply shows looks one way: one fixed blue whatever the accent (`theme.link`), with
  no underline; a list item's name with its description after it goes on its own line, the
  description under it (`lib/markdown/nameLines.ts`). A saved `places` card, or
  its venue list fenced as `json`, is dropped. Layout fences
  (`comparison`, `keyvalue`, `quote`, `clock`, `callout`)
  still render for history; the prompt must not choose them. A `>` quote card is
  only a citation whose last line is `— Name`. `details` / `collapse` / `summary`
  and HTML `<details>` unwrap to a bold title plus markdown. A leftover
  `calendar_proposal`, `reminder_proposal` or `settings_proposal` (chat no longer offers one)
  in an old message is stripped for display.
  Leftover `vocab_quiz` fences in old messages are stripped for display.
- ✅ **Answer photos** — an answer mainly about something worth seeing (a place,
  landmark, animal, plant, person, food, product) gets one real photo above the text,
  without "show me": the model opens the reply with a hidden ```photo query (“where is
  Ethiopia” → `Ethiopia location map`), the search starts while the text streams, and the
  finished reply carries the photo (`modules/images/answer_photo.py`). Abstract topics,
  code, math, advice and lessons get none. Each photo uses one search from the daily photo
  limit; a spent limit or a miss just leaves the answer without one. The reply waits 2 s
  for its photo; one still on its way then follows it: the reply shows a placeholder of
  the photo's size, and the photo is put on the saved reply and sent after `done` when it
  lands, up to 20 s from the reply's end (`modules/chat/late_photo.py`); none by then, and
  the placeholder goes. The same lookup words reuse a photo already found, from a shared stored copy, for
  30 days (`modules/images/photo_cache.py`): no search, no fetch and no charge. Each lookup
  logs one line with every step's milliseconds (`answer_photo_lookup`).
- ✅ **Mermaid diagrams** — inline SVG render via sandboxed WebView (dev build); source toggle +
  copy + full screen; Expo Go shows the source. Labels draw without the model's emoji, and a
  label's `>` and `<` draw as written (`lib/mermaid/displayLabels.ts`). No online-editor button
  (removed 2026-11-18). A flowchart is for a process or flow; a drawing of a thing is not one.
- ✅ **PDF attachments** — a file card; a tap opens the sandboxed PDF.js viewer (dev build)
  with share/export. The viewer requests one 192 KiB chunk at a time from the app, with no direct file
  access, and keeps canvases near the viewport. Android builds with the bounded
  picker check file size before copying and enforce the limit during the copy.
- ✅ **Deeper file retrieval** — the inline excerpt covers up to 25 pages and
  12,000 characters; asked about a numbered page, chapter, unit, section, lesson or part, it is chosen from up to
  500 pages or 900,000 characters of a PDF, or the first 200,000 characters of any other file, and the reply is told
  which pages were read. Indexing can read 500 text-layer pages and 200,000 characters
  (256 chunks by default). Only pages without usable selectable text are candidates
  for OCR. The 20-page vision budget includes a retry for transient failures when
  room remains. Excerpts retain original page numbers. Missing or capped content
  results in partial coverage when some text could be indexed. Existing indexes
  require reindexing to gain page-level coverage.
- ✅ **Office text** — DOCX paragraphs and tables in document order, XLSX cells/formula text and PPTX text/tables/speaker notes.
  No formula execution, macros, embedded chart/image understanding, or external-link loading.
- ✅ **Image edits** — owned reference bytes reach the image provider; hidden copies
  preserve edit inputs. Regeneration replaces the assistant using the original input.
- 🔜 **Collaborative cursors / shared docs** — multi-user editing not in scope for v1 personal app.

## 5. Models & routing
- ✅ **One chat model** — DeepSeek V4.1 Flash 1214 answers everyday chat, homework, code and
  photos on every plan (owner, 2026-12-28), under two aliases: `everyday-chat` (every plan's
  everyday lane, Free's maths lane) and `smart-chat` (Pro's hard and maths lanes). It thinks a
  little before an ordinary answer (`thinking_light`: first word about 1 s) and more before a
  hard one; with no thinking it told a user to walk to a car wash. Every call takes the fastest
  host under a price cap (`host_price_cap`), a STEM reply the cheapest at fp8 or better. Claude
  Haiku 5.5 (`free-chat`) is every lane's first backup, and answers everyday messages written in
  Amharic (`ROUTING.everyday_by_language`: DeepSeek took 5 to 9 s there). HY4 Flash and Qwen4 left
  chat that day; a request naming a removed model is Auto (`models/model_removal.py`). Titles,
  memory, summaries and the text read run on DeepSeek V4.1 Flash 1017. Qwen4 stays only as the
  third reader of a contested homework answer (`ROUTING.physics_setup_third`).
- ✅ **The decider** — Perplexity's Decider (`modules/chat/decision/decider_read.py`, through
  `gateways/decider_gateway.py`) answers, as probabilities, each message's subject, effort
  (none, low, high), the picture it asks to see, how it follows the turn before, whether it
  needs live facts and whether it asks for a result worked out (the worked layout); the text read beside it (`modules/chat/decision/turn_decision.py`, DeepSeek 1017
  with Haiku when it is refused) writes the search query and decides when the Decider fails.
  Maths, physics and chemistry think lightly unless the read calls them hard. Auto's lane and the thinking level come from it through catalog data
  (`ROUTING.decided`, `model_routing/decided.py`, applied in `chat/decision/decided_turn.py`): a hard
  everyday question goes to the strong lane, STEM no solver verified to the maths lane with the
  worked layout, and each model thinks at the level its catalog entry names for the effort. A
  verified solve or a money card keeps its lane. A message of several requests that the read
  calls everyday or code, one of whose plan parts is a maths, physics or chemistry solve,
  follows that part's subject (`TurnReading.solve_subject`, route `read.parts.*`): asked whole,
  "a projectile problem, a cubic, aspirin's molar mass and a reminder" read everyday.
  The word rules (`model_routing/route.py`)
  decide only when the read gives no answer in time, and each turn's trace says which
  (`decision.decided_by`). Measured on the 100-chat check-up of 2026-11-10.
- ✅ **No model choice** — nobody picks a model (owner, 2026-12-27; Settings → Models and the
  composer picker are gone). Every account is on Auto over every model its plan includes; model
  switches an account saved before are read by nothing.
- ✅ **Chat settings from natural language** — small allowlist, confirm-then-write
  (a card the user taps): tone (funny / professional / casual / soft), app language, and appearance
  (light / dark / system — applied on-device). No open settings tool.
- ✅ **Auto routing** — Auto picks a lane per message. The
  turn's read decides it: Perplexity's Decider (`modules/chat/decision/decider_read.py`), with the
  Qwen text read beside it (`modules/chat/decision/turn_decision.py`), reads the subject and the effort as
  the turn loads, and catalog data maps them to the everyday, hard or maths lane
  (`ROUTING.decided`, `modules/chat/model_routing/decided.py`). That read is two or three fast
  model calls beside the turn's prep, not none; the word rules (length, code fences, reasoning
  keywords, the subject readers) decide only when it gives no answer in time. Explicit chat
  tutoring and learning roadmaps stay on the fast lane with strict step/day and tagged-example
  contracts. Short follow-ups of a hard turn inherit that turn's tier when the rules decide.
- ✅ **Multi-provider** — a **model catalog** (`models/model_catalog.py`) defines provider, model,
  key, base URL, and pricing per entry. All chat aliases route through **OpenRouter** via LiteLLM
  (`gateways/litellm_gateway.py`). Adding a model is a catalog entry + OpenRouter slug.
- ✅ **Live latency/health** — a breaker per provider model (aliases on one model share it)
  over Redis rolling samples: every model a turn tried leaves one, blamed on the model that
  failed (partway through a reply too), with how fast its provider started. Timeouts, 5xx,
  rate limits, dropped connections, empty replies and first-reply caps count; a request the
  provider refused (4xx) does not, nor a reply a content filter withheld (its error, or an
  empty stream the provider ended at the filter, which is still billed), nor any STEM reply's
  try on the cheapest hosts,
  failed (before its text or after) or answered: it says nothing of the hosts chat uses, and a
  failure there rests those hosts instead when they are at fault; a model whose breaker is
  open or half-open always answers on its usual hosts (docs/PRODUCTION.md, "Which host
  answers"). All models, the photo lanes included, are read in one
  round trip per turn. An open model is skipped by Auto, fallbacks and the photo lane; after
  a 30 s cool-down a turn about to try it claims its one probe first, so only a turn that
  tries it uses the probe up.
- ✅ **Fast failover** — a model that shows nothing gives way to the next in its chain after
  3 s on the everyday lane, or 8 s on a paid reasoning lane; its first text or reasoning ends the wait, and the idle and wall-clock caps still
  bound the rest. Prompts past ~24k characters get a second more per 40k; a request with an
  image, and the last model in the chain, get no cap; a STEM reply's try on the cheapest
  hosts gets one even as the last model, since its usual hosts follow it (a held worked
  reply, which the phone shows only once it ends, never goes there: it takes the fastest;
  docs/PRODUCTION.md, "Which host answers"). Never once text or thinking has
  reached the phone.
- 🔜 **User-tunable routing rules** (custom per-message heuristics beyond Auto + enabled set).

## 6. Memory (remembering the user)
- ✅ **Automatic extraction** — every substantive user turn by default
  (`memory_extract_every_n_turns=1`; always on turn 1). Only unmistakable greetings and
  acknowledgements skip the memory model; natural self-descriptions and durable reply-style
  corrections are evaluated without requiring phrases such as “I am” or “remember.” Ops can
  raise N to skip intermediate LLM cost. Each pass includes
  user messages not processed by the previous pass (per-chat extract cursor), so a fact
  on turn 2 is not dropped if the chat ends there. Explicit “remember this” / “forget that”
  ("stop mentioning my job" included) and a correction ("that's wrong, I'm at Stripe now")
  still extract when N>1. No remember/forget chip or confirmation sheet.
- ✅ **Forget, reset** (`modules/memory/commands.py`) — "forget that I use React"
  deletes the fact the phrase names, never a broader one sharing a word ("builds Recall with
  React Native") or someone else's ("my sister lives in Nairobi"). "Stop mentioning my job" /
  "don't bring up my divorce again" is a forget: it **deletes** the fact the same way, its
  past-chat snippets with it (owner, 2026-12-05: memory keeps nothing the user asked it to stop
  using), and nothing new is saved from the line. Only the user's own thing, said to last,
  counts: "stop mentioning sources in your answers" asks for a style, and "Draft a reply to my
  landlord. Never mention my kids." shapes the draft; one that names nothing saved only leaves
  the thing out of the replies and cuts no earlier line off (review, #2866). A forget holds:
  the line is kept (Redis, the newest 20, 400 days; `modules/memory/forget_asks.py`, a private
  matter's line never shown to a reply), so a later memory pass does not learn the thing back
  from a passing mention (two reads call it a restatement; one the user states as news, or
  asks to keep, is saved and ends the hold), and a past-chat block tells the reply to leave it
  out. A deleted fact's past-chat snippets go, and so do the replies that name it by two of
  its whole names (`modules/memory/erase.py`). "Forget
  everything you know about me" and "stop remembering things about me" get a one-line reply
  pointing to Settings → Memory: chat changes no setting. A forget is done
  before the reply (`modules/memory/chat_command.py`: the memory model names the facts, the
  server holds each to a saved fact exactly; the user's own words when the spend cap is reached),
  and the reply says only what was removed, or that nothing saved matched. At the 150 cap nothing
  new is saved and nothing is pushed out: the Memory page and a "remember" reply say memory is full. "Never mind, forget I asked" drops the request, not a fact:
  asking states nothing to save, while "forget I said I'm vegetarian" still forgets. Sweep
  look-alikes: `sweep_corpus/memory_controls.json`, `memory_recall.json`.
- ✅ **Extraction hygiene** — only what the user's own lines state or clearly show (the
  projects they build, the stack they build with, their job, goals, routines, recurring
  interests); never assistant restatements. Transcript is the **user line only**, capped ~4k
  (head+tail); attachment OCR / untrusted blocks stripped before extract; memory wrapped as
  first-party notes (fence kept); account email injected only for email/draft/inbox intents.
  A single task is not a fact about the user, held in code (`modules/memory/task_lines.py`):
  lines that only ask for work and say nothing of the user ("solve x^2 - 5x + 6 = 0", "write
  an HTML page with a button") keep none of the model's facts, and a fact repeating the
  numbers a request hands over ("chart my test scores: math 85, chemistry 72 …") is dropped
  unless a clause says them of the user. Reply preferences and "remember …" are kept.
  Each new fact's own sentence is read twice more (`modules/memory/lasting_facts.py`): one
  both reads call passing (a mood, a want of the moment, a line said to joke, insult, dare or
  provoke: "I want to bust a nut", 2026-12-06) is not saved, while ongoing work, study, a
  course, a project or a job search lasts; one both call sexual is held to Include sensitive
  topics like any private fact; one both call about the app rather than the user's life ("User's
  account/username is Bini", who set the app up, what they think of the assistant; 2026-12-13)
  is not saved, and the gentle recheck mutes it. A read that fails or disagrees keeps the fact.
  A memory job that finds the per-user write lock busy waits its turn in the delayed queue
  (15 s doubling to 5 min, about two hours) rather than being dropped after three tries; past
  that the chat's cursor still holds the lines for its next pass.
- ✅ **Extraction reliability (2026-09)** — name, job, employer, school, city, home country and
  languages are `normal` sensitivity (the `identity` label means gender identity, immigration
  status or disability), and a dating-app project is not a relationship fact. A failed model
  pass keeps the chat's extract cursor and retries on the next turn (3 tries, then moves on);
  a small-talk-only batch moves the cursor so it cannot hide later lines; failures log
  `memory_extract_model_failed`.
- ✅ **Memory documents (Claude-style)** — each fact has a `topic` that files it into a page:
  **You** (Profile, Preferences) and **Topics** (Interests, Tech stack, Schedule, Recent work,
  Goals, Side projects, Other), a fixed list. There is no page per subject (owner,
  2026-11-28: a "Lake Tana" page, one fact each); a named project is a fact in Side projects
  or Recent work. A fact filed under an old area (`area:<slug>`) shows under Other until
  `python -m app.modules.memory.recheck --apply` files it (`modules/memory/refile.py`). Facts
  stay atomic rows; `type` follows the topic and still drives prompt priority.
- ✅ **Reads your recent chats once** — the first time the Memory screen opens, a
  `memory_history_scan` job reads the user lines of the 40 most recent non-quiz chats and
  records `users.memory_history_scanned_at`; the screen shows "Updating memory…"
  until it finishes. Chats are read newest first and a pass only adds facts memory is
  missing, so an old line never overrules a newer fact. Lines written before the user's last
  hand edit (`users.memory_edited_at`: a delete, edit, clear, or a "forget …" or
  plain-words edit that changed saved facts) are skipped, so a deleted fact cannot come back.
  So are lines written before memory was last turned on (`users.memory_on_since`): what was said with it off is not learned.
  A chat the model or database could not read is retried on a later pass (30 minutes apart,
  3 passes at most); the chats already read are skipped.
- ✅ **Facts about now fade** — a recent-work, schedule, goals or side-projects fact no message
  of the user's has said again for 60 to 180 days stops being read or listed and no longer
  counts toward the 150 (`memory/fading.py`; owner, 2026-12-11). Who the user is, and a fact
  they asked to keep, never fade; a forget still reaches a faded fact, and said again it is
  saved afresh.
- ✅ **Plain-words edits (API only)** — `POST /memories/instruct` ("You can disagree with me
  more") turns words into fact edits (saved like "remember this") and replies in a sentence,
  30 an hour per user. The phone has no box for it any more: a page is edited whole (its ⋯
  menu's Edit).
- ✅ **Typed memories** — `profile` · `preference` · `project` · `fact` · `focus` (grouping
  categories, not a 20-type taxonomy). Each row is one atomic fact (the old one-paragraph-per-type
  unique constraint is gone). Cap **150 active** facts per user; at the cap a new fact is not saved.
- ✅ **Quality controls** — confidence threshold, de-duplication / pair-merge (newer fact
  wins), score-and-pack packing (never mid-fact prefix cut), identity core (the name and reply
  preferences). An add matches by exact text only.
- ✅ **Prompt injection** — a store of up to `memory_whole_store_max_facts` (15) facts that fits
  `memory_inject_max_chars` (1500) is **read whole** on every scope but work, cached per memory
  generation, no query embed: a question needs no word or vector in common with the fact it
  needs ("any gift ideas for my family?" gets the son and the sister's wedding, live QA
  2026-11-22), and the reply's model decides what bears on it. A larger store: identity core
  always; remaining facts packed by cosine + importance + recency until
  `memory_inject_max_chars`. Similarity bar `memory_min_similarity` (0.28, measured by
  `app/tests/behavior/memory_recall_eval.py --large`); a fact with no vector needs a word in
  common with the question. Scopes (`get_memory_block(scope=…)`): by query; with the profile
  page (career, "what's my job?"); everything (a line that asks what Raylem knows about the
  user, in any words: the phrase rule, or the Decider's self read beside the turn's read,
  `modules/chat/decision/self_read.py`; every fact, private ones included, up to
  `memory_self_max_chars` (12000), with the past-chat snippets about them); **work** (programming and "my app / my backend" turns: the tech-stack page and
  what the user builds, no query embed); **ambient** (any other turn but a greeting or
  homework, "what job do i do again": a small store whole, of a large one the profile page,
  no query embed). An embed timeout
  injects the identity core plus word matches, uncached, and warms the key the turn read.
  Each fact line carries "(said YYYY-MM)" and "unconfirmed" under 0.6 confidence. A failed
  read is reported (`MemoryLoadReport`), never cached, and the reply says memory couldn't
  load instead of "I don't have that saved"; memory off gets one line on every turn (never
  "nothing is saved", never "I'll remember"), saving paused / no earlier chat found one line
  on the turns they bear on (`modules/chat/prompt/prompt_memory.py`). A
  health / legal / finance / relationship fact is marked **private** on its line, and the
  saved-memory preamble says it is used only where the question bears on it. A store read
  whole carries it; a larger store's query block still strips it on casual turns (stored
  `sensitivity` first, regex defense-in-depth) and injects it only when the ask is in-domain.
  Life-domain advice ("what should I eat", "I need dinner", "plan a workout")
  injects **memory only**. Ordinary need/plan phrasing
  counts, not just "recommend" / "what should I".
- ✅ **Semantic recall** — when `semantic_memory_enabled` (default on), the user's latest message
  is embedded and the top matching memories are selected (cosine similarity on stored embeddings;
  falls back to scored packing when embeddings are missing).
- ✅ **Memory screen** — `GET /memories/documents`: each page its own card, its name only
  (You pages, then Topics), no composer. A page is its title, last updated and its facts; its
  ⋯ menu has **Edit** (every fact a field with a remove button, Cancel and Save, which writes
  only what changed) and **Clear <page>** (`DELETE /memories/documents/{topic}`). No per-fact
  menu, Mute, Unmute or "From" line: the page lists only the facts Raylem uses, and a page
  with none in use is not listed (owner, 2026-12-05). `GET /memories/documents` and
  `GET /memories` return only active facts; a muted fact is the server's own state (recheck's
  verdict) and is on no list. `PATCH /memories/{id}` updates a fact's
  text only (a body naming `status` is refused, 422); `DELETE /memories/{id}` deletes one fact
  with the versions it superseded; `DELETE /memories` clears all, Clear <page> deletes every
  fact the page files, and account deletion every fact, muted ones included; the export
  holds every fact. A delete or clear also purges the past-chat snippets that repeat it, so
  chat-history recall cannot bring a deleted fact back.
- ✅ **Memory toggle** — off means no personal recall: no new learning, no saved facts in
  replies, no chat-history retrieval or indexing, no instant profile answers (saved facts
  remain until deleted). **Include sensitive topics**, off for every account (owner, 2026-11-30): off, health, money, legal and similar facts are neither saved nor used, those saved while it was on included, unless the user asked Raylem to remember one. **Delete and turn off** is one
  API.
- 🔜 **Temporary Chat** — a thread that does not extract or inject long-term memory. Deferred;
  do not implement until this line is promoted.
- ✅ **Memory management reliability** — account and navigation
  changes invalidate old dialogs, reads, and feedback; independent section edits compose,
  and pending writes remain exclusive across screen visits. Failed refreshes retain saved
  rows with Retry. Manual changes clear stale embeddings and invalidate derived caches;
  delayed background writes cannot overwrite changed/deleted sections and recheck the
  learning toggle before saving.
- ✅ **Structured profile fields** — name, age, country, and job are discrete account fields
  (editable in Settings → Profile) and injected into the chat system profile block.
- ✅ **Attachment RAG** — retrieve indexed excerpts within the current chat.
  The first turn uses a text-layer excerpt. If that excerpt reveals scanned pages,
  the saved turn allows up to six seconds for the index job before retrieval.
  Unreadable files and partial coverage are reported from server results. The phone
  pauses polling on timeout and rechecks unresolved files on reconnect or reopen.
  Indexing is gated by `attachment_rag_enabled` (default on).
  Reusing a retained Library file in another chat schedules a separate index job;
  late jobs recheck ownership, verification, and the current chat before replacing chunks.
- ✅ **Chat-history semantic RAG** — background `message_index` embeds past turns into
  `message_chunks` (pgvector). Turn start retrieves a small top-k, excluding the recent
  window. Golden Rule 3 still holds — never the full transcript. First index also
  backfills the user's recent 40 messages so older chats are searchable after one turn.
  Each snippet is dated in the user's time zone ("today 21:05", "yesterday", a date), and the
  nearest two from today keep a seat among them, so "what did we do earlier today?" finds
  today's chat.

## 7. Context management & performance
- ✅ **Token-budget window** — recent turns are kept verbatim up to a token budget
  (`context_token_budget`, with a hard message cap), never the whole transcript.
- ✅ **History compression** — turns that fall outside the token budget are folded into a rolling
  per-chat **summary** (batched, runs on the durable job queue), so long chats keep context
  without bloating the prompt. The reply is told how many of the chat's first messages the
  summary stands for, so the start of the chat ("what was the first question I asked?") is
  read from it, not from the first message it can see; a picture counts as shown in the
  summary only where its fence was saved (`[shown: a graph]`), never because a reply said so.
- ✅ **Memory caching** — the assembled memory block is cached in Redis per user (with
  invalidation on new/deleted memories) instead of rebuilt every turn.
- ✅ **Provider context caching** — OpenRouter/provider prompt-prefix caching when the upstream
  model supports it (transparent to the app).
- ✅ **Snappy delivery** — async backend, streaming, virtualized message list; DB connection is
  released during the model stream.
- ✅ **Parallelized pre-stream reads** — memory, todos, recent titles, and attachment
  RAG gather on separate short-lived sessions so the prompt path stays concurrent without
  sharing one `AsyncSession`.
- ✅ **Slim casual turns** — coaching / chit-chat uses a compact format + math-safety hint (not
  the full visualization/math-solver pack), keeps bounded personal memory and semantic history
  available for continuity, and skips web/math/chem prefetch unless the turn is rich or actually
  needs search, math or chemistry. Exact greetings and
  acknowledgements stay on the zero-retrieval fast path; “good morning!” or “how are you?”
  (an opener that asks for nothing) gets the compact format and no photo offer, while
  “good morning, what's the capital of Peru?” is answered in full.
- ✅ **Prompt token budgeting UI** — Settings → Account → Usage (Free only) shows how much of
  today's limit is left. The composer
  shows a local draft estimate when the text is large enough to matter.
- 🔜 Response caching.

## 8. Titles / topics
- ✅ **Auto title** — a concise title is generated after the first exchange (cheap model).
  A chat that opened with small talk ("hi"), or with a request that names no subject yet in
  any language ("Ayúdame con mi tarea"), is titled Greeting, and a photo or file with a vague
  caption Photo or File; its first later turn with a subject names it again (up to three
  later turns ask; one Redis note, no extra model call for a named chat); a rename always wins
  (`modules/chat/title_placeholder.py`). The model reads both ends of a long message (the
  question often follows a paste) and never a file's storage path; a name in another
  script than the user's own words (a caption's, not its file's; one in the app's language,
  or for only maths or a photo, is kept), a bare result or a sentence is refused, and the user's own words name the chat (`modules/chat/title_quality.py`). A message that is only maths, when the model only copied it or its title is refused, is named by the server in the app's language ("Solving 3x = 3"), never by a copy of it or its LaTeX (`modules/chat/title_maths.py`).
- ✅ **Backfill** — missing titles are generated when a chat is opened.
- ✅ **Manual rename** — overrides the generated title.

## 9. Quotas & usage
- ✅ **Daily messages** — what each plan offers: Free **10** chat messages a day, Pro
  **unlimited** (`DAILY_MESSAGE_LIMIT` / `_PRO`, None for no cap; Pro has no Usage row in
  Settings, owner 2026-12-06). A turn takes one before its reply (counted on Pro too) and gets it
  back when no reply is saved; an account deleted and made again keeps the day's.
- ✅ **Free counts only messages** (owner, 2026-11-24) — Free's photo and document uploads,
  web searches and photo lookups have no daily count (`FOLLOW_MESSAGES`): an upload is
  allowed while a message is left and uses none (with none left: the chat's own line,
  "You've used today's free messages. Upgrade, or come back after …", said in the thread with Upgrade and the
  time they come back, never a banner or an automatic plans sheet; owner, 2026-12-14).
  The explanation stays visible with a draft in an empty chat. An ambiguous token-or-message
  refusal keeps the last reported message count and says the daily limit was reached.
  A turn's search or lookup is covered by its message (one
  search a turn, Tavily first, DuckDuckGo only when Tavily fails). AI images stay 3 a day.
- ✅ **Pro's limits** (owner, 2026-11-24) — unlimited messages behind the 15M-token guard;
  web searches **40** a day, then none (no DuckDuckGo; the reply says they reset
  tomorrow); AI images **30**; photo lookups **30**; documents **100**; voice input
  **100**; scanned PDFs OCR'd **100** (each copy a Library resend makes counts); photo
  uploads follow messages (no count); Listen has no count, each clip charged to the
  day's tokens by its text's tokens (about four characters each).
- ✅ **What a message covers** — a photo-lookup turn takes its chat message like any turn
  (given back if the lookup fails); a turn whose search reached a provider, or that sends
  a PDF that may be OCR'd, keeps its message even when stopped before the reply; the
  read's search and the reply's own call share the turn's one search, and the money card's
  rate lookups search beside it on its reservation (each answer kept for every user); a profile photo or a picture's reference
  photo needs no message left (presign `purpose`).
- ✅ **Upload size and Library total** — every upload, photo or document, is held to
  10 MB at presign, on the API's own upload and on the stored R2 object, and to the
  plan's Library total (400 MB / 4 GB) at presign; an account's presigns run one at a
  time, so uploads racing the total cannot pass it together.
- ✅ **Daily token limit** — a cost guardrail behind the messages, enforced in Redis with atomic
  **reserve → adjust → refund** (can't be bypassed by parallel requests): 400k / 15M a day
  (`DAILY_TOKEN_LIMIT` / `_PRO`), well above what the plan's messages use.
- ✅ **Plan-aware enforcement** — every cap reads the plan through
  `modules/billing/entitlements.py` (`allowance`, `can_use`); each number is a
  `core/config.py` setting with a `_pro` variant.
- ✅ **Usage meter** — today's messages left ("8 of 10 messages left today"), on the Usage page Settings → Account opens (Free only); the chat's banner says it short near the end ("3 messages left" and Upgrade).
- ✅ **Real token accounting** — uses the provider's reported usage when available.
- ✅ **Pro** — higher daily limits when entitled; see [§12 Monetization](#12-monetization).

## 10. Settings & profile
- ✅ **Account settings** — the avatar at the top of Settings opens **Profile**: a centered
  avatar with a pencil badge opens the name and photo editor (a camera badge picks and
  previews a photo; Save persists both). Profile also holds age / country / job and
  use current location. Age is picked on a wheel from 13 to 120
  (`ui/pickers/NumberWheelDialog.tsx`). Country is picked from a searchable list in the app's language, the
  phone's own country first (`features/account/model/countries.ts`; the account keeps the English name). There is no username. Settings → Account shows the email (with how
  you sign in under it), the plan (free opens the upgrade sheet, which also restores a
  purchase; Pro manages the subscription in the store) and, on Free, today's usage. Age shows
  13+, the app's minimum age, until the user enters their own (nothing is saved for it: the
  server reads no age then). Persisted on
  `users` and injected into the chat system prompt (see [§6](#6-memory-remembering-the-user)).
- ✅ **Settings chrome** — Account / App preferences / Assistant / Notifications & Connected apps /
  Data & privacy / Help & about / Sign out. Every page builds from one kit in
  `features/account/components/settingsUi.tsx` (`SettingsPage`, `SettingsGroup`, link /
  value / switch / menu rows, `useSettingsAction` for confirm + busy + error) over the
  app's `ListRow` / `ListGroup`. Rows that open a page show a chevron. Groups carry
  sentence-case headings; current values sit beneath row titles; overview explanations
  stay in accessibility hints. Nested screens omit row icons except connected-app marks.
  Choice rows (appearance, accent, language, style, tone, voice, reminder lead)
  open a floating popup — they do **not** expand inside the gray card.
- ✅ **App preferences** (was Experience) — Appearance (System / Light / Dark), Accent color (six), Language and
  Haptic feedback (off silences every `lib/haptics` call), all on the Settings page itself. Appearance,
  accent and haptics are saved on the device. The Voice row opens its list of voices there too.
- ✅ **Response preferences** (was Personalization) — tone labels, emoji frequency, Show suggested questions and Custom instructions (was Instructions for Raylem). Stored tone ids stay
  `soft` / `casual` / `professional` / `funny`. Emoji (`users.emoji_use`: `off` /
  `some` / `more`, a new account starts at `more`, "More", and the tone at `casual`,
  the owner's defaults, migrations 0130 and 0158) is the emoji rule in the prompt
  (`modules/chat/response_tone.emoji_hint`): a few lead headings and list labels, never in
  numbers, maths, code, cards, a worked solution, a draft or a painful reply; no tone
  speaks about emoji. Beside the message, when one of the last two replies ended a sentence
  on an emoji, one line names it and asks for a different one or none
  (`modules/chat/emoji_repeat.repeat_notes`; not with Emoji off, in a lesson or on a school
  question, and dropped once the read makes the turn one, `drop_on_school_turn`); the reply
  is never cut for repeating one (owner, 2026-12-05). The finalize pass `emoji_use` (`modules/chat/emoji_placement.py`)
  keeps it whatever the model wrote: at A few an emoji moves to the front of its label
  and any in a sentence goes; at None they all go unless the user wrote one. A reply made only of emoji keeps them at any setting. There is no response-length setting:
  each message sets its own ("briefly", "in detail"), and how hard a turn thinks is
  automatic (`modules/chat/model_routing/thinking.py`): the turn's live read says whether the
  answer must be reasoned out first (`think`), the word rules decide when it gives no answer
  in time, and a disputed answer, or a regenerate of a hard or school-science question,
  thinks one level more (an everyday regenerate runs quick, below). An ordinary question gets
  light thinking; live talk's everyday turns (its maths, physics and chemistry keep it), a reply cut off and a long worksheet get none.
  On Auto a regenerate of a hard question, or of a maths, physics or chemistry one, runs at its escalate level
  (`model_routing/thinking.escalation_model`; MODEL-02, owner, 2026-11-13). Since the owner's
  2026-12-14 call that holds only there, or for a line a server path claimed (a verified or
  unverified solve, a worked layout, a money card), whatever the read says: any other
  regenerate (the read calls it neither hard nor maths, physics or chemistry; with no read in
  time, the claims alone decide) runs on Claude Haiku 5.5 with thinking off, `ROUTING.regenerate_everyday`, on every plan, its first word in about a second
  and a half (24.8 s on DeepSeek before); failing, or the writer of the reply
  being redone (it would be the same call again), the escalation stands
  (`chat/decision/regenerate_pace.py`, `choice.resolve_regenerate_quick`). A
  model the request names keeps the regenerate. The old `users.response_style` column is
  dropped (migration `0134`).
- ✅ **Voice** — one voice, for Listen and live talk alike; what you pick is what you hear.
  It lists only the voices of the engine that reads replies in the app's language (Kokoro's for
  en/es/fr/hi/pt, Gemini's eight for ru/tr/am: `models/voice_catalog.py`, the phone's
  `features/speech/model/voices.ts`, both held to `docs/fixtures/reply_voices.json`); never
  picked, it is the list's first voice (Heart in English, Kore in Russian). The live talk voice
  (`users.tts_voice`, gpt-realtime's voices) went with the realtime model (migration `0150`,
  which also clears a saved tts-1 voice). Two swaps remain, each to the voice of the same
  gender: a reply in another language than the app's plays in that language's voice, and a
  clip Kokoro fails twice is played by Gemini (the rest of that reading stays on Gemini). There
  is no speed setting, and no switch for the phone's own voice (owner, 2026-12-26): it reads
  by itself with no connection and once the day's natural voice is used up. Free hears only the
  phone's own, so its row says Pro, not a voice's name. A voice picked says "Hi, I'm {Name}." in the app's language,
  through the engine that will speak it (`POST /speech/voice-preview`,
  `modules/speech/voice_preview.py`), never a fallback in another voice. Each clip is made once
  per voice and language and kept in Redis for 30 days. A preview takes no Listen tokens, only
  the speech rate limit.
- ✅ **Memory** — on/off, Manage saved memories, clear all (`DELETE /memories`).
- ✅ **Notifications** — one switch per kind and none over them (owner, 2026-12-24): to-do
  reminders, with their lead time under it while on, When an answer is ready, and Suggestions
  to resume a chat (the engagement pushes below). Without the phone's permission all show off,
  and turning one on turns on that one only, then asks for it
  (`users.push_*_enabled`; the scheduler skips a kind that is off, and to-do reminders
  off also stops the on-device ones). Quiet hours. No email reminders: push
  took their place (2026-11-28).
- ✅ **Models** — Auto and model toggles. Developer diagnostics are omitted from this screen.
- ✅ **Data controls** — Web search and Image search, two switches (`users.web_search_enabled`,
  `users.image_search_enabled`, split 2026-12-06, migration 0146; each narrows its own server
  switch for the user's turns, `account.settings_for_user`), Use my location, archived chats,
  archive all, delete all chats (Library stays), export, delete account.
- ✅ **Security** — session list + revoke + sign out of all devices. Removing a device stops its
  access token at once (the session id is revoked), not when the token expires. No MFA.
- ✅ **Help & about** — Contact support, the one way to reach help (an email with version,
  plan and locale; only when `EXPO_PUBLIC_SUPPORT_EMAIL` is set),
  Privacy, Terms, Open-source licenses (`lib/licenses.generated.json`, rebuilt by
  `pnpm oss-licenses`; a test fails when it is stale) and the version. No fake Help Center URL.
- ✅ **Sidebar controls** — search uses a translucent white surface and border; the
  user's profile photo or initials open Settings beside New chat.
- ✅ **Sign out** — asks first.
- ✅ **Data export** — exports profile and settings, chats and their messages, every memory row,
  todos, attachments, daily usage, push devices (no token) and
  product events as JSON via the native share sheet (`GET /auth/me/export`). Shows a progress
  screen while the archive builds.
- ✅ **Account deletion** — permanently deletes the account and all its data (`DELETE /auth/me`
  with `{"confirm": "delete"}`, which the confirm dialog sends; a bearer token alone is refused
  400 `confirm_required`), then signs out. The rows go in the request; the worker's `storage_sweep` then deletes the
  stored files (every object under the account's prefix) and every Redis key that names
  the user.
- ✅ **Language / i18n** — `react-i18next` with English, Spanish, French, Amharic, Hindi, Portuguese, Russian, and Turkish (German and Italian were removed 2026-11-20; their users moved to English). Before sign-in the app is in the phone's first language it has (`lib/i18n/deviceLanguage.ts`, English otherwise); the sign-in sends that language and a new account starts in it, while an existing account keeps its own (the cached one before the first frame, then the profile's). Permission prompts are translated too (`app.json` `locales`, `apps/mobile/native-locales/<lang>.json`).
- ✅ **Store rating** — the phone's own star prompt (`features/rating/model/storeRating.ts`,
  `expo-store-review`; owner, 2026-12-27), never a sheet of ours: Apple refuses those (5.6.1).
  Asked only on New chat after a good reply (or a thumbs-up), once the user has had 10 replies over
  3 different days, never while typing, after a failed or disliked reply, or twice in 122 days.
- ✅ **Dark / light theme** — screens use `useTheme()` with system or manual appearance in
  Settings → Appearance.
- ✅ **Permission prompts** — notifications once, over Home, after the first sign-in on an install
  (owner, 2026-12-27; the phone's own prompt, after the name page and the first tour for a new
  account, `useSignUpNotificationAsk`); location, the microphone and the camera only when the user
  does something that needs them.
- ✅ **Local todo reminders** — on a device the server holds no push token for, on-device
  notifications (via `expo-notifications`; requires a dev build for full native support),
  scheduled exactly at each to-do's `notify_at`, and written again when the app's language, the
  phone's 12/24-hour clock or its zone changes. Never both: a device with a token gets push only.
- ✅ **Remote push (MVP)** — Expo push tokens registered with the backend; todo-due
  notifications (requires dev build + EAS project ID). One instant for every channel: the server
  works out when a reminder goes out (`services/time/reminder_timing.reminder_at`: the user's lead time,
  when due if its due time was set inside that window (`todo_items.due_set_at`, which no other
  edit moves), moved to the end of quiet hours on the user's clock) and sends it on every to-do it
  returns as `notify_at`; push sends at it, and a late cycle still waits out quiet hours.
  The clock is the phone's: it reports its zone the moment it changes (the OS's clock event, each
  return to the foreground). The badge, Home and the editor's Remind at show `notify_at`; for a
  due time the editor has not saved, it asks `GET /todos/reminder-preview`. The phone works out none.
- ✅ **Engagement pushes** (owner, 2026-11-28; replaced the to-do reminder email) — four kinds,
  built from what the server already keeps, no model call (`modules/notifications/engagement*.py`,
  `background/engagement_push_scheduler.py`). **Your answer is ready**: a reply (or a picture)
  that saved after the phone's stream had gone and that nobody read since, a minute later, with
  no words from the chat ("Open Raylem to read it."): a lock screen shows a push's text, and
  neither the phone's settings nor a check of free text keeps a private question off it
  (owner, 2026-12-20), at any hour but quiet hours and whatever else went out that day
  (owner, 2026-12-19). **Pick up where you left off** (no turn for 2 days, the last chat's title), **Want
  to know more?** (4 days, the last reply's first follow-up question; tapping opens the chat with
  it in the composer, unsent) and **Keep learning** (3 days, a lesson in progress: "Ready for
  lesson N+1 of X?", memory on only). Nudges: one a day, two a week, only 10:00–20:00 on the
  user's clock and never in quiet hours; the most relevant nudge (lesson, then follow-up, then
  last chat) and never the chat the last one opened, but for a follow-up question after a pick-up
  there (owner, 2026-11-30); three in a row with no turn stop them until
  the next turn. A nudge's sensitive follow-up question, chat title or subject gets the kind's
  plain line, and so does any outside English (the check reads English words only). Every app
  language; Settings → Notifications → When an answer is ready (`push_answers_enabled`) and
  Suggestions to resume a chat (`push_suggestions_enabled`, stored in `push_engagement_enabled`,
  migration `0153`); its own Android channel; kill switch `engagement_push_enabled`. Welcome, Pro receipt and the
  new-password emails (a code, or the note that no account uses the address) are the only emails.
- ✅ **Reminder delivery limits** — reminder pushes go `priority: high` with a `ttl`
  (`push_reminder_ttl_seconds`, 4 h: a phone off longer never shows it late). A push Expo may
  have accepted (a read timeout, an unreadable answer) is held 15 min, not resent next minute;
  a 429 waits its Retry-After and a 5xx backs off; a request Expo refuses as a whole (a 400) is
  split in halves so one bad token holds back only itself. The push cycle sends while due
  reminders remain for `reminder_cycle_budget_seconds` (no fixed page cap), but each account
  gets at most `REMINDERS_PER_ACCOUNT_PER_CYCLE` (20) per cycle, counted only for
  sends tried (a held reminder takes no share); the rest go next cycle, so one account's
  backlog never delays everyone else's (`modules/todos/limits.py`). An account keeps at most
  `OPEN_TODOS_MAX` (1,000) open to-dos: one more, or reopening a done one, is refused 409
  `todo_limit`, and the phone says so in the user's language; receipts are polled
  in batches for `push_receipt_poll_budget_seconds`. An account keeps at most
  `push_tokens_max_per_user` (10) device tokens, newest first; registration is one
  `INSERT … ON CONFLICT`, so two registrations at once no longer fail one.

## 11. Navigation & UX
- ✅ **Drawer** — custom slide-in: the word "Raylem" and New chat at the top; To-do and Library
  in the chat titles' weight; chat history; at the bottom the account with a Free badge (none on Pro)
  (Free opens the plans page, Pro opens Settings) and a Settings button.
  A cold start shows the chats the account had last time while the list is read again.
- ✅ **Opening a chat** — the last page shows at once (kept after every finished turn) and Send
  works on it: a message sent before the server's page lands shows at once and goes out once
  that page is in (at most 4 s later), so it shows once, below the page. Stopped or left before
  then, it goes back to the composer unsent (New Chat's if the chat was deleted elsewhere). A page
  that lands after the 4 s is merged once nothing of the message that went first is left on screen
  (it was refused), else the chat is read again when that turn is over. A chat reopened within
  20 s of this phone keeping its page is not read again, unless the app went to the background
  since or the drawer's last read of the chat list (its first open, an open past its 20 s stale
  window or after this phone changed a chat, a return from the background while the chat screen
  is in view, or a pull) shows
  the chat changed; rows the server's page left unchanged are not redrawn.
- ✅ **Long chats** — Pages hold 40 messages. The app keeps up to eight pages of saved
  history on screen, with earlier and newer pages available at either end. The window is
  never trimmed past a message the server doesn't hold yet (a reply streaming, a picture being
  made, a send waiting for its save), so "Load earlier" waits, showing "Loading earlier…", while
  an earlier page would take the thread past eight pages. The wait ends once the rows are saved
  and the window trimmed, or after 12 s without progress while nothing streams or draws. The
  page loads only if "Load earlier" is still on screen. Otherwise the button returns for a new
  tap. A row that timed out does not hold up that tap (`features/chat/model/olderPageHold.ts`).
- ✅ **Chat screen** — single-purpose composer, top-right `＋` (new) and `⋯` (Share / Rename /
  Pin / Delete).
- ✅ **States** — login, loading, empty chat ("How can I help?"), empty memory, drawer offline/retry.
- ✅ **First open** — straight on sign-in: no welcome screen or feature slides before it
  (owner, 2026-12-29).
- ✅ **First tour** — once for an account, right after it is made (its AI notice agreed within a
  day, no chat yet): three scenes the app plays itself, Scan a problem, Use the calculator, Ask
  anything (owner, 2026-12-29: real, titles only). Each works the app's own parts on a phone-size
  page: the message box, the scanner over a photo (no camera permission), the + menu, the
  calculator, whose answer row works the sum out, and the chat's reply streaming what Raylem really
  answered, recorded in each language, so it costs no message. Skip, Next; Reduce Motion and a
  screen reader get each scene's end. `features/tour/`, mounted once as `FirstTour`.
- ✅ **AI data consent** — agreed by signing in: the sign-in page says under its buttons 
  "By continuing, you agree that AI services like OpenAI and Anthropic answer your chats, and to the Terms and Privacy Policy." with the Terms and Privacy links in it (owner approved naming the services
  there, 2026-11-27, and this short line, 2026-12-07; App Store 5.1.2(i)), and every
  Google, Apple and dev sign-in sends `ai_data_consent: true`, so the server stores
  `users.ai_data_consent_at` with the sign-in and a new account opens the chat. An account
  without it (from before this, or signed in by a client that sends no flag) sees one
  sentence (outside AI and search services such as OpenAI and Anthropic through OpenRouter)
  with a privacy-policy link, which lists every service (owner, 2026-11-25: nothing to read
  through); Agree
  stores it (`PATCH /auth/me` `ai_data_consent`), Not now signs out to the sign-in page.
  Every signed-in screen waits on it (the root layout's
  `features/auth/components/AiConsentRedirect.tsx` sends it to `app/consent.tsx`); the web
  client keeps its own consent screen after sign-in. The server holds the same line (`core/consent.py`): a
  chat turn (WebSocket and SSE), speech (transcribe, read aloud, a live talk call or turn) and a
  scan read-back are refused with `consent_required` (an error frame with
  `user_message_saved: false`, or HTTP 403) until the account agrees, and the phone answers it
  with the consent screen (any feature hands it on with `notifyConsentRequired()`,
  `lib/api/consentRefusal.ts`). There is no withdraw row (owner, 2026-11-25, as other AI apps
  have none); deleting the account stops it. Image generation, attachment uploads and
  memory instructions are not gated yet.
- ✅ **Polish** — light haptic taps on key actions (Android via the built-in API) + chip fade-in
  animation.
- ✅ **iOS haptics** — `expo-haptics` on real devices (graceful no-op on Android / Expo Go).
- ✅ **Screen transitions** — shared stack presets: iOS-native push + back gestures on nested
  stacks, fade for sign-in, fade-from-bottom for drawer utility screens (memory, todos).
- ✅ **Shared Button / type / space / motion tokens** — primary CTAs via `ui/controls/Button.tsx`;
  `lib/theme/type.ts`, `lib/theme/space.ts`, `lib/theme/motion.ts`; lint holds every style outside the domain graphics to them.
- ✅ **Full typography/spacing ownership on screens** — `app/*` screens and settings
  chrome use `Type` / `Space` for body, caption, label, title, and display roles.
  Compact chip/pill controls stay specialized (not the shared Button). Login
  wordmark and 11px stat chips keep their one-off sizes.

**UX decisions from the 2026-09 frontend audit (do not relitigate):**
- Nobody chooses a model: no Models page and no composer picker.
- User-message copy stays **long-press only** (with a "Long press to copy"
  accessibility hint); no visible copy button on user bubbles.
- Schedule secondary meta uses the shared `Type.caption` token — no new
  pill component.

## 12. Monetization
- ✅ **Two plans** — `users.plan` is `free` | `pro` (the display name "Pro" lives in i18n
  only, `plans.*`; one paid plan since 2026-11-24, migration `0135` moved the dev accounts on
  the retired `plus` to `pro`). Free: every model in the free pool, 10 messages a day (its
  uploads, searches and lookups part of them), 3 AI images a day, no voice input, no
  natural Listen voice, no live talk. Pro: every model, unlimited messages, voice input and
  Listen, 30 images a day and 60 live talk minutes a billing month (a trial: 10 minutes; numbers:
  §9). Pro is billed monthly or yearly, with a 3-day free trial set up in the stores; the
  server keeps only when the current paid period started and whether it is a trial
  (`users.plan_period_started_at`, `plan_trial`, from RevenueCat), for live talk's months. Prices live in the stores; the app shows the offering's
  localized price. One place decides: `modules/billing/entitlements.py`.
- ✅ **Subscriptions (RevenueCat)** — mobile purchase flow via lazy-loaded `react-native-purchases`
  (dev/production builds only; skipped in Expo Go). One entitlement (`recall_pro`) that the monthly
  and the yearly product both grant; the offering's standard `$rc_monthly` / `$rc_annual`
  packages. Restore purchases supported. Settings → Manage subscription (Pro) opens RevenueCat's
  Customer Center (`react-native-purchases-ui`), else the store's subscriptions page.
  RevenueCat is configured once per signed-in user (an account switch is a `logIn`).
- ✅ **Backend entitlement** — every event that can change access re-reads the subscriber
  over REST (EXPIRATION, refunds, TEMPORARY_ENTITLEMENT_GRANT, REFUND_REVERSED included); a
  TRANSFER moves the plan to `transferred_to` and drops it from `transferred_from`;
  BILLING_ISSUE, SUBSCRIPTION_PAUSED and auto-renew-off CANCELLATION keep access until
  EXPIRATION. Redis `SET NX` claim; missing `event_id` hashes the canonical payload;
  done-marker after success. `POST /auth/me/sync-subscription`; an hourly reconcile re-checks
  every paid row. The phone's plans page shows the plan's benefits in words; the server keeps no plan-catalog route (`GET /billing/plans` was removed: nothing read it).
- ✅ **Plans page** — a full screen: Free sees Pro, monthly or yearly (Monthly to start;
  Yearly shows the saving from the store's two prices), illustrated Pro benefits with an expandable list that also names the calculator and scanner shared with Free, the selected price and renewal terms,
  and the weekly equivalent above the dated charges. A free trial appears
  where the store gives one (with a reminder two days before it ends). A purchase whose server
  refresh fails says the plan will update (never "purchase failed"). Settings → Account shows
  the email, the plan and its own Manage subscription row (paid); Usage, on Free only, shows
  the messages left today (2026-11-24; hidden on Pro, 2026-12-06).
- ✅ **Dev plan toggle** — the plans page shows the trial button and example prices
  (development builds only; `POST /auth/me/pro-dev?plan=pro`).
- 🔜 App Store / Play billing polish, promotional offers, family plans.

## 13. Platform, security & infrastructure
- ✅ **Backend** — FastAPI (async), WebSocket streaming, layered (routers → services →
  gateways/repositories).
- ✅ **Data** — Neon Postgres via SQLAlchemy + Alembic migrations; Upstash Redis for quota/cache.
- ✅ **Model gateway** — LiteLLM with product aliases mapped to providers; mock mode runs the whole
  app with no API keys.
- ✅ **Security** — Google ID-token verification (incl. `email_verified`), rate limiting on
  auth + WebSocket, production config guards (no dev auth / mock / weak secret in prod),
  locked-down CORS.
- ✅ **Ops** — `/health` liveness + `/health/ready` (Postgres; Redis reported as
  `ok`/`degraded` without draining the fleet) + `/health/dependencies` (503 when
  Postgres or Redis is down, kept 5 s per process; the phone's connection check) +
  `/health/worker` (503 when no jobs loop wrote its Redis beacon for 3 minutes, a job
  waited 10, a scheduler went quiet for 2 or Redis does not answer; what the outside
  monitor pages on), a forced update (`MIN_APP_VERSION`,
  off by default: an older build gets 426 `update_required` and shows only "Update
  Raylem"; docs/ROLLBACK.md),
  graceful shutdown, DB connection pooling.
- ✅ **Quality** — CI (Postgres + Redis services, ruff, mypy, pytest with coverage gate).
- ✅ **Background jobs** — title / memory / compression are enqueued to a **durable Redis Stream**
  and processed by an in-process worker (consumer group). Jobs survive process restarts, and an
  entry left unacked by a crash is reclaimed on the next startup (at-least-once).
- ✅ **Dedicated worker process** — Fly `app` (`PROCESS_ROLE=api`) + `worker` (`python -m
  app.worker_main`); local/dev default `process_role=all` keeps a single process. Scale with
  `fly scale count app=2 worker=1` (two app Machines, `min_machines_running = 2`). Multi-instance worker fleets remain a later ops concern.
- ✅ **Sentry** — DSN init on API + mobile (no-op when unset); production API boot refuses to start without `SENTRY_DSN`.
- ✅ **Sentry / request logs** — `before_send` drops `WebSocketDisconnect` /
  `ClientDisconnect`, strips request bodies and auth headers, tags `request_id`.
  One structured access line per HTTP request (`event=http_request`; JSON in
  production). Health probes and CORS preflight are skipped. No bodies or query
  strings.

## 14. Schedule & suggestions
- ❌ **Lists** — removed. No shopping/packing checklists in the drawer or chat. Do not
  reintroduce a Lists row, list composer, or undated checklist UI.
- ✅ **Schedule** — dated items (formerly Reminders) with optional repeat
  (`daily` / `weekdays` / `weekly` / `monthly`). New reminder Repeat is a single
  dropdown (not wrapping chips). Repeats fire a **device push** only
  (notification bar), not email. After a successful server todo push, a recurring
  item advances `due_at` and clears `notification_sent_at` so the next occurrence
  can fire. Reminders are added, edited, completed and deleted on the To-do screen only
  (see **Chat and live talk only read to-dos** below). Route
  `focus=reminders` still works; `focus=schedule` is an alias.
  `/todos?focus=list` redirects to Schedule.
- ✅ **Schedule reliability** — normal reminder saves use the
  accepted API payload; failed saves preserve drafts. Account/focus guards, coordinated
  list reads and row mutations, Android date-then-time selection, serialized local
  notifications, and conditional server recurrence/delivery writes protect reminder state.
  Schedule is one list of sections: Overdue, Today, Tomorrow, each later day, Anytime, and
  Completed folded at the end under its count ("Completed · 3"); ⋯ starts selecting or clears
  every done to-do (below).
  A new to-do, or one Home or a push opens, is scrolled to in its section.
  Schedule loads through immutable-ID cursor pages so edits between pages cannot hide
  existing reminders.
- ✅ **Adding a to-do** — a bar on the keyboard (`features/todos/components/TodoQuickAdd.tsx`):
  the words, an optional checklist under them (a short window that scrolls; Return starts the
  next line, a blank line starts none), and one row of Category, a calendar icon holding
  today's date (lit when a date is set), a sub-task button and a ✓ that saves. The calendar
  (`TodoWhenDialog`) is the days, then Time and Repeat under them; each opens its window and
  comes back to the calendar with the day kept. **No date** (in the free cells after the
  month's last day) and **No time** (under the clock's dial) are switches: a grey chip while
  off, lit while on; only OK saves. A to-do's own page shows Date, Time, Remind at and Repeat on
  a line each; Date opens the same calendar, Time the same clock. No remove buttons.
- ✅ **Sub-tasks** — a checklist inside one to-do (not the removed Lists: no list of its own,
  no drawer row): `todo_items.subtasks` (JSONB, migration `0139`), at most 30 lines, sent
  whole on create and update (`TodoCreate.subtasks`, `TodoUpdate.subtasks`; a line keeps its
  id). An open to-do shows its lines under it on the list, each ticked on its own and saved at
  once, in order; the to-do stays open until it is ticked itself. A done to-do shows only its
  count ("≡ 2/3"). Ticking a repeating to-do moves it on and unticks its lines. Chat does not
  read sub-tasks yet.
- ✅ **Ticking, toasts and Completed** — a ticked to-do stays struck through in its place for
  1.5 s (`useLingeringTicks`), then slides into Completed (no slide with Reduce Motion).
  Completed groups by the day each was done (Today, Yesterday, Earlier; "Done at 11:03 AM",
  "Done Nov 20"). Tick, untick, mark several done and delete each say so in a toast once the
  server has it (a failure shows its error instead). Overdue rows carry a small warning dot
  and the time in its usual ink (no red alarm). **Clear all done to-dos** (⋯, asked first)
  deletes every done to-do, older ones the phone never read included (`DELETE /todos/done`).
- ✅ **Home's overdue card** — the page's own card with a warning dot, "Was due yesterday /
  Nov 24 / at 3:00 PM" (never a count of days late), and **Done** (Schedule's own tick, tracked
  and put back on failure) and **Later** (off the home; the to-do stays) with a toast each.
- ✅ **Todos API** — create, check off, delete dated reminders; `due_at` is required
  on create and cannot be cleared on update. Recurring without a due date stays invalid.
- ❌ **Reminder cards and chat to-do writes** — removed (owner, 2026-11-27). Chat and live
  talk never add, edit, complete or delete a to-do: no ` ```reminder ` fence is taught or
  applied, no ` ```reminder_proposal ` card is offered, and `POST /todos/proposals/{id}/confirm`
  is gone. Old saved replies may still hold a card: the phone and the prompt's history read it as
  the To-do line. Never offer it back.
- ✅ **Chat and live talk only read to-dos** — in every language. A question about the list
  loads it into the prompt (“what's on my list today?”, “when is my dentist appointment?”,
  “¿qué tengo hoy?”), and a message that only asks what the list holds, in any words or
  language (“whats on my to do list rn”, “do i have anything on my to do list”), is answered
  from the saved rows, never the model's list: the turn's read says which
  (`chat/decision/beside_questions.TODOS_QUESTION`, asked in the layout call), the word rules
  (`todos/read_asks.py`) only when it has no answer (`todos/reading.py`). The rows read back
  in English, so a question in another language is the model's, from the list in its prompt
  (“¿qué tengo en mi lista de tareas?”). A loaded list that
  is empty says so in the prompt, so the model never says it can't see it. A request to add or
  change one (“remind me to call mom”, “add milk to my list”, “set an alarm for 7”,
  “recuérdame…”, “напомни…”, “አስታውሰኝ”) gets the server's own reply, no model call: one line in
  the user's language and an **Open To-do** button (` ```todo_link `,
  `todos/write_asks.py`, `todos/chat_language.py`), only when the whole message is that
  request: one sentence, nothing quoted, no text to fix or translate, and reminder or to-do
  words (“remind me” with the task right after it or a time, “set a reminder/alarm”,
  “to-do”, “my list”); “remind me the steps to solve…”, “create a task queue” and `Fix the
  grammar: "…Remind me to call you…"` go to the model, and so does a message of several
  requests, whose reminder part is told the same rule as every prompt
  (`todos.TODO_CHANGE_RULE`). A time right after the button, or a yes to an old offer of a
  reminder, gets it again. No model reply is replaced whole: an old fence goes and the
  server's line and button follow, a button the model wrote stays with its own line,
  moved to the reply's end on lines of its own (a broken one, opened mid-line, included)
  (a list, plan or checklist the user asks for is written in full, no button), and every
  reply is kept, less any
  sentence that says, in the first person, that a reminder, alarm or to-do was set,
  changed or will fire (“I'll remind you Friday”), and, when the message asked for a change
  (“move the cleats one to saturday 7am”), one saying the to-do itself changed (“Your cleats
  reminder is now set for Saturday”, “has been moved”; “is set for Friday” only reads it);
  when one goes, the line and the button
  follow what is left (`chat/finalize/finalize_todos.py`, `todos/reply_claims.py`). Nothing else
  decides it: not the reply before, a saved title or a question asking when. A question
  offering to set a reminder (“Want me to set a reminder?”) is dropped from every reply; an
  offer of written text (“a to-do list for your move”) stays (`todos/reply_offers.py`). An
  old reply's card shows the line, under any text above it, and the button. A live talk
  turn is a chat turn spoken, so it gets the same line and button, said aloud; it saves nothing.
- ✅ **To-dos in the prompt** — Schedule + overdue summary in the system prompt when a turn
  is about to-dos or one is overdue. “What time is my flight / meeting / …” loads Schedule
  on the first turn. A turn the read calls play carries no list, overdue or not
  (`prompt_sections._integrations`): venting got the overdue lab report brought in; a play
  line the read says asks about the list still gets it (`chat/todos_list.load_the_list`).
- ✅ **Due dates** — `due_at` on items; mobile date/time picker on Reminders; relative
  labels in prompts (overdue, due today, due in N days); user timezone synced from
  device (`users.timezone`).
- ✅ **Local due reminders** — schedules a device notification at due time **on a
  device the server holds no push token for**; resyncs on login, foreground, and todo changes; tap opens **that
  reminder** on Schedule. Lead time configurable (5 / 10 / 15 / 30 / **60 min**
  before due). With push on, the server owns due-at (`server_todo_push_enabled` defaults
  true) and local scheduling is skipped so both do not fire. Turning to-do
  reminders off cancels the local alerts too, whether or not the list loads.
- ✅ **Similar questions** (were follow-up questions; owner, 2027-01-01) — zero to three tappable lines below the latest reply’s feedback icons, like a search page's related searches or a homework site's close problems. A maths, physics or chemistry problem gets other problems close to it, changed in form and not only in numbers ("x² = 4": "Solve x² = x + 1"); any other real question gets nearby topics useful to learn next ("how to become smart": "Effective ways of reading"). None is a what-if, or a why about the answer just given, and none need end in "?": four words, two beside a digit or one beside a maths sign make one, by one rule on the server and the phone (`docs/fixtures/similar_question_lines.json`). A tapped one is sent as the user's own question and worked in full. The app shows however many pass validation, without asking again to fill the list. Small talk, drafts, personal updates, to-do requests and settings get none, nor does a reply that waits for a tap or an answer: a clarify card, the Open To-do button, or a quiz question outside a lesson (a lesson, under its title, ending on its practice card keeps them). What a short line follows is the turn's one follow-up read (`modules/chat/follow_up_read.py`, the posed read begun as the turn loads): the reply is told beside the line which message it follows and the labelled part or step it names ("explain step 2", "and b?"), in every subject, and the questions stay on the problem it names, or on none when the turn's read says the line stands alone or is about no maths, physics or chemistry ("another one" after a joke); word rules decide only with no read. The model that writes the answer appends them in the same response; a problem the server solved and wrote itself ("Solve x+1=2") has no such model, so one small best-effort `memory-model` call asks for them after `done`, never in the stream's way. The stream separates them from the answer before display and storage. Local checks filter and cache them per message for reopen. After `done`, every saved reply gets one `related_prompts` event, an empty list when it has none (`stream_events.follow_ups_event`), so the phone knows the reply has stopped growing and a quiz's Check tapped right after it stays in place (`scrollLogic.replySettling`; it waited a fixed 12 s before); rows in `features/suggestions/components/RelatedPromptLines.tsx`: one line each with a rule between them, one too long for its line cut, with a chevron that opens it in full. The old proactive chips built from other chats are gone from the app, and the `suggestions` job, its generator and the `/suggestions` routes are removed; stored rows stay in the data export until a later release drops the table.
- 🔜 1-hour-early **email/push** nudges beyond the local lead picker.

## 15. Code execution policy
- ⚠️ **Sandboxed HTML/CSS/JS preview only** — `html` fences can be previewed/run in an isolated
  WebView (no app token is exposed to it), and charts render via a sandboxed Vega WebView.
  HTML Run CSP allowlists known CDNs (jsDelivr, unpkg, cdnjs, Google Fonts); it does not allow
  arbitrary `https:` script/`fetch`.
- 🔒 **No other code execution** — all other code (Python, shell, etc.) is rendered/highlighted
  only, and nothing runs outside the sandboxed preview WebView. (By design.)

## 16. Model tools

**Google Calendar and Gmail are removed.** Raylem does not connect to a calendar or an email
inbox: To-do holds the user's own tasks and reminders, and the prompt tells the model to say so
plainly rather than suggest connecting an account. Migration `0106_drop_google_integrations`
drops `user_calendar_connections`, `user_gmail_connections` and `suggested_reminders`, the two
push switches for email suggestions and calendar meetings, and the `gmail` to-do source. It
deletes stored Google refresh tokens without revoking them at Google (a migration makes no
network calls). The legacy pre-stream tool round (`mcp_tools_enabled`, `chat/tools.py`) went
with them; it only ever carried the calendar hint. Sign-in with Google is unchanged and needs
only `GOOGLE_CLIENT_ID`.

- ✅ **MCP gateway** — `gateways/mcp/` with registry + module-owned adapters (`web_search`,
  `sympy`, `generate_image`, `search_image`). Tools are owned by Raylem; arbitrary user MCP
  servers stay out of scope.
- ✅ **Full tool-calling loop** — **on by default**, but **not on every turn.**
  Ordinary chat streams immediately. Pre-stream `complete_with_tools` runs only
  when the turn still holds unsolved math, a photo lookup or image gen; a search is
  the reply's own call. If that round
  finishes without tools, the text is shown — the stream does not call the model
  a second time. Pydantic-validated args, bounded by `mcp_tool_loop_max_rounds`.
  Heuristic SymPy still runs before the stream so homework does not wait on a tool
  call; web search is the loop's (with the loop off, nothing searches).
- ✅ **Golden rules preserved** — product aliases in services; structured outputs validated with
  Pydantic before DB writes.

---

## 17. Language learning (removed)

The dedicated language-learning product (vocabulary classes, lesson maps, SM-2 practice, `/projects`, and the Learning drawer) has been removed. Chat still teaches math, physics, chemistry, and programming, including “teach me…” lessons and multi-day study roadmaps. Those stay in ordinary chat. There is no Learning screen, API or table; a lesson chat keeps only one ordinary memory line (`lesson_progress`).

## 18. Money (loans, cards, savings)

- "What is my mortgage for 300k at 1%?", a car payment, a card payoff, a savings goal: the server reads the numbers, works them from the catalog's formulas (`modules/money/`) and the model writes the words around them.
- A new term or rate right after a money reply ("what if i only do 3 years instead", "what about 6.5%?") is the last request with that change, worked by the server with a new card; any other what-if (a new price, a down payment, a payment) and a what-if about something else ("3 sets instead" after a workout) are the model's, as before.
- Today's average rate comes from one web search read into a checked structured answer (plausible for the product, recent, from a page the search returned that gives the date itself), cached per product (a used car apart from a new one), term and country. The server's note compares the user's rate with it ("1% is not a realistic 30-year fixed mortgage rate…"), with its date and a source link; no checked average, no note.
- A `calculator` card under the reply has sliders for the inputs and live readouts; the phone evaluates the server's formula tree and never solves. Design and contract: `docs/money.md`.

## Deferred to upcoming version(s)
A consolidated list of what's intentionally **not** (or only partially) in this version.

- 🔜 **Verified biology** — not in this version: v1's subjects are maths, physics and chemistry. Biology returns in the 2nd update, with its scanner tab. Until then a biology question, typed or on a photo sent as a picture, is an ordinary chat turn the model answers, with no subject path, caption or label. When a verified biology subject is added, it is its own module on `services/law_binding`, the way chemistry is. It is not more physics, and the subject chain stays the hardcoded math, physics, and chemistry order until that module exists.
- ✅ **Symbolic physics models** — a stated equation can be checked. A school question is still a catalog binding of the words the student used. New coverage grows that way, one law at a time.

### Already shipped (keep for audit trail)
- ✅ **Full MCP / multi-turn tool loop** — LiteLLM `tools=` rounds; `MCP_TOOL_LOOP_ENABLED`
  defaults **on**. Heuristic math/search still run. See [§16](#16-model-tools).
- ✅ **Attachment RAG** — pgvector chunk + embed over uploaded PDF/docs **in that chat**
  (`chat_id`); top-k into later turns. **Not** a per-user file library across chats.
  Text-layer extract on prepare; vision OCR on the index job only. File chip shows
  indexing until chunks exist; wrapped inject includes filename.
- ✅ **Camera math solver** — the composer's scan icon (icon only, just before the mic, and before Send once the user types, still there; hidden while the user dictates, owner 2026-12-27; the scanner's one entry: the attach sheet has no Scan row, owner 2026-12-23, nor a Camera row, owner 2026-12-06) → VisionCamera live frame + adjustable crop (four corners in the accent; any edge or corner drags it, down to one line, 48 points either way) + torch / pinch-zoom / photos; the subject tabs (Math, Physics, Chemistry, General) keep their names on one line and scroll sideways, and the shutter shows the tab's mark. On-device ML Kit text recognition runs only inside the live crop and marks the frame ready after three reads of the same text in a row (its corners grow heavier) (close reads count: OCR differs a little frame to frame); on Math, Physics and Chemistry a ready frame is then taken by itself after 0.6 s, the shutter's ring turning meanwhile, and waits while a finger is on the frame; the same text is not taken again by itself after a shot (Retake goes back to aiming, the shutter still works), until the scanner opens again or the tab changes; General waits for the shutter (`features/scanner/hooks/useAutoCapture.ts`); what counts as a problem's text follows the subject tab (a question in words counts for physics and chemistry); live frames never hit a paid OCR endpoint. A tap on the viewfinder focuses the camera there. A camera shot is cut to the live frame with room around it (except on General, which keeps the whole photo unless the student moved or resized the frame) and shown as a still with its own adjustable crop, **Retake** and **Send**, as an imported photo is; the crop opens on the live frame (a shot that cannot be cut opens whole, framed where it was aimed). The phone then reads the still's text with ML Kit (`features/scanner/model/readTextLines.ts`) and, except on General, whose frame stays on the whole still, moves the frame onto it (`features/scanner/model/contentFit.ts`): a camera shot's frame only grows, over a line it cut; a photo's frame drops the margins around its text; a frame the student already moved stays. Nothing is sent before **Send**. **General** is for any page a student photographs (a textbook page, an essay or handwritten answer, notes, a diagram, a map, homework in any subject): a shot keeps the whole page unless the student moved or resized the live frame, which then decides the cut; its button is **Ask**, which closes the scanner and puts the crop in the composer as an attached photo, as the attach sheet's Photo does, with no caption and nothing sent, so the student writes what to ask; the turn reads it as any photo, with no subject (`features/chat/hooks/useMathScanSend.ts`). **Send** closes the scanner and sends the crop to the chat with the tab's caption, which names the subject; the photo always goes, so the model sees any diagram. The turn reads the problem off the photo and solves it as one step: maths through its camera OCR (`modules/math/camera.py`), physics and chemistry through their own readers (`modules/physics/read.py`, `modules/chemistry/read.py`, `vision-chat` plain text) as the turn's subject photo reader (`services/subject_scan.read_scanned_problem`), which states the reading under the caption as `I read this as: …` (in the prompt and the stored message, so a follow-up, a regenerate and a reopened chat see it) so it is verified like a typed question. A read that finds nothing or fails leaves an ordinary photo turn (physics then gets its unverified note in the prompt). There is no read-back screen: the "Reading the problem…" sheet and the "I read this as" review before sending were removed (bennnnnn/recall#2263); the API's old read-back endpoints are removed too. Capture is never a silent tap: while the camera starts the shutter is dimmed with a spinner; a camera that cannot run (no native camera in the build, an error with no start 1.5 s later, or no ready signal within 4 s, as on the Simulator; the zoom and torch report errors through the same callback while the camera opens) says why in the viewfinder with a **Choose an image** button, and the shutter stays dimmed (`features/scanner/model/cameraStatus.ts`). After **Retake** the camera restarts and the shutter waits for its ready signal again (`features/scanner/hooks/useScannerCamera.ts`). Mathpix runs only on the captured math crop when `MATHPIX_APP_ID`/`MATHPIX_APP_KEY` are set (`improve_mathpix=false`); SymPy verifies. Camera capture needs a **dev build**. An answer nothing verified gets no "couldn't verify" line: the finalize pass removes one the model wrote and never adds one (`.cursor/rules/chat-ux-bans.mdc` §16, `math.fence.append_unverified_math_note`).
- ✅ **Web search** — Tavily primary + DuckDuckGo fallback; sources on assistant messages
  (hidden on short A–D replies).
- ✅ **Structured profile fields** — name / age / country / job (Settings + prompt injection).
- ✅ **Vision + image gen** — image attachments route to vision models; a later
  plain-text follow-up in the same chat rehydrates the last image(s). If the file
  is gone, the model is told not to guess from a prior caption. Image generation
  from the composer on send (daily cap per plan; no separate prompt sheet).
- ✅ **Per-chat Redis prepare lock** — `chatprep:{chat_id}` around prepare + stream; concurrent
  turns get `ChatBusyError` / `code: "busy"` (#536).
- ✅ **Math display rendering** — display math renders as MathJax-SVG (`MathSvgView`;
  replaced the WebView host from #537). Wide formulas scroll horizontally inline.
- ✅ **Algebra `canonical_fence` / ` ```answer ` rewrite** — SymPy attaches canonical answer
  fences; post-stream `validate_math_fences` rewrites drifted finals (#538). Multi-root
  answers group ± reals and conjugates (`x^6 = 1` → three `aligned` lines, not six
  clipped commas).
- ✅ **Persist assistant reply on hard WS/SSE disconnect** — mid-stream `CancelledError` with
  tokens finalizes like soft stop (#539).
- ✅ **RevenueCat webhook atomic claim** — Redis `SET NX` claim before processing; done-marker
  after success (#535).

### Later / future (not the current coding backlog)
- 🔜 **Live voice accents** — design a dedicated live voice menu with accent choices.
  Deferred until a later UI pass; do not restore the old Device / Enhanced read-aloud menu.
- ✅ **Push-token re-bind hardening** — cross-user Expo token moves require a matching
  install `device_id` (stable id persisted on device; Expo removed `installationId`).
  Mismatched device → 403; successful rebinds log + Sentry breadcrumb. Residual risk:
  attacker with both the Expo token and the install id can still rebind; full device
  attestation remains deferred.
- ✅ **Message id time-ordering (uuid7)** — new `messages.id` values use UUID v7
  (`app.core.ids.uuid7`) so `(created_at, id)` cursors stay time-stable; existing
  uuid4 rows are unchanged.
- 🔜 **Full locale translation** — key-set parity is enforced (**960** keys); ~350 strings still
  English in non-en locales (Claude review wave 3 strings are keyed; prose translation deferred).
- ✅ **Full chat-history semantic RAG** — `message_chunks` + `message_index` job + top-k
  at turn start (excludes the recent window). Same shape as attachment RAG.
- ✅ **Scanned-PDF OCR** — prepare uses pypdf. The index job uses pypdfium2
  and vision OCR for scanned pages, including those in mixed files. It keeps
  successful pages when others fail; a scan the vision model reads no page of is retried,
  its OCR slot given back. A blank page (a typed PDF's page break) is not sent to OCR.
  The normal scanned-document allowance applies.
- ✅ **Owned tool loop enabled** — `mcp_tool_loop_enabled` defaults true. Heuristic
  SymPy still runs. Web search is the model's own call on the reply (source chips + wrap). See [§29](#29-next-actions-product-decisions).
- 🔜 **Plugins / arbitrary user MCP servers** — owned server-side tools only today.
  Google Docs + GitHub (and similar) are later owned integrations, not user-hosted MCP.
- 🔜 **Code execution** beyond sandboxed HTML/chart preview — later, not now. Keep the
  sandboxed WebView exception until then.
- 🔜 **Collaborative cursors / shared docs** — real-time co-editing; personal app only today.
- 🔜 **Web client** — slice 1 shipped (login + chat stream); see [Web client](#web-client-planned) below.
- 🔜 **RenderDocument v2** — versioned ordered block schema, same document live and on
  history reload. Not started; P0 kept `message.content` plus a trailing sources fence.
- ⚠️ **Web output parity** — GFM tables, named source links, and human fallbacks for
  JSON rich fences are in slice 1. KaTeX, Mermaid, Vega, and sandboxed HTML remain later.
- 🔜 **Claim-level citations** and attachment filename / page / chunk identity in the
  answer contract (today: one source list, RAG chunks without user-facing file metadata).
- 🔜 **Six visual families** — restyle existing rich cards onto one document / artifact /
  result / visual / evidence / action shell.
- ✅ **Hide raw reasoning** from the assistant answer — status/waiting while the model
  works; CoT is not copied onto the bubble or kept as `reasoning_preview`. Do not
  reintroduce recalled-memory chips.
- ✅ **One molecule card** — adjacent `smiles`/`chemistry` + `molecule3d` collapse
  in the client to one card (2D default, optional 3D). Persist still stores both
  fences. Standalone `molecule3d` stays 3D-only. Web slice 1 skips the second
  “Chemical structure” label for that pair. Verified compute coverage is
  [docs/chemistry.md](./docs/chemistry.md); do not treat SMILES rendering as the
  whole chemistry product.
- ✅ **Chemistry intent boundary** — `ChemistryIntent` (`modules/chemistry/schemas/intent.py`) separates
  extraction, solving, and presentation. Incomplete questions deliberately stay on the
  model path; only successful deterministic results receive verified labels.
- 🔜 Folders, editing arbitrary older messages, user-tunable routing rules, family plans,
  response caching, full duplex live voice (later).
- 🔜 **Math scanner capture-quality** — on-device blur/glare/perspective correction and a
  real homework-photo OCR benchmark (handwritten/printed, lighting, tilt). Torch, zoom,
  and Mathpix routing on the chat turn are shipped; do not market “industry-leading OCR”
  until that corpus exists.
- 🔜 **Production R2 + store polish** — attachment *code* is done; prod R2 secrets and App Store /
  Play billing polish are **future owner ops**, not a product coding task.
- ✅ **Mobile UI systems (audit 2026-08)** — P0 contrast tokens, switch/chip labels, 44pt
  `IconButton` on named undersized controls, PDF/math pinch-zoom, AppSheet
  dialog/focus/pan, AuthScrollLayout, gallery filter wrap, drawer width cap,
  SheetFormHeader, Space/Radius/Type (deleted `layout.ts`), StrokeIcon→Icon,
  Reduce Motion helpers, in-tree ActionBanner overlay host, recoverable
  `Alert.alert` sweep, and unused UI file cleanup. Do not restyle or
  reintroduce banned UX.
- ✅ **Mobile consumer polish (audit 2026-09)** — generic `StateView` errors use
  an alert icon (cloud-offline only for real connectivity); usage on the Settings page;
  quieter chat-header chrome; the drawer's profile opens the plans page on Free and Settings
  on Pro (2026-12-05); Home overdue uses warning,
  not danger; composer send/stop/dismiss use `Icon`. Web remains a later project.
- ✅ **One UI kit (2026-09)** — `apps/mobile/ui/` is the single source for controls
  (catalog: `apps/mobile/ui/README.md`; dev gallery at Settings → Help & about → UI kit):
  - **Icons:** Lucide line icons at one stroke weight, plus multicolor brand marks.
  - **Menus:** every menu is one anchored popover; choices use a checked `SelectMenu`.
  - **Dialogs:** themed `confirmDialog` / `alertDialog` replace system alerts; passing errors are toasts.
  - **Pickers:** an Android-style clock time picker (dial, AM/PM, 24-hour inner ring,
    keyboard entry) and a calendar date picker with a year list, used for quiet hours
    and to-dos. The native datetimepicker module is removed.
  - **Share:** a ChatGPT-style share sheet (preview card with copy, Share / Copy / PDF) for
    chats and the drawer.
  - **Controls:** round header buttons, pill `Button`s, one `Chip`, `SegmentedControl`,
    `ListRow`, and `TextField`.

  Lint keeps features from rebuilding any of these. Public share links are still not built.

**Not implemented (future — do not start now).** Remaining 🔜 / partial items in this file:

| Area | Still not built |
|------|-----------------|
| Auth | Multi-device session management |
| Chats | Folders; public unauthenticated share URLs; edit arbitrary older messages |
| Messaging | Reactions, read receipts; full duplex live voice; music generation (composer send + compact inline player) |
| Models | User-tunable routing rules; response-cache; NL daily-goal setting |
| Todos | 1-hour-early email/push nudges |
| Attachments | **User-wide attachment RAG** (chunks are per `chat_id`; later turns in that chat only) |
| Integrations | Google Docs, GitHub; user MCP servers |
| Platform | Web client; code execution beyond HTML sandbox; virus scan |
| i18n | ~350 locale strings still English; legal privacy/terms bodies English-only |
| Polish | App Store / Play / family plans |
| Launch ops | Neon / Redis / R2 / Fly / EAS; landing page; on-device QA; prod R2 secrets |

### Future — owner ops (was “Pre-deployment TODO”)

Infra + store steps live in Lists → **Launch** (local Dev User) and
[`docs/PRODUCTION.md` § Owner actions](./docs/PRODUCTION.md#owner-actions-you--not-code).
**Future — not the current backlog.** Code cannot finish these.

- ⚠️ **R2 storage credentials** — the `R2StorageGateway` is wired and tested, but attachments
  run on local fallback until `STORAGE_BACKEND=r2` + `R2_ACCOUNT_ID` / `R2_ACCESS_KEY_ID` /
  `R2_SECRET_ACCESS_KEY` / `R2_BUCKET` secrets are set. (Code done; creds pending.)
- ⚠️ **Production env secrets** — `validate_production_settings` enforces
  `OPENROUTER_API_KEY`, `CORS_ORIGINS`,
  `REVENUECAT_WEBHOOK_AUTH` (plus DB/Redis/Google/JWT/dev-flags). `ENVIRONMENT` now
  **defaults to `production` (fail-closed)** — local `.env` / `.env.example` must set
  `ENVIRONMENT=development`.
- 🔜 **Mobile gate + on-device pass** — **future.** `pnpm typecheck && pnpm lint && pnpm test`
  locally, then an iOS **and** Android dev-build pass (Google Sign-In, HTML/chart WebView,
  push, RevenueCat, deck Modal, autoscroll, markdown throttle).
- ✅ **Tablet reading width** — on a wide screen the chat (messages, composer, and the
  figures, tables and formulas inside replies) keeps to a centred 760-point column
  (`READING_COLUMN`, `hooks/useReadingWidth.ts`); the maths keypad and full-screen views keep the
  window.
- 🔜 **Frontend launch-readiness (audit, deferred)** — Pressable a11y coverage, `textTertiary`
  contrast, icon stroke unification, web KaTeX/Mermaid/Vega /
  stream virtualization, QA matrix assistive-tech pass. Not the current
  backlog.
- ✅ **FlashList migration** — `ConversationList` and Schedule now use `FlashList`
  (v2, auto-measured). Chat drawer rows are virtualized; the calendar day-view
  renders in the header (bounded/structured, not row-virtualized). Verify
  scroll/layout on-device.
- ✅ **i18n extraction (reminders / share / urgent)** — keys wired in `todoReminders`,
  `homeUrgentTodos`, `share/text.ts`, and push channel names; translated in all 8 locales.
- 🔜 **Locale prose translations** — **future.** Key-set parity is enforced (**960** keys);
  ~350 non-en values are still English. Structural i18n is complete.
- 🔜 **Legal page bodies** — **future.** `/legal/privacy`, `/legal/terms` and
  `/legal/delete-account` (the Play "Delete account URL") remain English-only markdown on the
  API (nav titles are localized); the contact is `SUPPORT_EMAIL`.
- ✅ **DB session scope in `_prepare_chat_turn`** — attachment S3 reads and web-search
  augmentation run outside the DB session.
- ✅ **Background-job DLQ** — failed jobs (including unknown type / bad JSON) go to
  `recall:jobs:dlq` before ACK. Stream trim uses pending MINID so approximate maxlen
  cannot drop unacked entries.
- ✅ **JWT refresh / logout** — 1h access + refresh rotation; mobile auto-refresh on 401.
- ✅ **HTTP SSE chat fallback** — `POST /chats/{id}/messages/stream` when WebSocket fails.
  New chat does not abort the fetch; Stop still does. The producer is registered as
  in-flight so `GET /messages` can wait out a leave. After a socket failure the next sends
  use SSE for 10 s (doubling to 5 min, reset by a reply over the socket, a network change
  or another chat), then the socket again; it used to stay SSE for the rest of the chat.
- ✅ **Chat socket per conversation** — a draft's first character (or a send) opens its chat's
  socket, so the send finds the handshake done, and the conversation's next messages reuse it;
  once a turn and what follows its `done` (follow-up questions, a new chat's `title`) are in, it
  closes a minute after that turn while the chat stays on screen, and at once when the user
  leaves (another chat, To-do, Settings, Library) or the app goes to the background. Reading,
  opening or switching chats opens none. A send after a token refresh
  opens one with the new token; a network change closes an idle one and probes a reply in
  flight. A new chat's title comes on its first reply's socket; with no socket for the turn
  (SSE, a picture, live talk), or none in the server's wait, from one
  `GET /chats/{id}?wait_for_title=true`; never by polling. A send with no `start` within 3 s is probed
  (ping/pong); a dead socket's send is replayed over SSE under the message's
  `client_message_id`, which the server runs at most once (`modules/chat/client_message.py`);
  a resend it already took gets `duplicate` and the phone follows the first turn.
- ✅ **Interrupted replies** — the phone checks `GET /chats/{id}/turns/{client_message_id}`
  for the exact question and reply after a disconnect or duplicate. A slow turn can finish
  after the composer reopens. A final answer waiting for a database confirmation stays
  visible until its saved row replaces it. Foreground refresh keeps older loaded pages.
- ✅ **Offline text** — the account's draft file keeps the queued message separately from
  new typing through dispatch. Cancel returns its text to the composer. A restart checks
  delivery of an in-flight message before offering Retry with its original ID.

### Architecture review follow-ups (Jul 2026)

Shipped after the Phase 1/2 code review (and follow-up PRs):

- ✅ Fail-closed `ENVIRONMENT` default (`production`); tests set `development` via conftest
- ✅ Job DLQ for unknown type / bad payload; pending-aware stream trim
- ✅ Remove dead `quota.can_spend`; parallel attachment byte deletes
- ✅ `attachment_index` enqueued on the post-turn jobs path (not mid `prepare_chat_turn`)
- ✅ Token-based Redis locks for push / email / orphan-reaper schedulers
- ✅ WS handshake IP rate limit before `accept()`; core `user_id` FKs `ON DELETE CASCADE`
- ✅ Alembic `transaction_per_migration` so future `CREATE INDEX CONCURRENTLY` can use
  `op.get_context().autocommit_block()`
- ✅ Enum-like CHECK constraints — memories (type, status, sensitivity), users plan and response tone, and message role/feedback. Project, quiz-mode, and item-status checks left with the learning tables.
- ✅ Mobile: in-chat delete syncs drawer + cache; mount chat-load `catch`; memoized contexts;
  removed unused `showContextSummarized`; bootstrap listener cleanup race; draft discard on
  background; a11y labels on key icon-only controls
- ✅ **Real-SQL repository tests** — `test_*_db.py` for chats / messages / memories / usage
- ✅ **RTL test infra** — `@testing-library/react-native` + WebView sandbox / mount-queue tests
  (expand coverage over time; foundation is in)
- ✅ **Deferred WebView mount queue** — `useDeferredWebViewMount` caps concurrent chart/Mermaid/chemistry
  WebViews so multi-block messages stay smooth (math is SVG-native now, no WebView)
- ✅ **Hung-worker heartbeat** — `is_worker_alive` tracks loop heartbeat, not only `task.done()`
- ✅ **Claude review waves (#533–#539)** — product/reliability fixes + deferred items: chatprep
  lock, math expand, algebra answer fences, hard-disconnect persist, RevenueCat SET NX
  (see [Already shipped](#already-shipped-keep-for-audit-trail))

Still open (non-blocking / larger effort):

- ✅ **Multi-file HTML preview** — same-reply ` ```html ` + ` ```css ` +
  ` ```javascript ` fences are inlined for the sandboxed Run preview (relative
  names only; leftover CSS/JS appended). Single self-contained ` ```html ` still
  works. No folders, no extra execution surface.
- 🔜 Broader RTL coverage beyond the initial WebView / mount-queue suite
- 🔜 Locale prose + legal page bodies (future; see owner-ops list above)

### Review audit follow-ups (PR #129, Jul 2026)

Shipped in the audit PR or follow-up commits: push ticket-vs-receipt semantics, 600s scheduler
lock, attachment byte verification on GET, graph `points: []` rejection, live model badge via
`stream_end` + `resolved_model`, day-planning quiz stats, instant project day-item cache.

Still open (non-blocking):

- ⚠️ **Android keyboard** — the app is edge to edge (enforced from Android 15), so nothing
  resizes for the keyboard. The chat composer follows Reanimated's `useAnimatedKeyboard`, put
  right from React Native's keyboard events when Reanimated loses the keyboard
  (`features/chat/hooks/useKeyboardCorrection.ts`); keyboard-avoiding sheets, the to-do add button and a
  memory page in edit lift by the keyboard's height from the screen's edge, navigation bar included
  (`ui/hooks/useKeyboardHeight.ts`); the maths pad holds no field focus on Android, so the phone's
  keyboard never stacks under it (`features/chat/hooks/useMathPadField.ts`). Needs an on-device
  smoke test (Galaxy S23, Nov 2026).
- ✅ **Memory consolidation (pair-merge)** — exact duplicate facts are deleted without an LLM
  call; near-duplicate pairs (token Jaccard) merge with the same ≥20% anchor gate. Triggered
  on GET /memories as before.

### Multimodal & attachments

Shared **attachments substrate** (presigned upload, `attachments` table, local or R2 storage,
magic-byte validation, daily caps). Blobs never live in Postgres.

| Capability | Status |
|------------|--------|
| Presigned upload + confirm + orphan reaper | ✅ Shipped (local default; R2 when `STORAGE_BACKEND=r2` + secrets). Unconfirmed original uploads reap after `attachment_pending_orphan_hours` (default **1h**) so a killed-app image slot can refund the same UTC day. Hidden clones stay until `attachment_orphan_grace_hours` (default **24h**) — that billed window is intentional, not a leak. |
| Image upload → the chat model reads it (DeepSeek V4.1 Flash, Claude Haiku 5.5 backup, via OpenRouter) | ✅ Shipped |
| Image generation (composer send, daily cap per plan: 3 / 10 / 15) | ✅ Shipped |
| Reference-photo lookup (`show me an ear` / what-X-looks-like / "can you show me…" / "send me a photo of X"; "show me her image" reads who from the chat; Tavily + mirrored attachment; not listed in Library) | ✅ Shipped (free+Pro; Free's follow its messages, Pro 30 a day; flag `image_search_enabled`) |
| Answer photos (one real photo above an answer about something worth seeing, no "show me"; the model's hidden ```photo query, searched while the text streams) | ✅ Shipped (free+Pro; same daily cap and flag) |
| Library (drawer grid of generated + uploaded images and files; lookup photos stay on the chat) | ✅ Shipped (local blobs under `~/.recall/attachments`, not `/tmp`) |
| PDF / doc upload + server text extract into prompt | ✅ Text-layer PDFs / DOCX + scanned-PDF OCR (page render → vision) |
| PDF inline preview (pdf.js WebView, dev build) | ✅ Shipped |
| Open with Raylem (a photo, PDF, Word, Excel, PowerPoint, text, CSV or JSON file shared or opened from Files, Mail, WhatsApp… lands attached in New chat; iOS `CFBundleDocumentTypes`, Android VIEW/SEND filters + `modules/opened-document`; held through sign-in, fenced per account) | ✅ iOS verified on the Simulator (share sheet, cold, warm); Android checked with a PDF on an S23 (My Files, cold, warm, from a chat). Needs a native build |
| Audio in (Whisper STT → composer) | ✅ Shipped (dev build) |
| Live talk (voice chain, Pro, 60 min/month) | ✅ Started from a chat's ⋮ menu (its first row, owner 2026-12-23). Server chain: a recorded clip per utterance (phone VAD) → Whisper Turbo first (Gemini 3.5 Transcribe for Amharic, Hindi and the rest) → the chat's own turn → TTS sentence by sentence; a tap interrupts the reply (speaking over it does only with the streamed transcriber, off since 2026-12-18, and on iOS); device validation pending |
| Audio out (Listen) | ✅ Cloud TTS + device `expo-speech` fallback (no mic required; 502 ≠ API down) |
| Music generation (composer send + compact inline player) | 🔜 Later (Pro + daily cap; not TTS) |
| pgvector RAG over **this chat’s** attachments | ✅ Shipped (`attachment_rag`; flag on by default; not a user-wide corpus) |
| Camera math solver UX | ✅ Shipped (vision extract → SymPy subset; **dev build** for camera) |
| Full chat-history corpus RAG | ✅ Shipped (`message_chunks`; flag on by default) |
| Full duplex voice mode | 🔎 Physical-device implementation; release validation pending |

Notes: multimodal routes through whichever catalog model supports the modality (vision/image-gen
aliases on OpenRouter). Multimodal calls cost more than text — gated by plan + daily caps
(images, speech).

### Web client

A **web version that reuses this same API** — one backend, multiple clients. Slice 1 is in `apps/web`; later slices are not.

- 🔜 **Shared API + types** — the web app consumes the same HTTP/WebSocket endpoints and
  request/response shapes; eventually extract the `lib/api.ts` types/client into a package both
  apps import. Mobile uses Bearer JWT; the web client uses an in-memory access token plus an
  httpOnly refresh cookie.
- 🔜 **Web-specific swaps** — native Google Sign-In → web OAuth (GIS is in slice 1);
  the `react-native-webview` previews → a real `<iframe>` / native HTML.
  Keep rich-block rendering behind components so only the renderer differs per platform.
- 🔜 **Backend** — add the web origin(s) to `cors_origins` (CORS is locked down by env) and allow
  them on the WebSocket; no other backend change needed.
- ✅ **Approach decided** — separate Vite + React + TypeScript app at `apps/web` (not
  react-native-web of `apps/mobile`). Expo's FlashList/Reanimated/SecureStore/`expo-audio`/
  `react-native-webview` don't port to a browser without a multi-month effort.
- ✅ **Slice 1 shipped** — login (Google Identity Services + dev), chat list (create/open),
  chat view with SSE streaming (`start`/`token`/`status`/`stream_end`/`done`/`error`),
  stop (abort), regenerate, GFM markdown (including tables and images). Source links
  render under the reply; JSON rich fences (graph/chart/places/…) degrade to a short
  label instead of a code dump. Adjacent SMILES + molecule3d share one
  “Chemical structure” label (no 2D/3D viewer yet). No KaTeX/Mermaid/Vega/HTML iframe yet.
  Access token is in memory; refresh is an httpOnly cookie + CSRF (`X-CSRF-Token`) on the
  web origin (mobile stays Bearer + secure-store). Reload bootstraps via `POST /auth/refresh`.
  CORS origin documented in `apps/api/.env.example` — cookie sessions need an explicit
  `CORS_ORIGINS` list (empty `*` disables cookies). Follows the mobile chat-ux-bans.
- 🔜 **Later slices** — rich fences (math/charts/Mermaid/sandboxed HTML preview), Memory/
  settings/attachments/image gen, `packages/api-types` extracted from
  `lib/api/types.ts`, Apple Sign-In on web, prod deploy.

---

## 28. Product catalog (PM reference)

Internal product snapshot for leadership, engineering, design, GTM, and App Store review.
**Status:** pre–public launch on `main`. Supersedes one-off chat summaries when they disagree.

### Mission
Raylem is a **learning app that helps with everything** — not a generic chatbot. It teaches in
ordinary chat (math, physics, chemistry worked step by step, programming, and “teach me…”
lessons) and helps with whatever else comes up (questions, writing, plans, to-dos). Memory of the
user is one feature that makes the help more personal, not the product's identity.

### Strategic pillars
| Pillar | Meaning |
|--------|---------|
| Chat that feels fast | Streaming, stop/regenerate, rich answers, status while working |
| Learn anything | Step-by-step STEM, lessons, scanner, checked answers |
| Memory that helps | User facts + past-chat RAG |
| Utility beyond chat | Schedule, reminders |
| Trust & control | Export, delete account, confirm-before-write cards, quota transparency |
| Monetize fairly | Free tier with limits; Pro for voice and live talk |

### Release plan
| Phase | Scope | Status |
|-------|--------|--------|
| MVP (mobile) | Chat + memory + Schedule + attachments | ~95% code-complete |
| Launch readiness | Provisioning, store builds, landing page, OAuth verification, on-device QA, R2 secrets | 🔜 Future (owner ops) |
| v1.1 | Remaining web slices (rich fences, Memory/settings), locale prose, legal localization | 🔜 Future |
| Next (product) | — | Done (tool loop, scanned-PDF OCR, chat-history RAG) |
| Later | Google Docs, GitHub, code execution, duplex voice, folders / family plans | 🔜 Future |

Notes already on `main` (not waiting on v2): Fly api/worker split ✅, attachment RAG ✅,
chat-history RAG ✅, LiteLLM tool loop **on by default** (ordinary chat skips the pre-stream round) ✅, structured profile ✅,
drawer FTS search (removed 2026-12-05: users scan titles).

### Rich rendering (§4 summary)
| Capability | Status |
|------------|--------|
| Markdown, tables, math, geometry/graph SVG, charts, HTML sandbox | ✅ Shipped |
| Prism.js syntax highlighting | ✅ Shipped |
| Mermaid inline (WebView, dev build) | ✅ Shipped |
| PDF preview in chat | ✅ Shipped (tap card → viewer modal) |
| Collaborative cursors / shared docs | 🔜 Deferred (personal app; no multi-user) |

### Attachments & multimodal
| Shipped | Not done |
|---------|----------|
| Presigned upload, magic-byte validation, daily image cap | Production R2 secrets (future owner ops) |
| Vision routing for images + scanned-PDF OCR (**index job**, not prepare) | — |
| PDF text extract + pgvector RAG **per conversation** | User-wide attachment corpus |
| Chat-history corpus RAG (pgvector top-k, not full transcript) | — |
| Camera math solver (vision extract → SymPy subset) | Virus scan / enterprise DLP |
| PDF inline preview in message bubble | — |

### Voice
| Shipped | Not done |
|---------|----------|
| Live dictation: recorded from the tap, then WebRTC → OpenAI Realtime transcription (`gpt-live-transcribe`) once the call is up, the recording's words first; server-minted secret, one daily slot a take, server hang-up at 45 s + 15 s. Fallback: record → Whisper Large V3 Turbo on OpenRouter for en/es/fr/pt/ru/tr, `gpt-4o-transcribe` for Amharic, `gpt-4o-mini-transcribe` for Hindi, no language and failures (app-language hint, no-speech gate) | Real-phone check of the live path (dev build); Amharic quality on real speech |
| Live talk voice chain (Pro, 60 min/month of audio): phone VAD → server STT → the chat's own turn → sentence-by-sentence TTS (Kokoro / Gemini Flash-Lite), ordered clips, interrupt cancels in-flight TTS. Every voice is on OpenRouter (Gemini too since 2026-12-18): no Google key. | First audio ~3.9 s median (en, 2026-12-15) against a 2 s target: the chat turn's first token dominates; device checks of VAD and iOS barge-in |
| Device TTS + cloud TTS (`POST /speech/tts` lead/rest JSON; each clip counted by its characters against the day's read-aloud allowance, `daily_speech_tts`) | — |

### Cost guards (recent)
| Guard | Free | Pro |
|-------|------|-----|
| Daily messages | 10 | unlimited |
| Daily tokens | 400k | 15M |
| Speech transcriptions/day | 0 (not included) | 100 |
| Speech TTS (Listen) | 0 (phone voice only) | 100,000 characters/day, then the phone's voice |
| AI images/day | 3 | 30 |
| Photo lookups/day | follow messages | 30 |
| Photo / document uploads/day | follow messages | follow messages / 100 |
| Live talk | not included | 60 min/billing month (trial: 10 min) |
| Tavily searches/day | follow messages (one a turn) | 40, then none (no DDG) |
| R1 / smart-chat quota weight | 3.5× token charge | Same |
| Provider $ / user / day (all features) | $0.50 | $5 |
| Global daily spend cap | pauses Free | Pro's own hard cap (3× unless set) |

### Integrations
| Shipped | Not done |
|---------|----------|
| MCP adapters + LiteLLM tool loop **on by default** (not every turn) | Google Docs, GitHub; user MCP servers |
| Google Calendar and Gmail were shipped, then **removed** (§16) | — |

### Future — launch ops (owner, not product code)
1. Cost guards (speech, Tavily, R1 weight) ✅
2. 🔜 Provision Neon, Redis, R2, Fly, EAS
3. 🔜 Landing page + support URL
4. 🔜 On-device QA matrix (iOS + Android)
5. 🔜 R2 production attachments

### Explicitly not v1
Multi-user teams, collaborative editing, video generation, public unauthenticated share URLs,
arbitrary user MCP servers, gamification (XP/badges). **OpenRouter / product aliases are the intended model setup** — not a gap.

**Next (product):** none — tool loop, scanned-PDF OCR, and chat-history RAG are done.

**Future (not implementing now):** launch ops (provision, landing page, on-device QA, prod
R2); Google Docs + GitHub; code execution (beyond the HTML sandbox); duplex voice;
remaining web slices; locale prose + legal bodies; folders / family plans; **user-wide attachment RAG**.

---

## 29. Next actions (product decisions)

Compiled from the ChatGPT-gap review. One concern per PR. Do not treat OpenRouter as a
weakness. No video generation. Native share is enough unless we later decide we want
**public unauthenticated URLs** (we do not have those today).

### Done (this product pass)

1. ✅ **Owned tool loop on** — `mcp_tool_loop_enabled` defaults true. Adapters:
   `web_search`, `sympy` (if math on), `image_gen` (if image gen on),
   `search_image` (if image search on). Heuristic SymPy still runs. Web search is
   the owned tool loop (source chips + wrap); a skipped `web_search` still runs
   one cached search. Add Docs/GitHub later as owned tools — not user MCP servers.
2. ✅ **Scanned-PDF OCR** — text-layer extract on prepare (no vision); pages with no
   usable text layer (an empty PDF's, a mixed PDF's scanned pages) render → `vision-chat`
   on the **index job** (20 pages / 200k chars, not 500
   vision calls) → same excerpt + chunk/embed RAG. Coverage is stored; the prompt
   prefix uses those ceilings. No second pipeline.
3. ✅ **Chat-history semantic RAG** — `message_index` after finalize; top-k at turn
   start excluding the recent window. Golden Rule 3: never dump the full transcript.
4. ✅ **Reply-quality Lane 2** — “yes/go” follows the prior offer; requested length
   and type beat keyword templates; one question when an email has no purpose or
   a real-data chart has no numbers.
5. ✅ **Reply-quality Lane 3** — interrupted streams are marked incomplete; file
   excerpt/page caps are disclosed to the model; image follow-ups rehydrate prior
   photos; frozen table rows share height; grouped bars keep their offset. No new
   cards, chips, or surfaces.
6. ❌ **Editing a drafted email in its card** — removed (owner, 2026-12-28), with its Gmail
   button: the email card shows the draft and copies it, as the message card does.
7. ✅ **Advice memory on ordinary phrasing** — “I need a quick dinner tonight”
   and “plan a workout for me” load the same memory-only path as
   “what should I eat” / “recommend a workout”.

### Future (not implementing now)

- Launch ops: provision Neon / Redis / R2 / Fly / EAS; landing page + support URL;
  on-device QA (iOS + Android); production R2 secrets.
- Google Docs, GitHub (owned integrations).
- **User-wide attachment RAG** — chunks stay per `chat_id`; later turns in that chat only.
- Full duplex live voice (talk over playback without tapping).
- Code execution beyond the sandboxed HTML/chart WebView.
- Web client (same API).
- Locale prose + legal page bodies.
- Public share URLs only if we explicitly want unauthenticated read links.
- Folders, family plans, response-cache / prompt-budget UI, user-tunable routing.

### Not doing

- Video generation.
- Custom GPTs / arbitrary user MCP servers as the way to “make tools strong.”
- Calling rented models a product gap.
