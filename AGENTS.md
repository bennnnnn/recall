# Recall

Mobile learning app that helps with everything (learn any subject; questions, writing, plans, to-dos).

**Current delivery focus:** mobile only until the app ships. Defer web work until after
shipping; backend structure work is also deferred.

**Docs:** [CLAUDE.md](./CLAUDE.md) — engineering map. Product: [FEATURES.md](./FEATURES.md). Security: [SECURITY.md](./SECURITY.md).

**Layout:**

- `apps/api/` — FastAPI backend
- `apps/mobile/` — Expo React Native app
- `apps/web/` — Vite slice 1 (login + chat SSE)

**Scripts:** `./scripts/dev.sh` (api, watch-errors, mobile, migrate, setup, check)

Cursor rules live in `.cursor/rules/`. Subject pipelines: [docs/math.md](./docs/math.md), [docs/physics.md](./docs/physics.md), [docs/chemistry.md](./docs/chemistry.md). Launch: [docs/PRODUCTION.md](./docs/PRODUCTION.md), [docs/QA_MATRIX.md](./docs/QA_MATRIX.md), [docs/ROLLBACK.md](./docs/ROLLBACK.md).

## Where an error lives

- A wrong verified answer starts in `apps/api/app/modules/math/`, `modules/physics/`, or `modules/chemistry/`, and in that subject's doc above.
- A stalled turn or a bad stream payload starts in `apps/api/app/modules/chat/`. Stop and disconnect start in `modules/chat/transport/ws_api.py` (`_stream_over_ws` on a cancel frame) and `modules/chat/transport/stream_api.py` (`_stream_tokens_sse` when the SSE client drops).
- A screen that already has a feature folder starts in `apps/mobile/features/<name>/`.
- Chat UI starts in `apps/mobile/features/chat/` (`hooks/useChat*.ts`, `components/`, `model/` for the stream, socket and cache). `app/index.tsx` is a one-line route.

## Pull request reviews

