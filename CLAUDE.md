# CLAUDE.md — Raylem (learning app)

A mobile learning app that helps with everything: learn any subject (maths, physics and chemistry worked step by step) and get help with questions, writing, plans and to-dos; memory of the user's preferences and context is one feature, not the product's identity (owner, 2026-11-30: never pitch it as "the AI that remembers you"). Mobile = Expo React Native. Backend = FastAPI. Models routed via LiteLLM. This file is the **engineering map** (rules, layers, catalog, seams). Product status lives in [FEATURES.md](./FEATURES.md). Architecture migration: [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md). Math: [docs/math.md](./docs/math.md) (tutoring roadmap: [docs/MATH_TUTORING_TICKETS.md](./docs/MATH_TUTORING_TICKETS.md)). Physics: [docs/physics.md](./docs/physics.md) (interactive scenes roadmap: [docs/INTERACTIVE_SCENES_TICKETS.md](./docs/INTERACTIVE_SCENES_TICKETS.md)). Chemistry: [docs/chemistry.md](./docs/chemistry.md). Making math/physics/chemistry true peer subjects at the type level: [docs/SUBJECT_SEPARATION_TICKETS.md](./docs/SUBJECT_SEPARATION_TICKETS.md) (complete: `PhysicsIntent` is a peer of `MathIntent`). Engineering standards (layers, subject isolation, size limits, CI gates): [docs/ENGINEERING_STANDARDS.md](./docs/ENGINEERING_STANDARDS.md). Structure work from the 2026-10-31 review (chat's modules below it, one decision per turn, a subject registry, the phone's thread owner), each proven to change no behaviour: [docs/STRUCTURE_TICKETS.md](./docs/STRUCTURE_TICKETS.md). Reading a question with a model: the model writes it down as maths, the server checks and solves it (physics, any wording and language): [docs/FORMAL_READER.md](./docs/FORMAL_READER.md); the catalog-law experiment it replaced: [docs/MODEL_READER.md](./docs/MODEL_READER.md). Live talk's voice chain: [docs/LIVE_TALK.md](./docs/LIVE_TALK.md). Launch: [docs/PRODUCTION.md](./docs/PRODUCTION.md), [docs/SCALING.md](./docs/SCALING.md), [docs/QA_MATRIX.md](./docs/QA_MATRIX.md), [docs/ROLLBACK.md](./docs/ROLLBACK.md). Security: [SECURITY.md](./SECURITY.md).

**This is not a week-one MVP.** Approximate size (app code, excluding generated/`node_modules`):

| Tree | Lines | Notes |
|------|-------|-------|
| `apps/api/app` | ~315k Python | ~600k with tests |
| `apps/mobile` | ~143k TS/TSX | ~277k with tests; vendor inlined separately |

Do not review or extend the app from the historical MVP screen list. Use **Domain catalog** and **Seams**.

## Golden Rules (read first)

