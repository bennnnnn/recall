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

## Cursor Cloud specific instructions

- The API runs on CPython 3.14 (`requires-python` in `apps/api/pyproject.toml`); the base image's system Python is older. Use `uv run` from `apps/api` (uv installs 3.14). Do not run the suite on the system interpreter.
- Local Postgres is `postgresql+asyncpg://postgres:dev@127.0.0.1:5432/recall` with the `vector` extension (`postgresql-16-pgvector`). Redis is `redis://127.0.0.1:6379`. Start both with `sudo service postgresql start` and `sudo service redis-server start`, then `./scripts/dev.sh migrate`.
- `apps/api/.env` enables `DEV_AUTH_ENABLED` and `MOCK_LLM_ENABLED`, so chat works without OpenRouter. The web client at http://127.0.0.1:5173 signs in with **Continue (dev)**. API health is http://127.0.0.1:8000/health.
- iOS Simulator and Android emulators are not available here. Check mobile with `pnpm typecheck`, `pnpm lint`, and `pnpm test` in `apps/mobile`. Use `apps/web` (`./scripts/dev.sh web`) for the browser UI.
- Install and boot helpers: `.cursor/cloud-agent-install.sh` (deps only) and `.cursor/cloud-agent-start.sh` (Postgres, Redis, migrate, API, web).