Codex is the routine reviewer through the connected GitHub integration. Recall's repository
settings are **Automatic review: on**, **Review: All PRs**, **Trigger: On PR open** in
[Code Review settings](https://chatgpt.com/settings/code-review), with **Exhaustive review: On**
explicitly selected for this repository. These settings live outside
the repository; no Actions API key or review label is needed. Open a non-draft PR to start a
review. Once the checker is on the base branch, codex-revision.yml requests a fresh pass
for subsequent pushes to same-repository, non-draft PRs except Dependabot.
After pushing a revision, check `python3 scripts/check_codex_review.py NUMBER --request`
with authenticated GitHub CLI. Without `--request` this is read-only. A missing, running, stale,
failed, incomplete or unresolved review exits nonzero; `--request` asks again for a missing or stale
review, or after a run on the head failed. Check the reviewed commit against the PR head
and inspect inline threads before reporting readiness. An account never repeats its own request for a head, unless the run on that head failed. Another
account's matching request (the workflow's, or the author's just before the workflow runs) stands for 15 minutes
while Codex may take it up; past that, `--request` asks again from the running account. For large changes, ask for a second pass focused
on the riskiest subsystem and check all new findings against the code. Require passing tests
and leave final review to Claude when available. Never merge without explicit owner authorization.

The `review` label requests Nemotron's optional second opinion (`openrouter-review.yml`).
Claude is optional on `review-claude` (`claude-review.yml`) and requires available Claude
credits. Remove and re-add the relevant label to repeat either label-triggered review.

## Code Review Rules

Use the same substantive checks as the existing Claude review in
`.github/workflows/claude-review.yml`. Complete the checks below before declaring the
review complete; finding no high-severity bug alone does not complete this review.

### Regressions to look for

- For offline sends, follow the original submission through a saved question without an
  answer, recovery after switching chats, and an edit followed by undo before reconnection.
- At a paging cap, check that Load earlier still acts, the newly visible page survives
  late settlement, and a stale completion cannot block a new chat's first request.
- For reminders, distinguish the same delivery arriving twice from a rescheduled delivery
  that reuses an identifier. For overlays, check dismissal and memory pressure together.
- For distributed health checks, exercise two overlapping workers and a dependency that
  stalls instead of raising immediately. Verify the deadline with the actual probe.

### Read and exercise the affected paths

- Read the applicable `CLAUDE.md` files and `docs/ENGINEERING_STANDARDS.md`. Read changed code
  files in full, their real callers and input producers, the helpers they call, and the tests
  that exercise them. Compare with the base revision rather than reviewing only the hunks.
- Trace concrete normal, boundary and failure inputs through each affected behavior. Include
  text arriving in pieces, delimiters split across frames, empty/first/last input, counts over
  a cap, missing data, retries/regeneration, cancellation, and reordered or repeated events
  where applicable. For mobile, also check account and chat switching, stale async results,
  and mounting or layout changes when the composer becomes empty or non-empty.
- Check paths that must agree: streaming and saved replies, client and API contracts, shared
  fixtures and their consumers, production and its eval or harness. Verify a suspected defect
  from a real caller with a reachable input. Respect deliberate behavior explained by nearby
  comments and tests.

### Check tests, dead code, documentation and rules

- For behavior changes, identify the assertion that fails without the changed behavior.
  For refactors, verify that regression tests exercise the moved code and actual wiring.
  Report tests whose queries cannot reach their target, whose assertions cannot fail, or
  whose mocks replace the behavior they claim to check; report missing coverage for a claimed
  behavior. Do not demand a behavioral difference from a behavior-preserving refactor.
- Check for code, branches, styles, props, imports, helpers or files the change leaves unused
  or unreachable. Check the engineering map, product docs, comments and referenced catalogs
  for statements the change makes false, especially when a file or public surface moves.
- Report a reachable violation of a repository rule with the exact rule and consequence.
  Leave formatting, naming preferences, lint and type errors to CI.

### Score how likely each finding is

Severity says how bad a problem is; the score says how likely a real user is to meet it. Give
every finding one whole number from 0 to 10. Work it out from the triggering input, not from the
severity: what sets it off, how many users do that, how many unusual things must happen together,
and whether the app can reach it at all.

- 9-10: everyday use, for most users (tapping Send does nothing).
- 7-8: a common action or a usual way to ask (`lim x^2 + 3x + 1` loses its checked answer).
- 4-6: some users now and then: a less usual wording or order of steps ("twice" before an integral).
- 1-3: an input hardly anyone would type, or rare timing (`x^0.5 = x^0.5`).
- 0: the app cannot reach it.

For an ineffective test, dead code or a false sentence, score how likely it is to let a real bug
through or mislead the next change; most are 1-3.

Post findings scored 4 or more. Leave out those scored 0-3 and only count them in the conclusion,
except security, payments and lost or leaked data: always post those, with their score.

### Report actionable feedback at every severity

- Include verified medium/P2 and low/P3 issues as well as high/P1 and critical/P0 issues, when
  their score is posted.
  High loses/corrupts data, breaks a request, opens a security hole or shows a wrong verified
  answer; medium is a reachable wrong result, visible glitch or disagreement between paths;
  low includes minor edge cases, dead code, ineffective tests and documentation made false.
- Report defects introduced or made reachable by the PR. Also report an existing reachable
  defect when the PR rewrites its function or builds the changed behavior on top of it,
  explicitly marked `(was there before)`. Exclude unrelated pre-existing problems.
- Post each finding once at the relevant changed lines, starting with its score and severity and
  the reason for the score in a few words (`[8/10, high] Common homework question: ...`), then the
  concrete input or sequence (or exact dead code/test/sentence), actual versus expected result, and concise fix.
  Keep each finding short. Limit low findings to eight, preferring user/data effects, then
  dead code and tests, then docs. Never invent findings to reach a count.
- Finish with a short visible conclusion stating the findings count by severity and how many were
  left out as unlikely, or that no issues were found. If a required check could not be completed, name the gap instead of
  presenting the review as complete. During review, do not edit, approve, merge or push code.

## Cursor Cloud specific instructions

- The API runs on CPython 3.14 (`requires-python` in `apps/api/pyproject.toml`); the base image's system Python is older. Use `uv run` from `apps/api` (uv installs 3.14). Do not run the suite on the system interpreter.
- Local Postgres is `postgresql+asyncpg://postgres:dev@127.0.0.1:5432/recall` with the `vector` extension (`postgresql-16-pgvector`). Redis is `redis://127.0.0.1:6379`. Start both with `sudo service postgresql start` and `sudo service redis-server start`, then `./scripts/dev.sh migrate`.
- `apps/api/.env` enables `DEV_AUTH_ENABLED` and `MOCK_LLM_ENABLED`, so chat works without OpenRouter. The web client at http://127.0.0.1:5173 signs in with **Continue (dev)**. API health is http://127.0.0.1:8000/health.
- iOS Simulator and Android emulators are not available here. Check mobile with `pnpm typecheck`, `pnpm lint`, and `pnpm test` in `apps/mobile`. Use `apps/web` (`./scripts/dev.sh web`) for the browser UI.
- Install and boot helpers: `.cursor/cloud-agent-install.sh` (deps only) and `.cursor/cloud-agent-start.sh` (Postgres, Redis, migrate, API, web).