1. **Never put provider API keys in the mobile app.** Keys live only in the backend `.env`. The app talks only to our API, with one exception: the WebRTC audio of live dictation (the composer mic) and of live talk's transcriber flows between the phone and OpenAI, for transcription only. Each offer goes through our API (`POST /speech/dictation/connect`; live talk's `listen_offer` on its socket; `apps/mobile/features/speech/model/realtimeSdp.ts`): the server opens the call with a short-lived client secret it mints and keeps, so no OpenAI key or secret reaches the phone, and the server can hang the call up itself (`modules/speech/dictation.py`, `modules/speech/live_listen.py`). Everything else of live talk (the turn's words, the spoken reply, a recorded clip) goes through our server (`/ws/live-talk/{chat_id}`).
2. **Use product model aliases, never provider names**, in app/business code: `free-chat`, `smart-chat`, `title-model`, `memory-model`. Alias → provider mapping lives in `models/model_catalog.py` (runtime availability: `services/model_health.is_available`) (LiteLLM calls go through `gateways/litellm_gateway.py` and the completion gateways, all over one provider seam, `gateways/provider_call.py`, which tests fake).
3. **Never send full chat history to the model.** Build context from injected memory, the chat's running summary, and the history window only: every message after the summary's edge verbatim while they fit (32k tokens, `context_token_budget`; 80 rows, `history_max_messages`; `modules/chat/prompt/prompt_context.load_anchored_history`). The compress job folds the oldest into the summary only once they pass the fold trigger (24k tokens or 64 messages), back to 12k tokens / 24 messages (`context_window.FoldRule`), so a chat's history starts at the same message from fold to fold and a provider's prefix cache serves it. Past the budget the prompt slides: the newest of the readers' 20 rows (`recent_message_window`) the budget keeps, plus up to 10 trimmed rows of the unsummarized gap before them (`UNSUMMARIZED_GAP_MAX_MESSAGES`, `modules/chat/prompt/prompt_window.py`). The summary is capped on its own (`SUMMARY_MAX_CHARS`). `python -m app.tests.behavior.context_cache_eval sim` measures what a policy costs and how much of it is cacheable; `… logs` reads the provider's cache hits from `turn_cost` log lines.
4. **Topic generation, memory extraction, and other post-turn work are best-effort background jobs.** They must never raise into the chat request path or block streaming. A queued document scan has a bounded exception to the wait rule (chat loop, step 4). Enqueue from `modules/chat/post_turn.py` via `core/jobs/`.
5. **No arbitrary code execution — one sandboxed exception.** Code in messages is rendered/highlighted only, with a single exception: **HTML/CSS/JS may be previewed in a sandboxed WebView** (and charts/diagrams rendered from model output). Never execute Python, shell, or any other language, and never run code anywhere except inside the isolated preview WebView (no app token is ever exposed to it). The preview WebView requires a dev build — it does not work in Expo Go.
6. **All LLM structured outputs are validated with Pydantic** before they touch the DB.
7. **Symbolic math runs server-side only (SymPy), and never on the event loop.** Solves and the maths, physics and chemistry readers run in the SymPy process pool (`core/sympy_executor.py`); a turn reads its message there once and keeps the answers (`core/readings.py`; the test suite fails on SymPy or a reading run on the loop). Math lives in `modules/math/`. Physics is a peer subject in `modules/physics/`, not a corner of math. The mobile app renders verified results and structured `geometry` / `graph` / `simulation` fences — it never solves equations on-device, and a `simulation` scene is a *sampled path* it walks, never motion it re-derives. One exception, a typing preview: while the math keyboard is open the composer works out a draft made only of numbers (`3+1×2` → `= 5`, `apps/mobile/lib/math/live/`) and shows the value under it: both branches of one ± written out (`2 − 1 = 1`, `2 + 1 = 3`; with two or three signs, the distinct values), and "undefined", translated, for a value with none (`1÷0`, `tan 90°`, `log 0`); a letter, an equation, a comparison (`2<3`, `2+2=4`: the server says true or false), calculus or a value that is not real (`√−4`) is not worked on the phone (a comma in a number, `1,000`, shows nothing): a moment after the last key the row asks the server (`POST /math/calculate`, `modules/math/calculator/`: every symbol read or no answer, no model, no quota) and stays empty when it has none (one `=` closing the draft asks for its value, as a calculator's = key does: `3+4=` → `= 7`), and Send still asks the server, whose checked answer the chat keeps. `docs/fixtures/live_answer_cases.json` holds the phone and the turn to one value (`test_live_answer_fixture.py`, `liveAnswerFixture.test.ts`). Pipeline map: [docs/math.md](./docs/math.md).

## Service Overview

**What it does:** authenticated users chat with LLMs; the app persists chats, auto-generates titles, injects structured personal memory, and layers productivity (to-dos and reminders: chat reads them, the To-do screen writes them) plus rich rendering. Raylem does not connect to calendars or email inboxes.

**Domain concepts:**

- **user** — signs up and signs in with Google, Apple, or an email and a password (`modules/account/email_password.py`; owner, 2026-12-29), the last by "Continue with email"; the login screen first asks "Sign up" or "I have an account". A code is emailed only for a forgotten password (`modules/account/email_code.py`), never at sign-up or sign-in, so an address is proven only by its code or by the provider that owns it, and either ends what a stranger who typed it had. One store-review account has its own configured password (`modules/account/review_login.py`); editable profile + preferences; `plan` (`free` | `pro`: one paid plan, billed monthly or yearly in the store, with a 3-day free trial; the server never sees the period) is driven by RevenueCat. What a plan includes and its numbers are decided in one place, `modules/billing/entitlements.py` (`can_use`, `allowance`); every number is a setting in `core/settings/plans.py`.
- **chat** — a conversation; has an auto-generated title. A chat titled from a turn with nothing to name yet (a greeting, thanks, or a request with no subject in any language: Greeting; a vague caption beside a photo or file: Photo or File) is titled again by a later turn with a subject, never over the user's rename (`modules/chat/title_placeholder.py`). A name the title model writes in another script than the user's own words (unless in the app's language, or the words are only maths or a photo), as a bare result or as a sentence is refused for the user's own words (`modules/chat/title_quality.py`). A message that is only maths keeps a model title that says what is asked ("Derivative of x³"); when the model only copied the maths, or its title is refused, the server names it, a verb in the app's language with the maths as characters ("Solving 3x = 3", never a copy or LaTeX); beside any words of the user's, theirs name it (`modules/chat/title_maths.py`).
- **message** — one turn (`user` | `assistant` | `system`).
- **memory** — one retrievable fact per row (`status` `active` | `superseded` | `muted`; `muted` is the server's own state, recheck's verdict: the Memory page lists only active facts and has no Mute or Unmute, `GET /memories/documents` and `GET /memories` return only them, and `PATCH /memories/{id}` takes text only (owner, 2026-12-05); Clear page, Reset memory, account deletion and a forget still erase a muted fact, the export holds it, and the user's own "remember" of it uses it again), cap 150 active (at the cap nothing new is saved, learned or asked, and the Memory page and a “remember” reply say memory is full; nothing saved is pushed out). What the user is doing now fades (owner, 2026-12-11): a recent-work, schedule, goals or side-projects fact no message of theirs has said again for 60 to 180 days (the message's chat-history vector within 0.30 of the fact's) is superseded by the worker's hourly retention cycle; a forget still reaches it, and said afresh it is saved again (`modules/memory/fading.py`). `topic` files each fact into a Claude-style page, one of a fixed list (`modules/memory/topics.py`: You = profile, preferences; Topics = interests, tech-stack, schedule, recent-work, goals, side-projects, notes); there is no page per subject (owner, 2026-11-28): the model is offered no other topic and any other it writes is none, and a fact still filed under an old area (`area:<slug>`) reads under notes until `recheck` files it (`modules/memory/refile.py`; the old pages' `memory_areas` table was dropped in migration `0141`); `type` (`profile` | `preference` | `project` | `fact` | `focus`) follows the topic and sets prompt priority. Sensitive topics are neither saved nor used unless the user said “remember” (or wrote the fact by hand) or the Include sensitive topics switch is on: off for every account (owner, 2026-11-30, migration `0142`), and turning it off stops using what was saved while it was on, on every read, the whole store and live talk included, and in the memory model's input (`memory.facts.without_unasked_private`). Extraction is post-turn and reads the chat before the unread lines as context; every fact it saves quotes the user's own words, which the server finds in a line it read (that message is the fact's `source_message_id` and the words its `source_quote`: deleting the fact drops the past-chat snippets of that message, of the reply to it and those that say the quote, `modules/memory/erase.py`) and holds to the fact, and only what the user states about their own life is kept, never a question, a request (nor what a request for writing hands over: "write my landlord an email about the broken heater" saves no heater, `turn_reading.writing_kind.writing_ask_start`) or a told story, nor a statement about a place, a thing or the world with no part of them in it ("Lake Tana gets muddy in winter"; the model labels each fact `about` user, world or app: Raylem itself or their account in it, "bini is just the account thing", is not theirs either) (`modules/memory/grounding.py`); and two more reads of each new fact's own sentence drop one both call passing (a mood, a want of the moment, a dare or a jab; ongoing work or study lasts) and hold one both call sexual to the sensitive-topics rule, and drop one both call about the app rather than their life (the name or username it shows, its settings, who set it up, what they think of it; their name, reply wishes and building Raylem stay theirs) (`modules/memory/lasting_facts.py`). A fact that answers one question about the user (`slot`: home, job, school, …) replaces every older one in that slot; the model's slot is kept only when the fact's own sentence answers it, its quote holds the answer and not just the question ("my name" states no name), and a gender, age, religion or relationship is said in the first person (`modules/memory/slots.py`). And a new fact that says an older one again in other words replaces it (`memory_near_duplicate_similarity`). `python -m app.modules.memory.recheck` reads one user's saved facts again: by default it mutes only a fact two reads of its own sentence both call about the world (`modules/memory/world_facts.py`) or about the app (`lasting_facts.py`), labels private one two reads call sexual, and files old area facts under the fixed topics; the quote checks above, and muting a fact the lasting reads call passing, hold a saved fact only with `--strict` (on real data they muted true facts, 2026-11-30 and 2026-12-06). A one-time `memory_history_scan` reads recent chats, only adds missing facts, and skips lines older than the user's last hand edit (`users.memory_edited_at`) or than memory's last turning on (`users.memory_on_since`). What a chat line tells memory (remember, forget, reset, correct) is `modules/memory/commands.py`; "stop mentioning my job" (the user's own thing, said to last, in no writing request) is a forget and deletes the fact (owner, 2026-12-05), and one that names nothing saved only leaves it out of the replies, cutting nothing off; a forget is done before the reply, which says only what was removed (`modules/memory/chat_command.py`, also under the spend cap, by the user's own words; a line naming a removal the rule's words miss is the Decider's to call a forget, its "stop bringing it up" choice included, `modules/chat/decision/forget_read.py`); a turn said before a forget, or before a delete on the Memory page, is not indexed for recall after it; a forget waits for the last turn's memory pass, which gives way to it (`modules/memory/locks.py`), and cuts off every line before its own, so the "remember …" it undoes is never read again; a forget holds: its line is kept (`modules/memory/forget_asks.py`, Redis, newest 20, 400 days), the memory model reads it, a new fact two reads call a passing restatement of it is not saved (one stated as news, or asked to keep, is, and ends the hold, `pass_reads.py`), and past-chat blocks carry it to the reply (a private matter's line never); a deleted fact's replies naming it by two whole names leave the recall index (`erase.py`); a model delete must quote the user (a model's "mute" is read as a delete), names a fact exactly and is dropped in a told story; consolidation merges two facts only when the model says they say one thing and the server's checks agree; which facts a turn reads (a store of up to 15 facts whole, `memory_whole_store_max_facts`; else query, profile, everything (a line the Decider reads as asking what Raylem knows about the user, `modules/chat/decision/self_read.py`, every fact up to `memory_self_max_chars`), the work scope for programming turns, or the ambient scope, no query embed, for any other turn but a greeting or homework) and the notes for memory off or unavailable are `modules/chat/prompt/prompt_memory.py`. Memory off means no personal recall, chat-history RAG included.
- **model alias** — product-level model name mapped to a provider by the gateway.
- **quota** — per-user daily chat messages (Free 10; Pro unlimited, `daily_messages` None), with a token budget behind them as a cost guardrail (Pro's only daily stop). Free counts only its messages: its photo and document uploads, web searches and photo lookups follow them (`follow_messages`: a chat upload needs a message left, a turn's search or lookup is covered by its message, one search a turn: the read's search and the reply's own call share one budget, `web_search.turn_search_budget`; the money card's rate lookups take its reservation but search beside it, `web_search.side_search_budget`, each answer kept for every user, `money.rates`, and so does the one look for a linked file that is missing, `tool_loop/source_request.py`, so such a message may make two searches; a lookup turn takes its message, and a turn whose search reached a provider, or that sends a PDF that may be OCR'd, keeps it); Free keeps 3 AI images a day. Pro's photo uploads follow its messages too; Pro counts 40 web searches (past them a turn searches nothing, no DuckDuckGo; the reply says they reset tomorrow), 30 images, 30 lookups, 100 documents, 100 scanned-PDF OCRs and 100 transcriptions a day; read-aloud in the natural voice 100,000 characters a day, counted per clip the server serves (past them the phone's own voice reads), and live talk 60 minutes a billing month (a trial: 10 in all), counted from the call's audio: the user's speech and the reply spoken (`services/quota/live_talk.py`). Every upload is held to 10 MB and the Library total (400 MB / 4 GB) at presign, one presign at a time per account. Behind every feature, dollars (`modules/billing/entitlements.py`): each user's own daily ceiling (Free $0.50, Pro $5) stops that user only, and `DAILY_GLOBAL_SPEND_USD` pauses Free while Pro runs to its own hard cap (3× unless set), with alerts at 50/80/100 % (`services/quota/spend.py`). Owner's limits, 2026-11-24 and 2026-11-30 (`core/settings/plans.py`).
- **todo** — a lightweight task the user tracks; optionally linked to a chat.
- **attachment** — an uploaded image/file (R2 in production) with extracted text chunked into `attachment_chunks` for retrieval.
- **push token** — a registered Expo device token for to-do reminders and the engagement pushes (an answer ready after the phone left; a nudge back after 2–4 quiet days: the next lesson, the last reply's follow-up question, the last chat; `modules/notifications/engagement*.py`, rules in `engagement_rules.py`; no model call). Reminders are push only: there is no reminder email (welcome, Pro receipt and the new-password emails, a code or the no-account note, `modules/account/email_code.py`, are the only emails).

**Rich rendering:** markdown, tables, math, callouts, code highlighting, sandboxed HTML/CSS/JS preview, charts (Vega), Mermaid, geometry SVG, native Skia math graphs (SVG fallback), physics scenes, free-body diagrams, circuit schematics, ray diagrams, waves, electric field lines and a wire's magnetic field circles (`simulation`, schema v2: [docs/physics.md](./docs/physics.md#pictures)), chemistry (SMILES), lesson cards (`quiz` with Check answer, `array` index boxes, `steps` flow: a box per step joined by arrows, for a lesson's or a how-to's steps), money `calculator` cards (sliders the phone redraws from the server's formula trees, `docs/money.md`), clarifying questions (`clarify`: tap choices, the first one picked; the card's button sends them as the user's message), and names to look up (a place, product, book, app, course or event the reply recommends) as blue links (no underline) the model marks and the server places: the name's own site from the turn's results, else Maps, else a search (`modules/chat/name_links.py`). Fence identity lives in `apps/mobile/lib/fence/registry.ts`.

**Owned tool loop, on by default:** module-owned adapters (`web_search`, `sympy`, `generate_image`, `search_image`, `recall_chats`) register through `gateways/mcp/` and run via `modules/chat/tool_loop/`. `mcp_tool_loop_enabled` defaults to `true` (it is the loop's kill switch: off, nothing searches). Heuristic SymPy still runs before the stream. Models decide when to search, never a word rule: a fast read of each message as the turn loads (Perplexity's Decider, `modules/chat/decision/decider_read.py`, with the text read `modules/chat/decision/turn_decision.py` writing the search query; it also decides Auto's lane and thinking: `chat/decision/decided_turn.py`) and, when its answer depends on facts that change, its query is searched before the reply; when it answers that nothing changes, the reply's call carries no `web_search` (one decider); only when the read gives no answer in time does the reply's model call carry it (`tool_loop/reply_calls.py`, `reply_search_tool_enabled`), and the tool's description says when (`modules/web_search/tool.py`). `app/tests/behavior/search_need_corpus.json` labels ~140 turns that need a search or don't; `search_need_eval.py` measures both models on it. The model answers, or searches and answers in a second call. With memory on it is also offered `recall_chats` (`modules/memory/recall_tool.py`), so the model, not a phrase list, decides when a turn searches the user's earlier chats. See `docs/math.md` and `FEATURES.md` §16.

**Not in scope (v1):** execution of non-web code or execution outside the sandboxed preview WebView; multi-user/teams; full duplex voice (live talk is turn by turn: its stop button interrupts it, and on iOS speaking over it does); arbitrary user MCP servers. Attachment RAG, chat-history RAG, and live talk (Pro, minutes per billing month) are shipped. `apps/web` is slice 1 only (login + chat SSE); remaining web surfaces are deferred.

## Architecture

Monorepo:

```
recall/
  apps/
    mobile/        # Expo React Native — app/ routes + features/ product ownership
    api/           # FastAPI — modules/ product ownership + shared infrastructure
    web/           # Vite slice 1: login + chat SSE (not react-native-web)
  docs/            # math.md, chemistry.md, PRODUCTION.md, QA_MATRIX.md, ROLLBACK.md
  CLAUDE.md
  FEATURES.md
  SECURITY.md
```

Backend ownership (`apps/api/app/`) is a modular monolith: every product domain is a module
under `modules/`. Only the legacy admin, health and legal routers stay in `routers/`:

```
app/
  main.py              # app factory, middleware, router registration
  worker_main.py       # Fly worker: jobs + schedulers (no public API)
  worker_health.py     # worker liveness probe
  modules/             # product domains; one owner each
  core/                # application infrastructure; must not import modules
  gateways/            # external systems; must not import modules
    mcp/               # adapter protocol + registry (not the adapters)
  repositories/        # shared persistence still used while domains migrate
  routers/             # legacy HTTP until that domain is a module
  services/            # leaves several owners share (quota, time, STEM text); not one module's code
    formal/ law_binding/ part/ quota/ stem/ subjects/ text/ time/
  exceptions.py        # shared domain exceptions
  models/              # orm/ (SQLAlchemy) + schemas/ (Pydantic: HTTP, math/, tools)
  background/          # job handlers + periodic schedulers
    handlers.py        # job-type → handler register (imported at startup)
  content/             # static legal copy
  tests/               # ~39k
```

A module may import another module only through that module's public files
(`api`, `schemas`, `service`, `crud`, or the package surface). Repositories
and extractors stay inside the owning module. Do not rename `core/` or
`gateways/` to `platform/`.

### Transaction ownership

- Services own multi-step database units. They call repository writes with
  `commit=False`, commit once after every write succeeds, and roll back the
  service-owned transaction on failure.
- Repository write functions keep `commit=True` only as a compatibility default
  for standalone single-operation callers. With `commit=False`, they may flush
  to materialize IDs or constraints but must not commit or roll back.
- Cache invalidation, job enqueue, and other external side effects happen after
  the owning service commits. Slow provider calls should run outside an open DB
  transaction; a workflow may therefore use separate short transaction phases
  (for example, memory text then embedding writes).
- A caller that explicitly passes `commit=False` to a composable service owns
  both the eventual commit and rollback. Do not add a generic unit-of-work layer
  unless repeated concrete workflows require more than these boundaries.

**Streaming:** WebSocket (`modules/chat/transport/ws_api.py`) preferred (stop-generation); SSE fallback (`modules/chat/transport/stream_api.py`). Both share `modules/chat/transport/stream_events.py` for `done` / `error` payloads. A cancel message aborts the active LLM task; over SSE the Stop is `POST /chats/{id}/stream/stop` for the stream the phone named (`modules/chat/transport/sse_stop.py`). A dropped connection on either is no Stop: the reply finishes and saves.

Mobile chat composition: `ChatScreen` wires the thread (`useChat`), navigation/history
(`useChatRouteLoader`) and titles (`useChatTitle`) independently. First-reply notifications
carry their chat ID, first user text or attachment marker, and stream-title flag
(`model/firstReply.ts`); title handling never reads the thread through the route loader.

**Clients & the API contract:** the backend is a client-agnostic HTTP/WebSocket API with JWT auth. Mobile uses Bearer + `expo-secure-store`. `apps/web` uses an in-memory access token plus an httpOnly refresh cookie. Keep `apps/mobile/lib/api.ts` the **barrel** over `lib/api/*.ts` (single network boundary for mobile). Rich-block rendering should stay swappable; only platform bits differ per client.

Mobile's API response types live in `apps/mobile/lib/api/contracts.ts`. Its public
`lib/api/types.ts` re-exports them and extends the response message with device-only rendering
and optimistic state. Plan and source-link helpers use the same response declarations.

## Domain catalog

What exists in code today. Product caveats: FEATURES.md.

| Domain | API | Mobile |
|--------|-----|--------|
| Auth / account | `modules/account/` (HTTP `/auth`: sign-in, sessions, profile, export, delete); per-request token check in `core/access_tokens.py` | `features/auth/` (login), `features/account/` (settings screens); `app/login.tsx`, `app/settings/*` routes only |
| Chat history | `modules/chat/` (HTTP `/chats`) | drawer history; `features/chat/api.ts` |
| Chat stream | `modules/chat/` (`transport/ws_api.py` WebSocket, `transport/stream_api.py` SSE; `transport/stream_entry.py`, `turn_deps.py`, `turn_prep/`, `transport/stream_pipeline.py`, `transport/stream_paths.py`, `finalize/finalize_passes.py`, `turn_settle.py`, `post_turn.py`; a picture or photo lookup turn saves through conversation's `turn_record` and chat's `finish_turn`; a live talk turn is the chat's own streamed turn, `transport/spoken_turn.py`) | `features/chat/` (`screens/ChatScreen.tsx`, `hooks/useChat*.ts`, `components/`, `model/` stream, socket and cache); `app/index.tsx` route only |
| Memory | `modules/memory/` (HTTP `/memories`, `/memories/documents`, `/memories/instruct`) | `features/memory/`; `app/memory/` routes only (list + `[key]` page) |
| Models / quota | `models/model_catalog.py`, `services/quota/`; the plan's pool in `modules/billing/plan.py`, Auto's pick and the reasoning pass in `modules/chat/model_routing/` (the turn's read decides them, `decided.py`; word rules only without it) | (none: nobody chooses a model; every message is sent on Auto (owner, 2026-12-27)) |
| Clarifying questions | `modules/chat/clarify_card.py` (the `clarify` card checked at finalize), `clarify_turn.py` (history line, the turn after a card), `prompt_constants/clarify.py`; [docs/clarify.md](./docs/clarify.md) | `components/rich/ClarifyCard.tsx` (the card), `lib/clarify/clarifyCard.ts` (the sent message, read back onto its card) |
| Follow-up questions | `modules/chat/related/related_prompts.py` (after `done`; rules in `related_questions.py`; the old `/suggestions` routes, job and table are removed) | `features/suggestions/` (`RelatedPromptLines`) |
| Todos / reminders | `modules/todos/` (HTTP `/todos`, the To-do screen's only writer; chat and live talk only read to-dos (owner, 2026-11-27): a read is answered from the rows, the turn's read saying which message only asks that (`modules/chat/decision/beside_questions.py`; `read_asks.py`'s word rules when it has no answer) + `reading.py`; an ask to add or change one, in any language, gets the server's line and the Open To-do button, `write_asks.py` + `chat_language.py`; a reply saying one changed becomes that line, `reply_claims.py`, and an offer to set one goes, `reply_offers.py`; chat side `modules/chat/finalize/finalize_todos.py`) | `features/todos/` (`TodoLinkButton`); `app/todos.tsx` route only |
| Home | (none: the phone builds it) | `features/home/`; a translated two-line greeting (“Hi, Bini” and a question that turns every four hours, `homeGreeting`) + one overdue reminder, from the to-dos it already holds; for an account that has never chatted the message box types examples of what to ask ("Teach me calculus"; `features/chat/hooks/useTypedExamples.ts`, `features/chat/model/firstRun.ts`), until it chats; a new account's first home opens the tour once (`features/tour/`: scan, calculator, ask, played by the app's own parts with Raylem's recorded replies) |
| Attachments + RAG | `modules/attachments/` (HTTP `/attachments`) | `features/attachments/`; `app/gallery.tsx` route only |
| Conversation (chats and messages) | `modules/conversation/` (the rows chat writes and other modules read: `history.py` reads, `service.py` writes, `turn_record.py` a turn chat did not stream; its repositories stay private) | (drawer and thread, through chat's `/chats`) |
| Turn reading (what a message says) | `modules/turn_reading/` (the pure readers: a confirmation, a light turn, a locale cue, code, a chart, a lesson step, a school exercise, a writing request; no IO, no prompt text; `turn.TurnReading`, the turn's one reading, and `plan`, its requests). Every module, chat and the subjects included, asks these and never chat; `modules/chat/prompt_constants/` keeps only the copy they choose between | (none) |
| Chat-history RAG | `modules/conversation/history_rag.py` (snippets in `modules/conversation/chunks_repository.py`), `background/message_indexing.py`; read before the reply on plain recall wording (`modules/chat/prompt/prompt_memory.py`, `recalls_shared_past`), otherwise when the reply's model calls `recall_chats` (`modules/memory/recall_tool.py`) | (prompt inject only; no extra UI) |
| Image gen (every plan, daily cap) | `modules/images/` (HTTP `/images/generate`; `/images/intent` answers what a composer send is: `intent.py`'s words find a candidate, the turn's read decides, `modules/chat/picture_ask.py`; a painting the read asks for that the words miss, in any language, is painted beside the reply, `modules/chat/painted_ask.py`) | `features/images/`; composer send only, when `/images/intent` answers a picture (`features/images/model/imageIntentPrefilter.ts` only decides whether to ask) |
| Reference-photo lookup (free+Pro) | `gateways/image_search_gateway.py` (Tavily), `modules/images/` (`search`, `lookup_intent`, `search_tool`, `answer_photo`: a photo above an answer about something worth seeing) | `features/images/`; a lookup is a chat send, done only when the turn's read says photo (`modules/chat/drawn_picture.py`) |
| Speech STT/TTS + live talk | `modules/speech/` (HTTP `/speech`; live dictation `dictation.py`, `dictation_api.py`; Listen, a reply played aloud, by the text's own language `services/text/text_language.py`, through one seam `service.speak_with`: the engine per language is a setting, `speech_tts_engine_by_language` (Kokoro on OpenRouter for en/es/fr/hi/pt, Gemini 3.8 Flash-Lite TTS `gateways/gemini_speech_gateway.py` for ru/tr/am and unclear text), backups `ROUTING.read_aloud_backups`; reply voices `models/voice_catalog.py`, one voice for Listen and live talk. Live talk is a voice chain on the socket `/ws/live-talk/{chat_id}` (`live_socket.py`, `live_turn.py`; `docs/LIVE_TALK.md`): the user's words, written as they speak by one OpenAI transcription session for the call (`live_listen.py`, the dictation model, opened by the server; owner, 2026-12-17) or, without it (the default), the turn's own sound, sent up at each short pause and transcribed there (`live_early.py`, `service.transcribe_audio`; a recorded clip where the phone cannot stream its mic), answered by the chat's own turn (`chat.run_spoken_turn`, voice note `modules/chat/prompt_constants/voice.py`; on Auto's everyday lane with thinking off unless it is maths, physics or chemistry, the `spoken_turn` setting), cut into sentences as it streams (`sentences.py`), said as words (`spoken_reply.py`) and spoken in order, several at once (`speech_queue.py`)) | `features/speech/`; composer mic (records from the tap, then a live WebRTC call takes the mic, `model/liveTake.ts`, `model/liveDictation.ts`; recorded clip in Expo Go) and live talk (the phone's VAD on the transcriber's WebRTC mic, `model/liveListenEar.ts`, or on `expo-audio`'s live microphone, `model/liveStreamEar.ts`, what was said going up at each pause to be transcribed early, or its recording, `model/liveEar.ts`; the socket, an ordered playback queue; a stop button, or speaking over the reply: every phone with the transcriber, Android without; full screen, a tap on the face shows the chat and the words as they are said) |
| Web search | `modules/web_search/` (`public_sources.py` reads a page or file the user links), `gateways/web_search_*.py` | source chips under replies |
| Math (SymPy) | `modules/math/` (`match/`, `tools/`, `solve/`, `fence.py`; the SymPy process pool is `core/sympy_executor.py`). Lessons, check my work (`work_check`); a word problem (prices, proportions, rates, percents of an amount, ages) is no rule on its words: a model writes it down beside the reply and the server solves it (`formal_read.py` over `services/formal/`, a sum of money in the currency the question writes, `services/formal/money.py`) | `MathText` / `MathView` / `geometry` / `graph`; scanner `features/scanner/` (camera, crop; Send sends the photo, the turn reads it; the General tab's Ask only attaches it to the composer, no caption) |
| Physics | `modules/physics/` (`catalog/`, `extractors/`, `solvers/`, `extract.py`, `solver.py`, `block.py`, `direct.py`); its law-catalog engine is shared in `services/law_binding/`; a question the solvers miss is written down as maths by a model and solved by the server (`formal_read.py`, `services/formal/`, adapter member `formal`) | same fences; `simulation` scenes (`components/rich/SimulationBlock.tsx`) and diagrams (`components/rich/diagrams/`: circuit, rays, wave, field: the lines a reply describes and the server traces, `modules/physics/field_lines/`, or a wire's field circles its solve draws, `modules/physics/solvers/wire_field.py`); the scanner's physics tab |
| Chemistry (typed solvers / RDKit / PubChem) | `modules/chemistry/` (`catalog.py` is the one operation list; `extractors/` and `solvers/` by topic, run in `registry.py` order; `binding.py` + `laws.py` on the shared `services/law_binding/`), `modules/chemistry/schemas/`, `gateways/pubchem_gateway.py` | `lib/chemistry/` (shared with markdown); smiles-drawer 2D + native-first Skia `molecule3d` |
| Push / email out | `modules/notifications/` (reminder pushes `push.py`; engagement pushes `engagement.py`, its rules, copy and Redis records `engagement_rules.py`, `engagement_copy.py`, `engagement_state.py`; welcome and receipt email), `background/*scheduler*` | `features/notifications/` (push token, registration, Android channels, a tapped push's chat and question `features/notifications/model/engagementPush.ts`, `features/notifications/model/pushedQuestion.ts`); notification settings |
| Billing | `modules/billing/` (`entitlements.py` plan policy, `revenuecat.py` webhook, `subscription.py` REST sync; HTTP `/webhooks/revenuecat`), `gateways/revenuecat_gateway.py` | `features/billing/` (RevenueCat `model/purchases.ts`, `components/UpgradeSheet.tsx`), `lib/plan.ts` |
| Product analytics | `modules/analytics/` (HTTP `/analytics`; events persist through the shared `repositories/product_events.py`, which account export also reads) | `lib/api/analytics.ts` (metadata-only events; never prompts) |
| Data charts (the user's own numbers) | `modules/charts/` (`read.py` the chart read, `grounding.py` every label and value held to the user's words (an unnamed list numbered 1 to n, a rest of a total worked out), `build.py` the contract's shapes, `model_chart.py` a model chart read back for the same check); chat side `modules/chat/chart_turn.py` (started beside the reply, the `data_chart` finalize pass); which turns: `modules/turn_reading/chart_data.py`, and a line holding the user's numbers the turn's read calls a graph (`chart_turn.start_chart`) | `chart` fence (`lib/chart/`), unchanged |
| Money (loans, card payoff, savings) | `modules/money/` (`catalog.py` products as data, `read.py`, `solve.py`, `rates.py` today's average from one checked web search, `note.py`, `fence.py` the `calculator` card; chat side `modules/chat/turn_prep/money.py`, `modules/chat/finalize/finalize_money.py`); formulas as trees in `services/law_binding/expression.py`. See `docs/money.md` | `components/rich/` (calculator card with sliders) |
| Link preview | `modules/link_preview/` (HTTP `/link-preview`; SSRF-safe fetch in `gateways/safe_fetch.py`) | `components/markdown/LinkPreviewCard.tsx`, `lib/links/preview.ts` |
| Shared links | `modules/sharing/` (HTTP `POST /chats/{id}/share`, `GET` and `DELETE /chats/shares`, the public copy `GET /shares/{id}`; `public_api.py` the page `GET /s/{id}`, its assets and the `/.well-known/` app-link files; `snapshot.py` what a link keeps, `page_markdown.py` its escaped markdown) | `features/sharing/` (`model/shareChatLink.ts` the chat menus' Share, `screens/SharedChatScreen.tsx` the read-only `app/s/[id].tsx`); `features/account/screens/SharedLinksScreen.tsx` (Settings → Data controls → Shared links) |
| Admin / legal / health | `routers/admin.py`, `legal.py`, `health.py`; the owner's local admin, never in the app: `modules/admin_console/` (`./scripts/dev.sh admin`, read-only on `127.0.0.1`, one write: deleting a reported shared link through sharing's own delete; docs/PRODUCTION.md "Local admin") | `features/account/screens/HelpScreen.tsx`, `AboutScreen.tsx`, `DataControlsScreen.tsx` |
| Rich fences | prompt constants + post-stream fence rewrite | `lib/fence/registry.ts`, `components/rich/` |
| i18n | locale on user + prompt | `lib/i18n/*.json` (8 locales; tests hold key parity, placeholders and translation: a value equals English only if `lib/__tests__/i18nTranslated.test.ts` allows it) |

**HTTP surfaces registered in** `main.py`: the module-owned Memory, To-do, Chat history, Attachments, Images, Speech, Account (`/auth`), Billing webhooks, Notifications push-token (`/users`), Analytics, Link preview, the calculator page's answers (`/math/calculate`) and Shared links (`/chats/{id}/share`, `/chats/shares`, `/shares/{id}`, and the public page `/s/{id}`) APIs plus the legacy health, legal and admin routers. Chat history (`/chats`) and the chat stream (`/ws/chat`, SSE) are both `modules/chat/`.

**Domain packages:** every product domain lives under `modules/`. `services/` holds only what several owners share, grouped by what it is about: `services/stem/` (the STEM text leaves), `services/text/`, `services/time/`, `quota/`, `subjects/`, `law_binding/`, `formal/`, `part/`; a root file one owner uses moves into that owner (`apps/api/app/tests/architecture/test_services_root.py`). The model catalog is `models/model_catalog.py`. New chat-loop code belongs in `modules/chat/`; new external IO belongs in a gateway, not an API surface.

## Seams (plug in / plug out)

Add or delete at these boundaries. If a change needs eight unrelated files, the seam is missing or being bypassed — say so, don’t silently sprawl.

| Concern | Seam | How to extend | How to remove |
|---------|------|----------------|---------------|
| HTTP/WS endpoint | module `api.py` or legacy `routers/` + `main.py` | Thin API → module/service | Drop registration + tests |
| External API | `gateways/` | One gateway module; mock in tests | Delete gateway; keep service behind a flag if needed |
| MCP / model tools | module `tool.py`, registered in `process_bootstrap.py`; `gateways/mcp/` registry | `register(Adapter)` implementing `ToolAdapter`; `invoke(args, ctx: ToolContext)` gets the turn as an argument | Unregister; `mcp_tool_loop_enabled` defaults **on** |
| Subject (maths, physics, chemistry) | module `subject.py` adapter; `services/subjects/registry.py` (`SUBJECTS`), asked by `services/subjects/dispatch.py`; which subject a line is: `services/subjects/order.py` | A module whose `subject.py` implements `SubjectAdapter` (`name`, `enabled`, `status_phase`, `solve`, `direct_reply`, `hints`, `asks`, `asks_of`, `reads`, `followups`, `fence` (its `owns` names the replies it finishes), `fast_lane`, `instant_reply`, `warm`, `solve_timeouts`, and `photo`, `tool`, `figure` and `formal` when it has them; chat asks every entry, `tests/services/test_subject_completeness.py` holds each to it), with its name in `SubjectName` (`services/solving.py`), one entry in `SUBJECTS`, and its step in the subject order. Money is no subject: it is the registry's peer `MONEY` (a `MoneyPeer`: `prepare`, `prepare_standing`, `read_requests` (the turn's requests, read in the SymPy pool with its other readings), `finish`, `owns`, `reads` (routing leaves its lines to the money card), `names_currency` (a worked card never rounds a sum of money); `modules/money/subject.py`), asked by chat (`modules/chat/turn_prep/money.py`, `modules/chat/finalize/finalize_money.py`), with no name in `SubjectName`, no entry in `SUBJECTS` and no step in the subject order | Drop the entry, the name and the step; delete the module |
| Background job | module `jobs.py` or legacy `background/handlers.py`; `core/jobs/` queue | Register handler; enqueue off the stream path | Unregister + stop enqueue |
| Feature flag / setting | `core/settings/<section>.py` (joined into `Settings` in `core/config.py`) | One field in its section; gate service entry | Default false; then delete path |
| Model | `models/model_catalog.py`; which alias does which job (Auto's lanes, photos, tool selection) in `models/routing_lanes.py` | Catalog entry + OpenRouter slug + capability flags (`supports_vision`, `supports_tools`, `json_mode`, `context_tokens`; unconfirmed = false). Route by capability, never by name | Remove alias and add it to `REMOVED_ALIASES` (`models/model_removal.py`), no migration: a request naming it is Auto; any other unknown name is still refused, and startup refuses a lane still naming it; don’t leave provider names in app code |
| Mobile network | feature `api.ts` or legacy `lib/api/<domain>.ts`, composed in `lib/api.ts` | Add typed API slice using the shared client | Delete API slice; no raw `fetch` in screens |
| Rich fence | `lib/fence/registry.ts` (`FENCES`) | Add a `FenceSpec`; one block component; wire render | Delete the spec + component |
| UI primitive | `apps/mobile/ui/` (see `ui/README.md`) | Add or extend one kit component; features import it by path | Delete the component and its callers' use; never fork it inside a feature |
| Chat UI behavior | `features/chat/hooks/useChat*.ts` | Hook owns logic; screen stays thin | Don’t add a second composer intercept |
| i18n string | `lib/i18n/*.json` | Key in `en.json`, translated in every locale (English left in one fails a test) | Delete key from all locale files |
| Banned UX | `.cursor/rules/chat-ux-bans.mdc` | — | If replacing UX, **delete** the old path |

**Flags (defaults in `core/settings/`):** `mcp_tool_loop_enabled` (on), `live_read_enabled` (on: a fast model reads each message: whether it needs live facts, whose query is searched first, and its subject and effort, which set Auto's lane and the thinking, and whether it asks for a result worked out, which sets the worked layout), `ordinary_prompt_enabled` (on: a message that read calls everyday chat, with no draft, code, lesson, chart or subject in its words, sends its own short prompt: one text of rules the same for every user, so a provider's cache serves it, then the user's own lines, and its layout beside the message, `chat/prompt_constants/everyday.py`, `chat/ordinary_prompt.py`), `money_enabled` (on: loan, card and savings questions get server-worked numbers and a calculator card), `money_read_enabled` (on: a turn the read calls money that no word rule read has a model write the chat's request down, every value held to the chat's words, `money/model_read.py`, `money/read_check.py`; it also reads what an income can afford, the 28/36 rule), `figure_read_enabled` (on: a maths question the read says asks to see a picture gets one drawn by the server from its own values, `math/figure/`; a physics question's picture, asked or not, is named by one structured read beside the reply on the `physics_setup` lane and drawn only when the server's checks hold it to the question, `physics/scene_drawing/figure_read.py`; after a reply that set a practice card, in every subject, asked or not, a message gets no picture unless the read calls it no follow-up, or the server solved it as a new problem the read took for practice or a change, `chat/figure_turn.py`), `teaching_figures_enabled` (on: a maths question that asks to see nothing still gets the figure that helps teach it, a shape, angles, points or a number line, and a chemistry question about one compound gets its structure from PubChem, `chemistry/figure.py`; the same read and checks, told the user did not ask, `chat/figure_turn.py`; a physics question that asks to see nothing gets the picture it is taught from, forces on a body, vectors, a bar's moments or its setup, unless its solve drew one), `formal_reader_enabled` (on: a physics turn the solvers did not answer, or a maths word problem, has a model write it down as maths beside the reply, the server solves it, `services/formal/`, and finalize gives the reply the server's value where it differs, unless the reply's own arithmetic, on numbers it writes, comes to its card's value (the owner's rule: never stamp a server value over contradicting working; such a disagreement asks a second reader of a company neither the reply's nor the first reader's, none when the lanes hold no such model, and when it sides with the server the server's working replaces the reply's whole, `chat/formal_tiebreak.py`), waiting at most `formal_wait_seconds` (4 s) from the stream's end, the second reader included (at most `formal_tiebreak_wait_seconds`, 2 s, of it), `chat/formal_turn.py`; a card is checked only when a model of another company than the reply's wrote the setup down and the server solved it to the card's value with no doubt of the reading, owner 2026-12-18, `formal_two_reader_check_enabled`, `docs/FORMAL_READER.md`), `math_formal_reader_enabled` (on: the same for a maths word problem, `math/formal_read.py`; a card that agrees with the server's value is checked as written, a sum of money in its currency to the cent), `physics_cross_check_enabled` (on: a physics answer a solver did check is held to the same reading first, and one a reading the server solved contradicts loses its check and is the model's own; a reader's own arithmetic never removes one, only asks a second reader, waiting at most `cross_check_wait_seconds` (2 s) before the reply starts, `physics/cross_check.py`), `draw_descriptions_enabled` (on: on those turns the reply may describe its picture in a ```draw block, which the server checks item by item and draws, `math/drawing/`), `data_charts_enabled` (on: a bar, pie, line or histogram chart of numbers the user wrote is drawn by the server from those numbers, every one checked, `modules/charts/`), `worked_layout_enabled` (on: a calculation nothing verified comes as a ```worked block the server lays out, its card with no check), `quiz_check_enabled` (on: each practice card's question is solved by the checked solvers at finalize; a card with no right option goes, a key moves only when the card's own working reaches the server's option, `chat/quiz_check.py`), `reply_search_tool_enabled` (on: the reply's model call may search), `web_search_fallback_enabled` (on: DuckDuckGo answers a search Tavily fails; never one past the plan's daily searches), `referent_read_enabled` (on: a fast model reads which earlier message "draw it" or "show it" means, `chat/decision/referent_read.py`), `claim_check_enabled` (on: a claim in a searched reply that neither the sources nor the user's messages support is cut before it saves, `chat/claim_check.py`), `lesson_shape_enabled` (on: a lesson reply gets the title and practice card the model left out, `chat/lesson/lesson_shape.py`), `memory_ambient_read_enabled` (on: the ambient memory scope above), `math_llm_extract_enabled` (on: a maths question no reader matched is written down by a fast model, shown only when SymPy verifies it), `mathpix_enabled` (on, with its keys: Mathpix reads a maths photo first), `prompt_cache_breakpoints_enabled` (on: the prompt's stable system message, the tool selection's and a one-shot read's fixed instructions are marked for the models that cache only a marked prefix), `prompt_cache_history_breakpoint_enabled` (on: so is the last reply before the turn's line, so the history is cached between turns, `gateways/prompt_cache.py`), `server_todo_push_enabled` (on: the worker sends due reminders' pushes), `share_links_enabled` (on: Share makes a public link to a copy of the chat, `modules/sharing/`; off, every sharing route answers 404), `memory_fading_enabled` (on: facts about what the user is doing now fade, `memory/fading.py`), `engagement_push_enabled` (on: the worker sends the engagement pushes, answer ready every minute and nudges every half hour; separate `push_answers_enabled` and `push_suggestions_enabled` controls, with the latter stored in `push_engagement_enabled`), `billing_reconcile_enabled` (on, with a RevenueCat key: the worker re-checks every paid plan against RevenueCat), `math_tools_enabled`, `physics_enabled` (on: physics turns are read and solved by the server; off, the model answers them), `chemistry_enabled` (on), `math_word_problems_enabled` (on), `web_search_enabled`, `attachments_enabled`, `attachment_rag_enabled`, `attachment_ocr_enabled` (on), `chat_history_rag_enabled` (on), `image_generation_enabled`, `image_search_enabled` (on; real reference-photo lookup, separate from AI generation), `live_talk_live_transcription_enabled` (off (owner, 2026-12-18): each live talk utterance is sent up as it is said and read as a clip, Whisper Turbo first in its six languages and Gemini 3.5 Transcribe in the rest, `speech.service.live_talk_routes`; on, the call streams to `gpt-live-transcribe`, $0.017 a minute silence included, `speech/live_listen.py`), `speech_*_enabled`, `push_enabled`, `email_enabled`, `semantic_memory_enabled`, `history_compression_enabled`, `dev_auth_enabled`, `mock_llm_enabled`.

## The chat loop

New chat-loop code → `modules/chat/`. Two words: a *reading* is a pure function of a message's text, run in the SymPy pool (`core/readings.py`, `modules/turn_reading/`); *the read* is the turn's fast model call and what applies its answer (`modules/chat/decision/`). Both transports (and live talk's spoken turn, `transport/spoken_turn.py`) call `transport/stream_entry.py` with `turn_deps.default_deps()`: a frozen `ChatTurnDeps` holds what a turn uses outside chat (repositories, quota, plan, locks, LiteLLM, image services, todos, web search, the maths fence), and tests pass one with fakes instead of patching. Quota + per-chat prepare lock are owned by `async with turn_resources(...)` (`turn_resources.py`; do not re-introduce hand-managed `owns_lock` / `pre_reserved` flags); `turn_load.py` reads the turn and `turn_intercepts.py` holds the photo and image intercepts.

1. Auth + per-chat prepare lock; wait for the previous turn's pending finalize (`chat/finalize/finalize_registry.py`); no turn without the account's AI data consent (`core/consent.py`, `consent_required`)
2. Check + reserve daily quota (Redis)
3. Reference-photo lookup, then image generation — either may return without an LLM turn, and only when the turn's read says the message asks for one (`picture`: `photo` or `image`, `chat/drawn_picture.read_asks`); a read with no answer in time does neither. `modules/images/intent.py`'s words only find a candidate and write what to look up or draw (a painting the read asks for in words they find none in is painted beside the reply, its prompt written by a fast model, `modules/chat/painted_ask.py`); the phone's composer asks the same read (`POST /images/intent`, `modules/chat/picture_ask.py`). A picture shown earlier reads, in history, as what it was (`modules/chat/shown_pictures.py`)
4. `turn_prep/`: the message is read once in the SymPy pool, beside the history load (`reading.py`: its plan, subject, maths and physics intents, routing's checks; the turn keeps one `turn_reading.turn.TurnReading` of it, and callers ask `read_turn`/`plan_of` instead of re-planning), then the turn's plan (`intents.py`: the separate requests one message holds, deterministic, no model call; two or more separate requests get a multi-part prompt contract and a picture drawn above it, `finalize/finalize_parts.py`; a worksheet's labelled questions (1., Q1, a), (a), i., nested or with one skipped or mistyped; up to 20) are each a request, solved on its own and answered in a section under its label (`finalize/request_sections.py`), `turn_prep/worksheet.py` over `modules/turn_reading/question_outline.py`; questions about one problem, unlabelled or lettered (a), (b), are one question in parts instead, each solved and carded on its own, `TurnPlan.one_problem`), memory + recent window, attachments/RAG (for a queued scan, `_history_or_saved` calls `attachments.service.wait_for_scans` for up to six seconds before streaming so this turn can use the indexed pages), chat-history RAG, web search, SymPy pre-solve, physics and chemistry context
5. The links the user's own message gives are read first (`tool_loop/source_request.py`, `web_search/public_sources.py`: up to three, no model call, no search spent unless a missing file is looked for on its own site), as the turn's sources; the turn may still search for the rest, and only a searched reply is claim-checked; a site only named is the read's search. Then the owned MCP tool loop (`mcp_tool_loop_enabled`, default on), only for unsolved maths, a photo lookup or a picture; it never searches on its own. Chat writes no to-do: an ask to add or change one gets the server's line and the Open To-do button (`turn_prep/instant.py`, `finalize/finalize_todos.py`)
6. Stream via LiteLLM (`gateways/litellm_gateway.py`). A turn the loop left alone carries `web_search`: a call it makes runs, then a second call writes the answer (`tool_loop/reply_calls.py`)
7. First, a worksheet reply short of an answer has the missing ones written by one more call and put in their places, and its last line names any still open (`finalize/missing_answers.py`; a worksheet is questions under the user's own labels, one problem's parts written 1, 2, 3 or i, ii included: only parts written (a), (b) are lettered, `turn_reading/question_outline.py` and `turn_prep/worksheet.py`, 20 a turn). Then post-stream fence finalization: math (`math/fence.py`), physics (`modules/physics/fence.py`), chemistry (`modules/chemistry/fence.py`), each asked through its subject's adapter (`fence`). Every finalize pass, each step of one that awaits, the to-do pass and the tasks a pass starts through `within_budget` (a status-announced step, a quiz card's verdict) are held to a CPU budget on the event loop (`core/loop_budget.py`, `finalize_step_seconds`): past it the pass fails as its kind does; a finalizer running when the budget runs out (a `__del__`, a weakref callback, the collector) is never stopped, the stop waits for the pass's own code (`core/finalizers.py`). The safety net a failure falls back on (closed strips, the fallback text, a subject's fence recovery) runs unbounded, so a spent budget never saves an empty reply; it and the passes read each run of characters once (`app/tests/architecture/test_regex_growth.py`)
8. Persist assistant + usage in a finalize task (`turn_settle.py`)
9. `enqueue_post_turn_jobs` (`post_turn.POST_TURN_JOBS`, in order) — memory, lesson_progress (after a lesson reply: the chat's one "Learning X: reached Lesson N" memory line, no LLM), topic, compress, message_index (best-effort; must not raise into the stream). A turn's documents get `attachment_index` earlier, as soon as the user's message commits (`turn_prep/persist.py`), so a turn that ends without a reply still indexes them

Steps 6–8 are the only ones on the user's critical path. Everything in step 9 is a durable Redis-Stream job. A turn chat does not stream (a picture or photo intercept, `/images/generate`) saves its rows through conversation's `turn_record.add_turn_message`, which moves the chat up the drawer, and chat's `finish_turn` (`post_turn.py`) enqueues the same step-9 jobs.

**Jobs registered in** `background/handlers.py`: `topic`, `memory`, `memory_consolidate`, `memory_history_scan`, `lesson_progress`, `compress`, `transactional_email`, `attachment_index`, `message_index`, `storage_sweep`, `account_sweep_backstop` (a deleted account's sweep, scheduled inside the delete's transaction; it skips while the account exists), `dictation_hangup` (ends a live dictation, or live talk's transcriber, at its time limit, or after `/dictation/end` could not confirm the hang-up).

**Worker** (`worker_main.py`): consumes that stream and runs the schedulers `process_bootstrap.py` lists (push, engagement pushes, attachment orphan reaper, billing reconcile, analytics retention, data retention: drafts never sent to, old daily usage rows, aged-out shared answer photos, and memory fading).

## Mobile map

Mobile structure and hygiene cleanup: [docs/MOBILE_CLEANUP.md](./docs/MOBILE_CLEANUP.md).

Expo Router (`apps/mobile/app/`): Login, Chat (`index`), Memory, Todos/Schedule, Settings (profile, preferences, memory, notifications, data-controls (web search, image search, location), security, help, about, licenses; every page builds from `features/account/components/settingsUi.tsx`). **Chat history is the drawer** (`features/chat/drawer/`, `ConversationList.tsx`), not a standalone screen: the word "Raylem" and New chat at the top; To-do and Library; the chats under plain date headings (Today, Yesterday, This week, then each month: `drawer/dateHeadings.ts`; a month's heading opens a calendar of the chats written in on each day, `drawer/ChatCalendar.tsx`, `GET /chats/calendar`); the account with its plan (Free opens the plans page, Pro Settings) and Settings at the bottom. It has no search: users scan titles (owner, 2026-12-05).

- Network: `lib/api.ts` barrel → `lib/api/{client,discover,connectivity,analytics,types}.ts` plus feature slices (`features/chat/api.ts`, `features/notifications/api.ts` (push tokens), `features/auth/api.ts`, `features/account/api.ts`, `features/memory/api.ts`, `features/todos/api.ts`, `features/attachments/api.ts`, `features/images/api.ts`, `features/speech/api.ts`)
- Tokens: `expo-secure-store` only, through `lib/storage/secureStore.ts` (this device only; an install marker clears the session on a reinstall)
- Account startup: `contexts/useAuthRestore.ts` restores the stored session and matching cached profile, handles retry and corrupt records, and fences late reads; `AuthContext` composes it with sign-in, sign-out and profile updates.
- Chat logic: `features/chat/hooks/useChat.ts` plus focused `useChatSend` / `useChatRegenerate` / … — the screen stays thin. The turn itself (send, socket and SSE frames, Stop, regenerate, dropped connections) is the pure reducer `features/chat/model/chatTurnState.ts`; `useChat` holds it and runs its commands. Chat code reads refs only in callbacks and effects (`react-hooks/refs` is on for `features/chat`)
- Composer sends: `useChatSend` composes the draft and attachment lifecycle with `useChatSendAdmission` (tap guards, the frozen draft, page readiness, optimistic paint and offline retry), `useChatSendRoute` (the painted turn's destination and prerequisites), and `usePendingChatSend` (handoff once a new chat's ID is loaded).
- Composer editing: `ChatComposer` composes attachment, voice, send and math-pad chrome; `ComposerDraftField` owns the visual editor, its native input, drawn maths and caret transitions. Draft and keyboard state stay in their existing hooks.
- Scanner images: `useScannerImageInput` owns camera and library intake, preserving the captured subject and frame; `MathEquationScanner` owns the preview, crop and delivery. Closing or unmounting ends its file session, so late images are discarded.
- Live Talk: `useLiveTalk` owns the call's lifecycle (open, gates, hang-up); the call itself is `model/liveTalkCall.ts` (socket, ear, playback, run by the pure reducer `liveTalkTurnState.ts`). `useLiveTalkEvents` interprets the call's view and transcripts, and `useLiveTalkPersistence` settles each turn the server saved (its rows in place of the live lines), apart from the audio.
- Image turns: the pure `features/images/model/imageGenTurn.ts` owns pending, failed and saved message transitions; `features/images/intent.ts` reads the server's image intent. `useImageGeneration` coordinates persistence, uploads and generation, fixing request identity before React can replay an edit.
- Domain libs: `lib/<domain>/` — `math/`, `physics/`, `chemistry/`, `api/`, `markdown/`, `cache/` (and `cache/freshness.ts`, the one age check and the foreground table), `datetime/` (with the clock card's zone, `clockTime.ts`), `theme/` (colors, type, space, radius, shadow, motion, fonts), `auth/` (the session, sign-in, sign-out), `network/` (status, probe, reconnect), `links/` (link previews and allowed schemes), `storage/` (secure store, prefs files, durable files), `i18n/`, `speech/`, `places/` (where a message asks about a place), `preview/` (the sandboxed HTML and diagram preview), `fence/` (the fence registry, dispatch and readers), `chart/` and `mermaid/` (their specs and preview pages), `share/` (the OS share sheet), `power/` (Low Power Mode or Battery Saver, `lowPower.ts`, read again on each return to the app: the live scanner reads at its slow pace, a looping figure plays once, a streaming reply lays out at ~15fps; and iOS's memory warning, `memoryRelief.ts`: away WebViews, and those of a chat another screen covers, and the maths and markdown memos go). To-dos live in `features/todos/`, not `lib/`. A module belongs in its domain folder, not beside it (`math/html.ts`, not `lib/mathHtml.ts`), and three flat modules of one domain get a folder (`lib/__tests__/libLayout.test.ts`). What stays flat in `lib/` is genuinely cross-cutting. Hooks one owner uses live with it (`features/*/hooks`, `contexts/`, `components/rich/`); `hooks/` keeps the shared ones, and the markdown and preview components are `components/markdown/`.
- Messages: FlashList; markdown + `components/rich/*` + `components/markdown/*`
- Fences: `lib/fence/registry.ts` is the lang/id table; `RichFence` renders
- UI kit: `ui/` — controls (Button, Chip, SegmentedControl, TextField, HeaderButton), `list/` ListRow, `overlay/` (Menu, SelectMenu, `confirmDialog`/`alertDialog`, Sheet), `pickers/` (clock time, calendar date, number wheel), `share/` ShareSheet, `icons/` (Lucide line icons + BrandMark). Catalog: `ui/README.md`. Lint bans raw `Alert`/`Modal`/`Switch`, `@expo/vector-icons` and the native datetimepicker outside it.
- i18n: `lib/i18n` (8 locales; key parity, placeholders and translation enforced by tests)

## Build / Run Commands

**Starting the app — do it this way.** From the repo root, one terminal, one command:

```bash
./scripts/dev.sh up           # API + iOS Simulator in Expo Go; Ctrl+C stops both
./scripts/dev.sh up phone     # same, for a phone on the same Wi-Fi (scan the QR in Expo Go)
```

`up` keeps the checkout on the latest `main` while it runs (`scripts/follow-main.sh`, every
minute): a merged pull request arrives by itself. The API (`--reload`) reloads it, and every app
connected to Metro reloads (`scripts/reload-app.mjs`, what pressing `r` does). It installs changed
dependencies, restarts Metro when the app's packages changed, and runs new migrations. It moves off a branch
whose commits are all in `main` (a merged pull request, "Rebase and merge" included), never
overwrites a file you edited, and stays on a branch with work `main` lacks; when it can't pull it
says why in the terminal and as a macOS notification. The API log is `tmp/api.log`.

The two-terminal way still works: `./scripts/dev.sh api`, then `./scripts/dev.sh mobile-sim` (or
`mobile`); `./scripts/dev.sh kill-all` stops both.

Expo Go needs no build or signing; log in with dev login there. Only build a native dev client
(`pnpm expo run:ios`, or `pnpm ios:sim` without a signing certificate) when a native-only feature
must be tested. `./scripts/dev.sh` with no argument lists the rest (`setup`, `migrate`, `check`, …).

**Backend** (uses uv):

```bash
cd apps/api
uv sync
uv run uvicorn app.main:app --reload --port 8000
uv run alembic upgrade head
```

**Mobile** (uses pnpm):

```bash
cd apps/mobile
pnpm install
pnpm expo start          # dev; press i / a for iOS / Android
```

**Gotchas:**

- Run the backend on port 8000 and point the app's `EXPO_PUBLIC_API_URL` at it (use your machine's LAN IP on a physical device, not localhost).
- Native Google Sign-In requires a dev build (`pnpm expo run:ios` / `run:android`), not Expo Go. Use dev auth in Expo Go.
- `pnpm expo run:ios` demands a signing certificate even for the Simulator, because Sign in with Apple's entitlement needs one. For everyday work use `./scripts/dev.sh mobile-sim` (Expo Go, no build). For a native build without a certificate, run `pnpm ios:sim` (leaves Sign in with Apple out of that local build; dev login and Google still work). It also leaves ML Kit out: its simulator slice is Intel only and an Apple-silicon iOS 26 Simulator installs no Intel app, so the live scanner says the camera isn't available there and offers a photo (`react-native.config.js`).
- The HTML/JS preview WebView (`react-native-webview`) is a **native module** — it only works in a dev build. After adding/updating it, rebuild the dev client (`pnpm expo run:ios` / `run:android`); in Expo Go the preview falls back to static HTML (scripts stripped) or "Open in browser".

## Testing

**Backend:**

```bash
cd apps/api
uv run pytest
uv run pytest app/tests/modules/chat/test_chat.py
uv run pytest -k memory
```

**Mobile:**

```bash
cd apps/mobile
pnpm test
pnpm typecheck
pnpm lint
```

**Behavior battery:** `apps/api/app/tests/behavior/cases.py` lists ~70 real prompts (STEM,
search, photos and maps, time and location, teaching, format, code, tone, personal) with how each
should route. `test_battery.py` checks that routing offline in CI; a case with a `gap` is a strict
expected failure until the gap is fixed (then delete the `gap` line). `./scripts/dev.sh battery`
sends the same prompts to the running API and writes the replies to `tmp/battery/`
(`--category teaching`, `--only map-where-is`).

**Everyday conversation** uses one Decider call for four independent judgments
(`modules/chat/decision/beside_questions.py`). The play flag selects the short conversational
prompt. The social choice tells the reply when to listen, ease off or respect an intimate
boundary. The check-in choice distinguishes a courtesy from a real question about Raylem’s
experiences. The response choice distinguishes listening, acknowledging a change and
recalling earlier details. It can coexist with support and a check-in. Repair and
boundaries take priority over that choice.
Missing or unknown choices leave the other judgments intact. On an opening message
with no work read or picture request, a STEM choice below half with everyday as runner-up
yields to everyday if support and conversation both have a majority. Follow-ups retain
their subject. A refusal in a draft keeps its writing card. After prompt selection,
`play_turn.py` removes conflicting style notes and combines the applicable guidance.
Like voice guidance, `transport/stream_paths.py` adds it only to the outbound copy of
the user’s line. The full and compact prompts share `GREETING_RULE`.
`app/tests/behavior/banter_corpus.json` covers changes of tone within a conversation.
Memory extraction distinguishes lasting preferences from instructions limited to one
exchange, activity or chat. For quoted preference candidates, two background reads
check each proposed fact against its source message in a batch (`memory/pass_reads.py`).
Only agreement that the preference is temporary removes it from the proposed writes.

**Reply layout:** every informational reply, on every plan and model, has one layout
(`SCAN_LAYOUT` in `modules/chat/prompt_constants/format.py`, said beside the message; everyday chat says it shorter, `EVERYDAY_LAYOUT` in `prompt_constants/everyday.py`, on the same title, item and bold rules): a short
answer first, its key phrase **bold**, a `##` title, items with **bold** names (numbered only when
order matters: steps, a ranking, a timeline; bullets for kinds, benefits, tips; owner,
2026-12-11), each item's members as a nested list, `###` subtitles for distinct parts. A steps card or a comparison table takes the list's
place under the answer and the title; the steps card (boxes joined by arrows) is only for one
procedure done in order, when the turn's read says so (`modules/chat/steps_turn.py`,
`decision/layout_questions.STEPS_QUESTION`, measured on `steps_need_corpus.json`) or the message asks for
steps in words ("step by step"); tips and ways ("how to look handsome") get bullets, numbers being only for order,
and no hint names the kind of turn, which a reply repeats ("It's a how-to"; `test_hints_name_no_turn.py`); a piece of writing to use as it is (an essay, a thesis, a homework paragraph, a letter, a translation of the user's own text; the turn's read says which message asks for one, in any language, `modules/chat/writing_turn.py`, measured on `writing_need_corpus.json`) comes whole in one copy card; a message with several requests puts each under its own
`###` heading (`prompt_constants/multi_part.py`); a lesson lays out its own sections. A one-line
fact stays a line or two; banter, news or a feeling stays plain lines, and a question from the user's own life ("should I withdraw?") opens on its answer with key words bold, then three or four short points (`OWN_LIFE_LAYOUT`; owner, 2026-12-29); a yes or no on a figure the chat
already worked out is one line, and a young child's homework plain steps with the answer in
bold (`prompt_constants/worked.py`); a maths, physics or chemistry
working keeps its worked layout: no answer above the working, the answer once, at the end, in
its card (a lead stating a card's value goes, `modules/chat/worked/worked_lead.py`; working under a new heading opens on its left side, and a run opened on a bare "=" takes the left side of the equation it continues when their values agree, `worked/run_left_side.py`; a card holding a sentence about money becomes its bold line, `worked/money_sentence_card.py`); a worked maths,
physics or chemistry answer ending on its card then gets one line offering a similar problem (not after a no, nor on a worksheet whose last line names questions still open, nor while one of the last three replies set a practice card or ended on an offer not taken, unless, for a card or a taken offer, the read says the message is a new problem), and a yes to it, or "give me a similar
one", gets one practice card with no working (the read's `practice`, `modules/chat/practice_offer.py`),
shown as a plain question: a line the model writes, then the question in bold and any options on
lettered lines, no Check answer (owner, 2026-12-04; `modules/chat/practice_question.py`).
An ask to see how that practice problem is done ("Show me how", "how?", "explique-moi"), right
after it or after its grade, right or wrong, is that problem, solved by the server and laid out
as the chat's first working was, never in plain words (owner, 2026-12-15): while one is open the
turn's read is asked whether the message asks that (`modules/chat/practice_open.py`,
`practice_shown.py`).
`apps/api/app/tests/behavior/format_corpus.json` holds 46 chat questions by kind (advice included) and
`format_shape.py` judges a reply's layout; `python3 scripts/format_eval.py` sends them to the
running API (Free and Pro) and reports each kind (`--rescore tmp/format/run.json` re-judges).

**Behavior sweep:** `apps/api/app/tests/behavior/sweep_corpus/*.json` holds ~1,000 turns (a prompt,
any earlier turns, a reply a model might write, and what should happen: `answer`, `todo_screen`, `read`,
`photo`, `search`, `settings`, …). `sweep.py` routes each one and runs its reply through the real
finalize step over in-memory reminders, and `test_sweep.py` fails on any turn a rule hijacks,
for example "Can you add 3 + 4?" answered with the Open To-do button. Most entries are
look-alikes: everyday messages that use reminder, settings, memory, photo or image words. When
you add or widen a rule that reads the user's words, add its look-alikes here.
`uv run python -m app.tests.behavior.sweep --area todo --show` prints each failing reply. The
sweep runs on a frozen clock (`SWEEP_NOW`), so the time of day never changes a result.

**STEM sweep:** `apps/api/app/tests/behavior/stem_corpus/<subject>/*.json` holds homework questions
with the answer worked independently from the textbook formula, plus look-alikes and questions
that must be declined. `stem_sweep.py` runs each through the real chat path, checks the verified
answer card's number (1%, or half its last place for a rounded decimal physics or chemistry card,
any unit of the same kind; maths answers are judged by SymPy alone in
`stem_math_judge.py`), the reply's Given/Find/Formula/Substitution/Answer shape, and validates
every `simulation` and `graph` fence. `test_stem_sweep.py` fails on a wrong number, a misread
turn, a reply out of shape or a broken picture, and holds coverage question by question:
`stem_snapshot.json` names every entry each subject answers and draws, so one answered fewer
fails even when another is answered more (`UPDATE_STEM_SNAPSHOT=1` records a change). Physics, maths and
chemistry each have a folder (physics `holdout.json` is questions written after the fixes, kept
honest). A `gap` marks only a miss: an `answer` entry that declines today, until the fix deletes the
line; a wrong verified number fails the test whether the entry has a `gap` or not;
`shared` names the peer subject that owns a law both use (gases, Q = mcΔT and half-lives are
physics'). `uv run python -m app.tests.behavior.stem_sweep math --show`.

**Decision diff:** what each battery, behaviour-sweep and STEM turn decided, as its `turn_trace`
record holds it (route reason, plan, prompt rules, tools, the checked subject and its operation,
the money product, the finalize passes that changed the text), timings dropped.
`uv run python -m app.tests.behavior.decisions dump before.json` on main and `… dump after.json`
on a change, then `… diff before.json after.json`: a change meant to alter no behaviour
(docs/STRUCTURE_TICKETS.md) shows "no decision changed". About two minutes for ~5,000 turns.

**LaTeX on screen:** no reply may show LaTeX source. `docs/fixtures/latex_commands.json` lists every
command the phone draws (inline by its native renderer, display maths by MathJax);
`apps/mobile/lib/math/__tests__/latexCoverage.test.ts` writes it and renders every entry both ways
(`pnpm latex-symbols` after upgrading mathjax-full). `components/markdown/__tests__/latexLeakCorpus.test.tsx`
renders the sweep replies, the shared fixtures and model-style variants, settled and while streaming, and
fails on any source a reader would see; its known gaps only shrink. The STEM sweep holds every
server-written reply to the same list (`app/tests/behavior/latex_check.py`). A command the renderer has
no entry for is never drawn (its argument is) and is reported through `subscribeUnknownLatexCommands`.

**Coverage requirements**

- Backend minimum 80%; critical services (quota, auth, memory) target 90%+.
- `uv run pytest --cov=app --cov-report=term-missing --cov-fail-under=80`
- Do not skip tests to pass coverage. If a path is hard to cover, mock the external call.

## Unit Test Patterns

- Framework: pytest + pytest-asyncio. Async tests for all IO paths.
- Table-driven via `@pytest.mark.parametrize`.
- Mock all external calls — tests must make zero real network calls.
- Naming: `test_<unit>_<behavior>`.

```python
@pytest.mark.parametrize(
    "used, requested, allowed",
    [(0, 1000, True), (29_000, 2000, False), (30_000, 1, False)],
)
async def test_quota_enforced(fake_redis, used, requested, allowed):
    ...
```

**Mobile:** React Native Testing Library; mock `lib/api.ts`; assert on rendered text/markdown.

## Local Dev Setup

**Required services:** Neon Postgres + Upstash Redis (no Docker required). Local API rate limits: Homebrew Redis (`redis://127.0.0.1:6379`) if Upstash free-tier max-requests is exhausted.

> **Neon setup:** use a **direct Neon account** (neon.com), *not* the Vercel-managed integration — the backend is FastAPI (not on Vercel), so that integration adds no value and limits the console/CLI/feature access. Databases live in **AWS us-east-1** (N. Virginia), beside Fly's `iad`: each round trip from the API stays within the region (us-east-2 cost about 10 ms a trip). Until launch, development uses a throwaway free database whose data does not matter; the paid production database is created fresh on deploy day (`docs/PRODUCTION.md` §0). Point `DATABASE_URL` at the development one.

**Env** (`apps/api/.env`):

```
DATABASE_URL=postgresql+asyncpg://...neon...
REDIS_URL=rediss://...upstash...
GOOGLE_CLIENT_ID=...
OPENROUTER_API_KEY=...
JWT_SECRET=...
```

**Mobile** (`apps/mobile/.env`): `EXPO_PUBLIC_API_URL=http://<lan-ip>:8000`

**Dev placeholders:** `DEV_AUTH_ENABLED=true`, `MOCK_LLM_ENABLED=true` (when no API keys).

**Ports:** API 8000, Expo 8081. Health check: `GET /health` → `{"status":"ok"}`.

## Code Conventions

Shape rules (single responsibility, one source of truth, no cycles, file and function size, STEM correctness) are in [docs/ENGINEERING_STANDARDS.md](./docs/ENGINEERING_STANDARDS.md); CI enforces what it can.

**Python:** async/await for all IO; full type hints; Pydantic v2; config via pydantic-settings; ruff for format/lint.

**TypeScript / Mobile:** functional components + hooks; all network via `lib/api.ts`; tokens in expo-secure-store.

## Key Dependencies (external services)

Neon · Upstash Redis · LiteLLM (OpenRouter) · Google OAuth · Apple Sign-In · Tavily (web search) · PubChem · R2 (attachments) · Sentry · RevenueCat

**Database — Neon (serverless Postgres), chosen over Supabase:** we run our own backend, auth (Google/JWT/Apple), and object storage (R2 in production), so we only need a database — not a BaaS bundle (auth/storage/realtime) we wouldn't use. Neon's usage-based pricing + scale-to-zero is cheaper at our scale, branching helps CI/preview, it's plain Postgres (portable, good for the future web client), and `pgvector` runs in the **same DB** for memory embeddings, attachment RAG, and chat-history RAG.

**Shipped beyond the original MVP week:** todos/reminders, attachments + RAG, chat-history RAG, image gen, STT/TTS, live talk, web search, math/physics/geometry/graph, chemistry, rich fences, Pro/RevenueCat, push, Fly `api`/`worker` split, owned MCP tool loop (on by default), web slice 1. Full catalog: FEATURES.md. The dedicated language-learning product and the Google Calendar/Gmail integrations have been removed (migration `0106`).

**Later:** remaining web slices, user MCP servers, LiteLLM Proxy. Not “missing from CLAUDE.md” — deferred on purpose.

## Milestones (MVP week — complete)

The original week-one MVP is done. The table below is historical; current scope is in FEATURES.md and the catalog above.

| Day | Deliverable |
|-----|-------------|
| 1 | Expo app + Google login + basic chat screen |
| 2 | FastAPI + LiteLLM streaming response |
| 3 | Persist + load chat history (Neon) |
| 4 | Markdown/code highlighting, model picker, stop/regenerate |
| 5 | Topic generation + daily token quota (Redis) |
| 6 | Memory extraction + injection |
| 7 | Settings, memory view/delete, polish |
