# Recall

Mobile learning app that helps with everything (learn any subject; questions, writing, plans, to-dos).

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
[Code Review settings](https://chatgpt.com/settings/code-review). These settings live outside
the repository; no Actions API key or review label is needed. Open a non-draft PR to start a
review. To review a later revision, comment `@codex review` on the PR.

The `review` label requests Nemotron's optional second opinion (`openrouter-review.yml`).
Claude is optional on `review-claude` (`claude-review.yml`) and requires available Claude
credits. Remove and re-add the relevant label to repeat either label-triggered review.

## Code Review Rules

- Read the applicable `CLAUDE.md` files and `docs/ENGINEERING_STANDARDS.md`, then trace changed
  behavior through real callers and tests. Report a defect only with a concrete input or
  sequence that reaches it; check missing data, limits, retries and event ordering.
- Check paths that must agree: streaming and saved replies, client and API contracts, shared
  fixtures and their consumers. For mobile changes, check account switching, stale async
  results, cancellation and the first or last input that changes what mounts on screen.
- Check that tests exercise the changed behavior and would fail without the change. Flag
  newly dead code or documentation made false by the PR. Keep findings concise and tied to
  changed lines; leave formatting, lint and type errors to CI. During a PR review, do not
  edit, approve, merge or push code.

## Cursor Cloud specific instructions

- The API runs on CPython 3.14 (`requires-python` in `apps/api/pyproject.toml`); the base image's system Python is older. Use `uv run` from `apps/api` (uv installs 3.14). Do not run the suite on the system interpreter.
- Local Postgres is `postgresql+asyncpg://postgres:dev@127.0.0.1:5432/recall` with the `vector` extension (`postgresql-16-pgvector`). Redis is `redis://127.0.0.1:6379`. Start both with `sudo service postgresql start` and `sudo service redis-server start`, then `./scripts/dev.sh migrate`.
- `apps/api/.env` enables `DEV_AUTH_ENABLED` and `MOCK_LLM_ENABLED`, so chat works without OpenRouter. The web client at http://127.0.0.1:5173 signs in with **Continue (dev)**. API health is http://127.0.0.1:8000/health.
- iOS Simulator and Android emulators are not available here. Check mobile with `pnpm typecheck`, `pnpm lint`, and `pnpm test` in `apps/mobile`. Use `apps/web` (`./scripts/dev.sh web`) for the browser UI.
- Install and boot helpers: `.cursor/cloud-agent-install.sh` (deps only) and `.cursor/cloud-agent-start.sh` (Postgres, Redis, migrate, API, web).
