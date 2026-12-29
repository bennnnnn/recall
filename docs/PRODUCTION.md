# Raylem — Production Provisioning Checklist

Step-by-step guide to provision production infrastructure. Pair with [`README.md`](../README.md) §Production deployment and run [`scripts/verify-production.sh`](../scripts/verify-production.sh) after each stage.

---

## 0. Accounts, plans and regions (decided 2026-10-22)

Development runs on free tiers. **When we deploy, every account below moves to a paid
plan first, then the sections that follow are worked through in order.** Everything
sits in or beside Fly's `iad` (Ashburn, Virginia), so no request pays a cross-region
hop: the database in Ohio cost about 10 ms per round trip, and a chat turn makes
several. Check each provider's current pricing when buying, and set a spending limit
or alert on every usage-billed account.

| Service | What it runs | Production plan | Region | Today |
|---------|--------------|-----------------|--------|-------|
| Neon | Postgres + pgvector | Paid, usage-based, for the whole org | AWS `us-east-1` | No production database. Development uses a throwaway free database in `us-east-1`; its data does not matter. The paid one is created fresh on deploy day, and it is the first data we keep. |
| Upstash | Redis (jobs, quota, rate limits, sign-out) | Pay as you go | `us-east-1` | No production database yet; local dev uses Homebrew Redis. |
| Fly.io | API and worker machines | Pay as you go (card on file) | `iad` | The app is `recall-learn-api` (`https://recall-learn-api.fly.dev`; `recall-api` belongs to someone else). `fly.toml`'s `app =` line is the one place the name is set; the phone's `EXPO_PUBLIC_API_URL` (EAS environment variable) points at it (§4). Every deploy script and the Deploy workflow refuse to run while it is a `change-me-` placeholder. |
| Cloudflare R2 | Attachments | Pay as you go | Location hint: Eastern North America | Not created. |
| OpenRouter | Chat models; every spoken reply (Listen and live talk): Kokoro in English, Spanish, French, Hindi, Portuguese, Gemini 3.8 Flash-Lite TTS in Russian, Turkish, Amharic and when Kokoro fails | Prepaid credits with auto top-up | — | Dev key in `apps/api/.env`. |
| OpenAI | Speech to text: live dictation, live talk's transcriber, and the recorded clip in Hindi, Amharic and when Whisper fails | Pay as you go with a monthly limit | — | |
| Tavily | Web search, reference photos | A plan sized to search volume | — | |
| Resend | Transactional email | Free tier until volume needs more; verify the sending domain | — | |
| RevenueCat | Pro subscription (monthly and yearly) | Free until its revenue threshold | — | |
| Sentry | Errors; production boot refuses to start without `SENTRY_DSN` | Free tier to start | — | |
| Expo EAS | Store builds, over-the-air updates | Paid only if build or update volume needs it | — | |
| Apple Developer, Google Play | Store accounts | Apple yearly, Google once | — | |

**Lessons that set these rules:**

- **Production never shares a free allowance with dev.** On 2026-10-21 the dev API's
  schedulers kept the old Neon project's compute awake about 430 hours, spent the free
  plan's compute allowance, and Neon suspended every branch of the project, production
  included, until the month reset. On the paid plan, keep `dev` as a branch only with a
  spending limit set; otherwise give dev its own project or the local Postgres.
- **A Neon project's region cannot change.** Moving means a new project and a data copy
  (done once, 2026-10-22). The old project `recall` (red-salad-87226210, us-east-2) is
  kept until its quota resets on 2026-11-01 and can then be deleted.
- **Neon, Upstash and Fly move together.** If the Fly region changes, recreate the
  database and Redis beside it.

**Order at deploy time:**

1. Neon: on a paid plan with a spending limit, create the production project in
   `us-east-1`, run the migrations and confirm it shows `alembic heads` (§1).
2. Upstash: create the production database in `us-east-1`; take its `rediss://` URL (§2).
3. R2: bucket and token (§3).
4. Fly: install `flyctl`, create the app and put its name in `fly.toml`'s `app =` line,
   deploy, set every secret (§4).
5. Then §4b to §8, and the owner actions at the end.

### OpenRouter privacy (owner, before launch)

Every OpenRouter request the API makes sends `provider.data_collection: "deny"`
(`gateways/openrouter_privacy.py`): chat, structured and tool calls, vision, embeddings,
images, Kokoro read-aloud, Whisper transcription and the Decider. OpenRouter then routes
only to providers that do not store or train on the request. In the production
account's **Settings → Privacy**, also set:

- [ ] **Training on paid models: off** ("Enable providers that may train on inputs"), and
      the same for free models. The per-request `deny` already filters these; the
      account setting holds for any call that forgot it.
- [ ] **Input/output logging: off** (OpenRouter's own prompt logging, its discount
      included). The privacy policy does not say OpenRouter keeps prompts.
- [ ] **ZDR endpoints only: off.** Measured 2026-11-30: with `data_collection: "deny"`
      every catalog route answered; the chat and background models were asked again on
      2026-12-28 (DeepSeek V4.1 Flash 1214 and 1017, Claude Haiku 5.5, Qwen4). With `zdr: true`,
      FLUX (`image-gen-model`) had no ZDR endpoint and Haiku kept only Google and Bedrock. So
      the code does not send `zdr`, and the account must not require it while a FLUX model is
      in the catalog.
- [ ] **Guardrails / allowed providers:** none that excludes Perplexity, Black Forest Labs,
      DeepInfra or Together (the only hosts of some catalog models). DeepSeek runs on dozens of
      hosts; the app takes only those under its price cap.

Re-run the probe after a catalog change: one tiny request per OpenRouter model with
`"provider": {"data_collection": "deny"}`; a 404 "No endpoints found matching your data
policy" means that model has no eligible host.

Which host answers: a reply the user watches asks for the fastest (`"sort": "latency"`),
except a maths, physics or chemistry reply on a model marked `stem_hosts_by_price` (DeepSeek),
which asks a cheap host at fp8 or better (`provider_call.STEM_HOSTS`: `order` Pareto Inference,
then Ornn, then any other, each only up to $0.08 / $0.30 per 1M tokens, `quantizations`
fp8/fp16/bf16/fp32; owner,
2026-12-19: "stem slow and chat fast", and 2026-12-29: a reliable host that does not cost much).
Until 2026-12-29 it was `"sort": "price"`, which moved between six hosts and lost the prompt's
cached start: $0.14 per 1,000 short homework replies on a 6,700-token prompt, Pareto $0.05.
Any model so marked goes there on a STEM turn, as the first model or a backup; any other
(Free's maths model, a backup not so marked) runs on its usual hosts, and a
spoken turn (live talk) is never sent there: the call would wait in silence for its first
sentence. Nor is a held worked reply (`ctx.worked`, below): it runs on the fastest hosts
(owner, 2026-12-20) (`turn_lane.stem_reply`). Measured that day on three long worked answers: fastest 1–3 s whole at $0.002–0.005, cheapest
8–12 s at $0.0003–0.0008, the first word as soon (about 0.4 s) either way; half of DeepSeek's
cheapest hosts ran fp4, which the filter leaves out. A worked reply (`ctx.worked`: a calculation
nothing verified) is held until it ends and shown whole (`accum.held_for_check`), so on the
cheap hosts its student saw only typing dots for the whole 8–12 s (and the formal reader's
wait after it), against 1–3 s on the fastest: the owner moved those to the fastest hosts
(2026-12-20), and only replies the phone shows as they are written stay cheap. Hard
questions with thinking on (low and high) began their answer text in 2–14 s there (1–4 s on
the fastest), about 135 reasoning tokens a second at the slowest host: far inside the 75 s
thinking ceiling. If the cheap hosts fail before any text (a 404 "No endpoints found" when
none matches the filter, a 429, a stall past the first-reply cap, a timeout, a 5xx), the same
model is asked again at once on its usual hosts (the cheap attempt gets the first-reply cap,
the short open wait and the thinking stall and ceiling of an attempt with a model after it),
and that failure spends no one-model user's one retry (`litellm_gateway._StemHosts`). A
failure after text was shown asks no other host and fails the turn. No try on the cheap hosts,
failed or answered, leaves a health sample (`StreamAttempt.model_failed`): routing and the
breaker, which chat shares, go by the usual hosts, which that try never asked. A failure there
(before its text or after) closes the cheap hosts to the reply's later calls (a tool round, a
repair), all of which go to the hosts its first call was routed to (whether a reply is STEM
is read once), and, when the pool is at fault, rests them for 3 minutes for every STEM turn, from the
moment the gateway sees it (`_StemHosts.failed`, not when the reply ends): a stall past the
cap, a timeout, a 429, a 5xx at once; a refused request (a 4xx, the price filter's 404 "No
endpoints found" among them) only once the model's usual hosts then answer it, since a request
any host refuses (too large, a schema) is no fault of the pool. A content filter (its error,
or an empty stream it ended) and thinking that ran out rest nothing and ask no usual hosts:
any host would repeat them (`stream_signals.ANY_HOST_CAUSES`); the empty stream is still
billed, as the provider ran its prompt (`FILTER_ENDED`). A rest is read model by model, a
backup too, at each of the reply's calls until one is seen (`stream_health.StemHostsGate`, Redis key `stem_hosts:resting:<alias>`; Redis
down asks the cheap hosts as before). A model whose breaker is open or half-open, the user's
named model, a last slot's and a Try again's included, answers on its usual hosts, so its
sample can close or reopen the breaker. Probe it too after a catalog change: the
same tiny request with `"provider": {"sort": "price", "quantizations": ["fp8", "fp16",
"bf16", "fp32"], "data_collection": "deny"}` to DeepSeek must answer. Background calls keep
OpenRouter's default (price-weighted) routing.

---

## 1. Database (Neon Postgres + pgvector)

- [ ] Create the paid Neon project in AWS `us-east-1`, beside Fly `iad` (§0)
- [ ] Enable `vector` extension: `CREATE EXTENSION IF NOT EXISTS vector;`
- [ ] Set `DATABASE_URL` as `postgresql+asyncpg://...?sslmode=require`, the
      project's **direct** endpoint (the app switches itself to the `-pooler`
      host; migrations stay on the direct one). Production boot refuses a
      `DATABASE_URL` that points at localhost, the default when it is unset.
- [ ] Run migrations: `cd apps/api && uv run alembic upgrade head`
- [ ] Confirm `uv run alembic current` matches `uv run alembic heads`

```bash
cd apps/api
uv run alembic heads
uv run alembic current
# The same single revision should be shown by both commands.
```

Every migration transaction runs with `lock_timeout = 5s` and
`statement_timeout = 4min` (`MIGRATION_LOCK_TIMEOUT`,
`MIGRATION_STATEMENT_TIMEOUT`): an `ALTER TABLE users` stuck behind a long
query fails the release command instead of queueing every request on `users`.
Rerun the deploy when the database is quieter. Schema changes are
expand/contract ([ROLLBACK.md](ROLLBACK.md#schema-changes-expand-then-contract)).

### Backups and restore (owner, before launch)

**State on 2026-12-19** (project `recall-prod`, dawn-truth-41798447, Launch plan, PG 18,
`us-east-1`; branch `production` br-calm-boat-bcz7bo9w, endpoint ep-bold-field-bcalf6r6):

- Restore window: 7 days.
- The production branch is **protected** (it cannot be deleted or reset by mistake).
- **Snapshots** on a schedule: daily at 04:00 UTC kept 14 days, and weekly on Sundays kept
  35 days, outside the restore window (`neon` console → Backup & restore).
- `pg_stat_statements` is installed, so slow queries show in the console's monitoring.
- Indexes: every foreign key has one (an account deletion's cascade never scans a
  table), and the worker's minute scans have partial indexes (`ix_todo_push_due`,
  `ix_attachments_unlinked_created`, `ix_users_engagement_scan`).
- A restore was rehearsed, and the migrations from `0144` checked on the restored copy
  ([ROLLBACK.md](ROLLBACK.md#rehearsal-before-launch-then-every-quarter)).
- Still open: a spending alert on the org, the compute's size and scale to zero at
  launch, and the copy outside Neon below.

The rollback runbook and the `0103` downgrade both assume a restorable copy of
the database. Neon keeps one through its restore window (point-in-time restore
from the write-ahead log); nothing in this repository takes backups.

- [ ] In the Neon console, find the project's restore window (project
      settings, "Instant restore" / "history retention"; the name depends on
      the console version) and note how far back it reaches on your plan (it
      differs by plan, from hours on Free to days on paid plans). Raise it to
      at least 7 days for launch: a problem found on Monday must still be
      restorable to Friday.
- [ ] Rehearse one restore before launch, never onto production: create a
      branch from a past point in time (console: Branches → create a branch
      from past data at a chosen timestamp; `neonctl branches create` can do
      the same, see Neon's docs for the flag), point a local API at it
      (`DATABASE_URL=<branch URL> uv run alembic current`), check a known row,
      then delete the branch.
- [ ] Write down who can restore and where the connection strings live. To
      recover production, restore to a branch at the last good time, verify
      it, then either repoint `DATABASE_URL` (`fly secrets set`) or use
      Neon's restore of the root branch (it keeps a backup branch of the state
      it replaced). Both lose the writes made after that time.
- [ ] Rehearse the restore runbook ([ROLLBACK.md](ROLLBACK.md#restoring-data))
      once before launch and then every quarter, and write the date and the time
      it took in the table there. A restore nobody has run is a guess.
- [ ] A copy outside Neon (plan below), for a window longer than the plan's
      restore window or an account-level disaster (a deleted project, a locked
      account, a provider outage). Point-in-time restore lives inside the same
      project it protects.

**Backup outside Neon** (`.github/workflows/db-backup.yml`, daily at 05:30 UTC). It dumps
production with `pg_dump` 18 as a read-only role, checks the archive opens, encrypts it to
an age public key and uploads it to a bucket at another provider. Until its secrets exist
it says so and stops without failing. Setting it up (owner, once):

1. **Read-only role.** `CREATE ROLE backup LOGIN PASSWORD '…'; GRANT pg_read_all_data TO
   backup;` on production. Its URL, on the **direct** host (`pg_dump` needs session state
   the pooler does not keep), is the secret `BACKUP_DATABASE_URL` of a GitHub environment
   named `backup` (Settings → Environments → New environment; deployment branches: `main`
   only, and **no** required reviewers: `production` asks a person to approve every run,
   and a daily copy must run alone).
2. **Key pair.** `brew install age`, then `age-keygen -o raylem-backup.key`. The public key
   (`age1…`, printed) is the environment variable `BACKUP_AGE_RECIPIENT`. The private key
   goes into the owner's password manager and nowhere else: without it no backup opens,
   and anyone holding it can open them all.
3. **Bucket at another provider** (Backblaze B2: private bucket, lifecycle "keep only the
   last 30 days"). An application key for that bucket with write but no delete:
   `BACKUP_S3_KEY_ID` and `BACKUP_S3_SECRET` (secrets); `BACKUP_S3_BUCKET`,
   `BACKUP_S3_ENDPOINT` (`https://s3.<region>.backblazeb2.com`) and `BACKUP_S3_REGION`
   (variables).
4. Run it once by hand (Actions → Database backup → Run workflow) and see the file land.
   A failed scheduled run emails the workflow's owner.
5. The quarterly rehearsal restores the newest copy too: `age -d -i raylem-backup.key
   raylem-<date>.dump.age > raylem.dump`, then `pg_restore --no-owner --dbname <scratch
   database> raylem.dump` into a scratch Neon branch or a local Postgres with `vector`,
   then the checks in the runbook. R2 attachments are not in the dump (§3).

Thirty days of copies outside Neon, and Neon's snapshots up to 35 days, are how long a
deleted account's rows survive in backups: the privacy policy and the account-deletion
page say 35 days.

---

## 2. Redis (Upstash)

- [ ] Create Upstash Redis database
- [ ] Set `REDIS_URL=rediss://...` (TLS URL). Production boot refuses a
      `REDIS_URL` without TLS or pointing at localhost (the default when the
      secret is missing): before this, the API booted, `/health/ready` said
      `"redis": "degraded"` with a 200, and every signed-in request got 503.
- [ ] Verify connectivity from Fly region (latency to Upstash region)
- [ ] After deploy, `API_URL=https://<api> ./scripts/qa-smoke.sh --live` must show
      readiness OK, which needs `"redis": "ok"`
- [ ] Redis holds the job stream, quota counters, rate limits and sign-out
      state. Nothing here backs it up; if Redis is lost or flushed, the worker
      recreates its consumer group by itself and queued jobs are gone
- [ ] **Eviction off (`noeviction`).** An evicting Redis drops keys when it is
      full, and under the `volatile-*` policies the keys with a TTL go first:
      revoked sessions (`revoked:jti:`, `revoked:sid:`) among them, so a
      signed-out session would work again; quota counters and chat locks too.
      With eviction off, a full Redis refuses writes, which every caller treats
      as Redis down (fail closed). In the Upstash console: the database →
      Details/Configuration → **Eviction** must be **off** (it is off by
      default; do not turn it on to "fix" a full database, raise the plan's
      size instead). On a self-managed Redis set `maxmemory-policy noeviction`.
      At boot each process reads the policy with `CONFIG GET
      maxmemory-policy`, and where that is refused (Upstash refuses it) from
      `INFO memory` (`core/redis_policy.py`): an evicting one stops a
      production boot and warns elsewhere. Upstash answers `INFO memory`
      (`maxmemory_policy:noeviction`, checked 2026-12-01); a Redis that answers
      neither logs "Redis eviction policy not readable" at boot and the console
      setting is the only guard there, so check it when the database is created.

**Cached user rows.** Each API machine keeps the user rows it has read for up to
5 minutes and checks each one, on every request and chat frame, against the
user's generation in Redis (`usergen:<user id>`, `core/user_cache.py`). Every
change the app commits to a user row (settings, consent, memory switches, the
RevenueCat plan) stores a new generation, so all machines read the row again on
their next request.

- A change made to `users` outside the app (SQL by hand, a restore) is not
  seen until each machine's copy expires: after it, run
  `DEL usergen:<user id>` for each user changed (after a restore,
  `redis-cli --scan --pattern 'usergen:*' | xargs redis-cli del`). The next
  request starts a fresh generation and reads the row.
- If Redis refuses a change's new generation (after three tries), the request
  answers `503` + `Retry-After` although the change is saved. While Redis is
  down every request is refused anyway. Once it is back, other machines can
  serve the old row until the change is made again (the phone does not retry a
  503 by itself, so the user does, after the error; a RevenueCat redelivery; a
  retried job) or for at most 5 minutes.

---

## 3. Object storage (Cloudflare R2)

Required for production attachments (`STORAGE_BACKEND=r2`).

- [ ] Create R2 bucket (e.g. `recall-attachments`)
- [ ] Create API token with R2 read/write on bucket
- [ ] Set secrets:
  - `STORAGE_BACKEND=r2`
  - `R2_ACCOUNT_ID`
  - `R2_ACCESS_KEY_ID`
  - `R2_SECRET_ACCESS_KEY`
  - `R2_BUCKET`
- [ ] Smoke-test: upload image in app → confirm object in R2 → download in chat
- [ ] Bucket lifecycle: abort incomplete multipart after 7 days. Account delete
  makes no storage call in the request: it enqueues a `storage_sweep` job (and
  schedules an `account_sweep_backstop` before its rows commit) whose worker
  `list`+`delete`s every object under `{user_id}/`, thumbnails included, retried
  until done; a key outside that prefix goes to the reaper's retry queue. Do
  not weaken `reap_orphan_attachments`. Unconfirmed original uploads are reaped
  after `attachment_pending_orphan_hours` (default 1h). Hidden clones stay until
  `attachment_orphan_grace_hours` (default 24h) — that billed window is
  intentional. Optionally add an R2 lifecycle rule
  that expires unprefixed leftovers as a last resort.
- [ ] Recovery (owner): R2 keeps no earlier version of an object unless the
  bucket has versioning or a bucket lock rule (check what the Cloudflare
  dashboard offers for the bucket; the code assumes neither). A delete is final,
  which is what account deletion needs. Decide whether that is acceptable, and
  never add a lifecycle rule that expires `{user_id}/` objects (live
  attachments). After a Neon restore to an earlier time (§1), rows can name
  objects deleted since; those attachments show as missing, and objects
  uploaded after the restore point become orphans for the reaper.

Native iOS/Android uploads are not subject to browser CORS. Before enabling the
planned web client, add an R2 bucket CORS policy that allows `PUT`/`GET` from the
exact production web origin and only the headers used by presigned uploads.

---

## 4. Fly.io API

- [ ] `fly launch` (or connect existing app to repo root; uses `apps/api/Dockerfile`)
- [ ] Scale processes: `fly scale count app=2 worker=1`. Two app Machines
      (`min_machines_running = 2`), so one host failure is not an outage; the
      worker is not covered by `min_machines_running`; pin it or jobs stop silently
- [ ] Confirm worker health:
  `fly ssh console --process-group worker -C 'curl -sf http://127.0.0.1:8001/health/ready'`
  (or check worker logs show the jobs consumer started). The worker retries
  Redis forever at boot and exits non-zero (so `[[restart]]` brings it back)
  when its jobs loop or a scheduler dies; a failing health check alone never
  restarts a Machine on Fly.
- [ ] Set **all** secrets (enforced by `validate_production_settings`):

| Secret | Required | Notes |
|--------|----------|-------|
| `ENVIRONMENT` | yes | `production` |
| `DEV_AUTH_ENABLED` | yes | `false` |
| `MOCK_LLM_ENABLED` | yes | `false` |
| `JWT_SECRET` | yes | ≥32 random chars |
| `DATABASE_URL` | yes | asyncpg URL, direct Neon endpoint; not localhost |
| `REDIS_URL` | yes | `rediss://`; not localhost |
| `GOOGLE_CLIENT_ID` | yes | Google Sign-In (ID-token audience) |
| `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY` | yes (App Review 5.1.1(v)) | A Sign in with Apple key (Apple Developer → Keys); `APPLE_PRIVATE_KEY` is the `.p8` contents. Account delete revokes the user's Apple grant with it. Production boot refuses to start without all three |
| `OPENROUTER_API_KEY` | yes | Chat + the recorded voice clip's STT in en/es/fr/pt/ru/tr (`openai/whisper-large-v3-turbo`), and every spoken reply: Kokoro, and Gemini TTS in Russian, Turkish, Amharic and as the backup (`gateways/gemini_speech_gateway.py`; no Google key since 2026-12-18) |
| `OPENAI_API_KEY` | yes, while voice is on | Live dictation and live talk's transcriber (WebRTC transcription sessions, `gpt-live-transcribe`; OpenRouter has none), and the recorded clip (voice input that cannot stream, and each live talk turn) in other languages or when Whisper fails (`gpt-4o-transcribe` for Amharic, `gpt-4o-mini-transcribe` otherwise). Production boot refuses to start without it while any of `SPEECH_LIVE_TALK_ENABLED`, `SPEECH_LIVE_DICTATION_ENABLED`, `SPEECH_TTS_ENABLED`, `SPEECH_TRANSCRIPTION_ENABLED` is on (all are by default) |
| `SENTRY_DSN` | yes | Server errors (§8). Production boot refuses to start without it |
| `SUPPORT_EMAIL` | yes | The contact on the legal pages (§7). Production boot refuses to start without it |
| `CORS_ORIGINS` | yes | Explicit origins, never `*` |
| `REVENUECAT_WEBHOOK_AUTH` | yes | Shared secret for the webhook |
| `REVENUECAT_SECRET_KEY` | yes | REST API; every access change, TRANSFER, plan sync, hourly reconcile |
| `REVENUECAT_ENTITLEMENT_ID` | no (default `recall_pro`) | Pro's entitlement; the monthly and the yearly product both grant it. The app holds the same id (`PRO_ENTITLEMENT_ID`, `features/billing/model/purchases.ts`) |
| `TAVILY_API_KEY` | if web search | |
| `TRUST_X_FORWARDED_FOR` | yes (set in `fly.toml` `[env]`) | `true` behind Fly. Unset, every per-IP rate limit keys on Fly's proxy address and becomes one global bucket; production boot logs a warning. |
| `DAILY_GLOBAL_SPEND_USD` | yes | UTC-day provider $ cap (every model call, images, voice, live talk's calls); must be > 0. At the cap new chat turns are refused: see [Load and abuse limits](#load-and-abuse-limits) |
| R2 vars | yes | See §3 |
| `RESEND_API_KEY` | yes (boot only warns; it does not refuse) | Without it nothing is emailed, and "Forgot password?" answers that it couldn't send (§8). Production boot logs `EMAIL_ENABLED=true but RESEND_API_KEY is not set` and starts, so check it is set |

Validate the file you import before `fly secrets import`:
`./scripts/validate-prod-env.sh apps/api/.env.production`. It reads only that
file (not `apps/api/.env` or your shell), and fails when `ENVIRONMENT` is not
`production`.

### Deploying

Deploy with GitHub **Actions → Deploy**, run on `main`. A gate job (no secrets)
refuses any other branch and any commit whose API CI (or Mobile CI, for the
EAS build) push run has not passed for that commit's code; then the deploy job
runs in the GitHub environment `production`. `scripts/deploy-api.sh` is the
break-glass path from a laptop: it refuses a dirty tree or a branch other than
an up-to-date `main` unless `--force`.

- [ ] **Owner:** Settings → Environments → `production`: add yourself (and
      anyone else) as **required reviewers**, set **deployment branches** to
      `main` only, and move `FLY_API_TOKEN` and `EXPO_TOKEN` there as
      environment secrets (delete the repository-level copies) so no other
      job can read them. `FLY_API_TOKEN` should be a deploy token for this app
      (`fly tokens create deploy --app "$(./scripts/fly-app-name.sh)"`), not a personal token.
      GitHub offers environments in private repositories on Pro, Team and
      Enterprise plans, and required reviewers there only on Enterprise; on a
      plan without them the gate job and the main-only checks still apply,
      but nobody has to approve.
- [ ] **Owner:** the `preview` environment (EAS Update to the preview channel)
      needs `EXPO_TOKEN` too, if it is moved off the repository.
- [ ] Bumping a pinned action or CLI (`setup-flyctl` commit and flyctl
      version, `expo-github-action` commit and eas-cli version,
      `pnpm/action-setup` commit) is a reviewed change to the workflow.

What one deploy does (`fly.toml`):

1. `release_command` runs `alembic upgrade head` once, with the bounded lock
   and statement timeouts (§1). If it fails, nothing is replaced.
2. `strategy = "bluegreen"`: a new Machine boots next to each old one (app and
   worker), traffic moves only after the new Machines pass their health checks,
   then the old ones are stopped. The org needs room for one extra Machine per
   running Machine during the deploy (two app, one worker). For a moment two workers run; job leases, dedupe
   keys and scheduler locks make that safe.
3. An old Machine gets Fly's stop signal (`kill_signal = "SIGINT"`), then
   `kill_timeout = 45` seconds: uvicorn's `--timeout-graceful-shutdown 30` lets
   in-flight requests finish, chat turns get 20 s to finish and the rest are
   stopped and saved ([Deploys and in-flight replies](#load-and-abuse-limits)),
   and lifespan shutdown drains background work for up to 10s. The worker leaves unfinished jobs pending for
   the new worker. Keep these numbers in step in `fly.toml` and
   `apps/api/Dockerfile` (`app/tests/test_deploy_config.py` checks them).
4. The workflow smoke-checks `https://<app>.fly.dev`, the name `fly.toml` sets
   (readiness must report `"redis": "ok"`). The image is labelled `git-<sha>`
   (`fly releases --image` maps a release back to its commit).

```bash
# Full check after a deploy (needs flyctl auth and uv): API readiness with
# Redis, worker health, alembic current on Fly == alembic heads here.
API_URL=https://<your-api> ./scripts/verify-production.sh --live
```

- [ ] Health monitor: `GET /health` (liveness) and `GET /health/ready` (Postgres;
      Redis may report `degraded` without 503 — alert on that too, §8).
      `GET /health/dependencies` answers 503 (with `Retry-After`) when either
      Postgres or Redis is down: the phone's connection check and the outside
      uptime monitor (§8) read it, and Fly's checks never do
- [ ] **Measure before launch:** `[http_service.concurrency]` is `type =
      "requests"`, `soft_limit = 150`, `hard_limit = 200` per Machine. Whether
      Fly's proxy counts each open chat WebSocket as one in-flight request for
      its whole life (so 200 idle sockets would fill the Machine and queue
      every REST call) was not confirmed from Fly's docs here. Load-test one
      Machine with ~200 open `/ws/chats/{id}` sockets plus REST traffic
      (`scripts/loadtest/chat_ws.js` against staging, [SCALING.md](SCALING.md#load-test)) and watch
      Fly's proxy concurrency metrics and any 503s or queueing. If sockets count, use
      `type = "connections"` with limits sized to sockets plus REST
      connections, or scale out on `soft_limit`; do not leave it to launch day.
- [ ] RevenueCat webhook → `https://<api>/webhooks/revenuecat` with `Authorization` header
- [ ] Plans and store products set up per [§4b](#4b-plans-and-revenuecat-free-and-pro)

---

## 4b. Plans and RevenueCat (Free and Pro)

Two plans: Free and Pro, the one paid plan. Pro is billed monthly or yearly,
with a 3-day free trial; both store products grant the same entitlement, so the
billing period lives only in the store and the server never sees it. "Pro" is a
working name: the app shows it from i18n, so renaming it is a copy change. The
server only knows the ids `free` and `pro`.

| | Free | Pro |
|---|---|---|
| Models | free pool | all; Auto's everyday turns on the stronger model |
| Chat messages / day | 10 | unlimited |
| Tokens / day (cost guardrail) | 400k | 15M (Pro's only daily stop) |
| Voice input / day | — | 100 |
| Natural read-aloud | — (phone voice only) | 100,000 characters / day, counted per clip served; past them the phone's own voice reads (with a one-line note) |
| AI images / day | 3 | 30 |
| Reference-photo lookups / day | follow messages | 30 |
| Web searches (Tavily) / day | follow messages (one a turn) | 40, then none (no DuckDuckGo) |
| Photo uploads / day | follow messages | follow messages (no count) |
| Document uploads / day | follow messages | 100 |
| Scanned PDFs OCR'd / day | follow messages | 100 (each copy a resend makes counts) |
| File size (every upload) | 10 MB | 10 MB |
| Library storage | 400 MiB | 4 GiB |
| Live talk | — | 60 min / billing month (from the paid period's start day); a free trial 10 min in all |
| Provider dollars / day (every feature together) | $0.50 | $5 |

Owner's limits, 2026-11-24. "Follow messages" (`FOLLOW_MESSAGES` / `_PRO`, a list of
allowances per plan) means no daily count of its own: an upload is allowed while the
account has a message left today and does not use one up (the send does; with none
left it is refused `quota_exceeded`, the chat's own words); a turn's search or photo
lookup, and a sent scanned PDF's OCR, are covered by that turn's message, and at most
one search of the user's a turn reaches the providers; a money turn's rate lookups (at most two, each
kept for every user, misses for 15 minutes) search beside it on its reservation
(`web_search.side_search_budget`), and so does the one look for a linked file that is
missing. Past Pro's 40 searches a turn searches
nothing, not even DuckDuckGo, and the reply says today's searches are used up and
reset tomorrow; DuckDuckGo stands in only when Tavily itself fails. What bounds uploads
that are never sent: the 10 MB per file. A profile photo or an AI picture's reference
photo (`purpose` `avatar` / `reference` on the presign) needs no message left: it goes
out with none. A chat upload's refund gives back only a slot its presign recorded
taking (`attachments/quota.record_upload_slot`). Bounds besides: the 10 MB per file (presign, the API's own upload and the stored
R2 object are each held to it), the Library total (checked at every presign, one
presign at a time per account) and the per-minute request limits.

Every number is a setting in `core/settings/plans.py` (`<NAME>` for Free,
`<NAME>_PRO` for Pro; see `apps/api/.env.example`). A metered feature belongs to
a plan when its number is above zero, so moving a feature between plans is a
secret change, not a release. `modules/billing/entitlements.py` is the one place
that decides; the server refuses (403) anything a plan lacks, whatever the app
shows.

**Prices are never in code.** Set them in App Store Connect and Play Console;
the app shows the store's localized price from the RevenueCat offering.

### What to create (owner)

1. **App Store Connect** — one subscription group (e.g. "Raylem") holding two
   auto-renewable subscriptions to Pro: a monthly one (e.g. `raylem_pro_monthly`)
   and a yearly one (e.g. `raylem_pro_yearly`), at the same level, so a switch
   between them is a crossgrade. If a Pro product already exists, keep it as the
   monthly one.
2. **Play Console** — one subscription (e.g. `raylem_pro`) with two base plans,
   monthly and yearly.
3. **Free trial** — a 3-day free trial as an introductory offer on both store
   products: in App Store Connect, an introductory offer (free, 3 days) on each
   subscription; in Play Console, an offer with a free-trial phase (3 days) on
   each base plan, for new subscribers. The store handles eligibility; the trial
   grants the entitlement like a purchase, so the server needs nothing for it.
4. **RevenueCat → Entitlements** — one entitlement, `recall_pro` (owner,
   2026-12-04; the app and the server read this id). Attach both products,
   `monthly` and `yearly` (both stores, and the Test Store's), to it.
   The plan the server keeps is still `pro`: the entitlement id is only
   RevenueCat's name for it.
5. **RevenueCat → Offerings** — the current offering holds the standard
   **`$rc_monthly`** and **`$rc_annual`** packages, each with its store products.
   The app draws its own plans page from them; it shows no RevenueCat Paywall.
6. **RevenueCat → Customer Center** — set it up (its screens, the cancel survey, the
   refund and change-plan options). Settings → Manage subscription opens it for a Pro
   user (`purchases.presentCustomerCenter`, `react-native-purchases-ui`); where it
   cannot open (Expo Go, a build with no store key, or it fails) the store's own
   subscriptions page opens instead.
7. **RevenueCat → Project settings** — keep restore behavior **Transfer to new
   App User ID** (the default). Two accounts on one Apple ID: the account that
   restores gets the plan and the other drops to Free on the TRANSFER webhook.
8. **Webhook** — the URL and auth from §4. The server re-reads the subscriber on
   every event that can change access; BILLING_ISSUE (grace period),
   SUBSCRIPTION_PAUSED and auto-renew-off CANCELLATION keep access until
   EXPIRATION. The worker re-checks every paid row hourly
   (`BILLING_RECONCILE_INTERVAL_SECONDS`).
9. **Deploy order** — migrate (`0135_one_paid_plan` moves any `plus` row to
   `pro` and narrows `ck_users_plan` to `free` and `pro`), deploy the API, then
   ship the app build with the new offering.

### Test purchases and App Review

A sandbox or test purchase costs nothing: TestFlight builds, sandbox Apple IDs and Google
Play license testers all buy in the store's sandbox, and App Review tests its build there
too ("App Review tests in Sandbox", RevenueCat's App Store rejections page). RevenueCat
marks each such purchase (`is_sandbox` on the subscriber's product record, `environment:
SANDBOX` on its webhook events) and, by default, grants its entitlement to anyone.

The server counts a sandbox purchase only where it should (`subscription.sandbox_purchases_count`):

- **Development** (`ENVIRONMENT=development`): always, for StoreKit and test-track work.
- **Production**: only for an account in `REVENUECAT_SANDBOX_ALLOWED_USER_IDS` (a JSON list of
  account ids, the same id the app gives RevenueCat). The webhook ignores every other sandbox
  event, and the phone's sync, the TRANSFER re-read and the hourly reconcile read a sandbox
  product's entitlement as not there. Empty (the default): no tester's free purchase makes a
  production account Pro.

How App Review gets Pro (owner, each submission):

1. Before submitting a build, set `REVENUECAT_SANDBOX_ALLOWED_USER_IDS='["*"]'` on the API
   (`fly secrets set`): the reviewer may sign in with their own Apple ID instead of the
   [store-review account](#store-review-sign-in-owner), so their account id is not known
   ahead, and every account's sandbox purchase then counts.
2. Once the build is approved (or rejected), set it back to `[]`, or to the ids of known
   testers (their `users.id`, found by email). While `*` is set, any TestFlight or license tester gets Pro by buying, so
   keep the window short.
3. **Confirm with one staging purchase** before the first submission: buy the monthly trial
   with a sandbox Apple ID and a Play license tester against a production-mode API, once with
   the list empty (stays Free) and once with that account's id in it (Pro). RevenueCat's
   subscriber record is documented to carry `is_sandbox`, but the Play license tester case is
   not spelled out in its docs.

RevenueCat's own **Sandbox Testing Access** setting (Project settings) can also limit who a
sandbox purchase grants entitlements to; it is not needed with the server's rule, and if used
it must still let App Review's purchases through.

### Live talk minutes

Minutes count per **billing month**: the month that starts on the day the paid period
started (`users.plan_period_started_at`, the entitlement's `purchase_date` from RevenueCat's
subscriber record, saved by the webhook, the sync after a purchase or restore, and the hourly
reconcile, which also catches a renewal whose webhook was lost; every
month of a yearly plan too), 60 a month (`MONTHLY_LIVE_TALK_MINUTES_PRO`). A free trial
(`period_type` `trial`, `users.plan_trial`) gets `LIVE_TALK_TRIAL_MINUTES` (10) for the whole
trial; its first paid month starts fresh. An account the store named no period for falls
back to the UTC calendar month (`services/quota/live_talk.live_talk_cycle`).

Live talk runs on the server (`modules/speech/live_socket.py`; `docs/LIVE_TALK.md`): the phone
sends each spoken turn up a socket, as the words the call's transcriber wrote or as a recorded
clip the server transcribes, and the server answers with the chat's own turn and speaks the
reply. The server charges each turn as it ends, finished or failed
(`quota.charge_live_talk_seconds`): the user's speech (a clip's: the phone's length, held
between what the clip's size allows at 16 and 256 kbit/s; a text turn's: the phone's length,
held to at least what its words take to say and at most the time since the turn before) plus
the reply's audio sent. A reply stops at the month's minutes, as a typed Stop, and the call ends
after it. Silence and the wait for a reply are not charged. The phone starts no call with
less than `LIVE_TALK_MIN_SESSION_SECONDS` (60) left (`/speech/live`); the server refuses a call
with none left, and a turn with nothing left is refused and ends
the call. The call's transcriber (`modules/speech/live_listen.py`) is hung up when the socket
closes and by the `dictation_hangup` job after an hour; nothing else runs once the
socket closes, except the turn still saving its reply.

Live talk's cost is its parts, each counted as those calls are elsewhere, toward everyone's
spend and the user's ceiling: the transcription (the call's transcriber about $0.017 a minute of
call, logged per call as `live_talk_listen`; a recorded clip by `STT_ROUTES`' estimates), the chat
turn (its own token accounting), and each spoken clip by its characters at its engine's rate.
Measured 2026-12-15 on the branch API (12 English and 4 Amharic turns): about $0.004-0.007 a
minute of conversation in English and $0.016 in Amharic, against gpt-realtime-2.1's audio
rates ($32 per 1M input audio tokens, $64 per 1M output, at 10 and 20 tokens a second: about
$0.07 a minute for the same conversation before its context re-reads). Gemini TTS is read
through OpenRouter on its account, so it needs no Google key or Google tier.

Live dictation (the composer mic in a dev build) uses the same pattern for an OpenAI
transcription-only session (`gpt-live-transcribe`, about $0.017 a minute against the
recorded path's Whisper Large V3 Turbo on OpenRouter, $0.0002-0.0007 a minute, or
`gpt-4o-mini-transcribe`, about $0.003, for Hindi, or `gpt-4o-transcribe` for Amharic): `POST /speech/dictation/session` takes one of the day's
`speech_transcription` slots and keeps the secret, `/dictation/connect` opens the call and
schedules a `dictation_hangup` job for `SPEECH_DICTATION_MAX_SECONDS` (45) plus 15 s, and
`/dictation/end` hangs up at once (`modules/speech/dictation.py`). A take that heard nothing
gets its slot back, at most 10 a day. The phone records from the tap while the call connects
and sends that clip to `/speech/transcribe` with `dictation_call_id`: it takes the take's own
slot (once, while the take holds it), so a take costs one voice input, and its spend is
recorded as any clip's. `SPEECH_LIVE_DICTATION_ENABLED=false` sends every
phone to the recorded upload; `SPEECH_DICTATION_MODEL=gpt-4o-mini-transcribe` keeps it live
at the cheaper price; the take still lands whole at the stop, its last words a little later.

### QA (sandbox / test track)

- [ ] Free: mic and live talk open the plans; read-aloud uses the phone voice;
      3 AI images, then the limit message
- [ ] Start the free trial (monthly): Pro at once, with no charge; voice input,
      read-aloud and live talk work, and Settings shows minutes left; a 2-minute
      call takes about 2 minutes
- [ ] Buy yearly with a fresh sandbox account: Pro, and the trial is offered
      only to an account that has not had one
- [ ] Monthly → yearly: one subscription in the store afterwards; still Pro
- [ ] Cancel, let it expire: back to Free on the next request
- [ ] Refund (support): back to Free; restore on a second device; sign in as a
      second account on the same Apple ID and restore (TRANSFER)

---

## 5. Mobile (EAS)

- [ ] Configure EAS project ID in `apps/mobile/.env` / EAS secrets
- [ ] Set `EXPO_PUBLIC_API_URL=https://<api-host>`
- [ ] Set Google client IDs (iOS + web) in EAS secrets
- [ ] Set RevenueCat API keys per platform
- [ ] Register **both** Android release SHA-1s with Google Cloud, not only the EAS
      one: see [§6](#6-google-sign-in)
- [ ] Release builds pass the config guard for API URL, EAS project ID, Google
      client IDs, and the platform's RevenueCat SDK key. A production build (or
      production update) takes only the store's key, `appl_` for iOS and `goog_`
      for Android: the Test Store's `test_` keys in the local `.env` are refused.
- [ ] **Push notifications (owner).** Reminders and the engagement pushes go through
      Expo's push service, which needs each store's credentials:
  - **Android (FCM V1):** in the Firebase console, add a project (or use the Google
    Cloud project `recall-500819`), add an Android app with package `com.raylem.app`,
    and download its `google-services.json`. Commit it at
    `apps/mobile/google-services.json`: it is no secret (it ships inside the APK), and
    one committed copy is what `eas build`, `eas update` and the update workflow's
    fingerprint check all read, so the build's native fingerprint and the update's agree
    ([OTA updates](#over-the-air-updates-eas-update)). `app.config.ts` points
    `android.googleServicesFile` at it when it is there. Then create a
    Firebase service account key (Project settings → Service accounts → Generate new
    private key) and upload it with `eas credentials` → Android → production →
    Google Service Account → "Push Notifications (FCM V1)". Without the file the
    Expo push token cannot be fetched and no push reaches an Android phone, so the
    config guard stops an Android release build on the EAS worker while the file is not
    committed.
  - **iOS (APNs):** `eas credentials` → iOS → production → Push Notifications: let EAS
    create the APNs key (or upload one made under Certificates, Identifiers &
    Profiles → Keys with Apple Push Notifications service).
  - Leave Expo's "Enhanced push security" off: the API sends without an Expo access
    token (`gateways/expo_push_gateway.py`).
- [ ] Crash reporting: `EXPO_PUBLIC_SENTRY_DSN` turns on Sentry. A **production**
      build or update stops at its config check without it (`easBuildConfig.js`): without it a
      crash on a user's phone reaches no one, and an update without it would turn
      reports off on every phone that takes it. A preview build may go without. A
      release build with it uploads source maps and debug symbols, and Sentry's
      Xcode and Gradle steps fail the build at its end when that upload fails. So
      when the DSN is set, the config guard stops the build on the EAS worker
      unless all three are set:
  - `SENTRY_ORG` and `SENTRY_PROJECT` (the slugs; Plain text)
  - `SENTRY_AUTH_TOKEN` (a Sentry organization auth token; **Secret**)

  To ship without uploads (crash stacks stay minified), set
  `SENTRY_DISABLE_AUTO_UPLOAD=true` instead. The check runs only on the build
  worker (`EAS_BUILD`): EAS keeps Secret variables out of the config that
  `eas build` and `eas update` resolve locally.
- [ ] **Owner:** with the DSN set, add the GitHub secret `SENTRY_AUTH_TOKEN`
      (the same Sentry token) to the `production` and `preview` GitHub
      environments. **Publish app update** uploads each update's source maps to
      Sentry after publishing it, matched to crashes by the Debug ID every bundle
      carries (`metro.config.js`), and refuses to publish while the DSN is set
      and the token is missing (or set `SENTRY_DISABLE_AUTO_UPLOAD=true` in EAS).
      EAS's own copy is a Secret, which the workflow cannot read.
- [ ] The app starts Sentry before its first screen (`lib/sentryStart.ts`), so
      a crash at launch or right after an update is reported. Events name the
      build's update channel as their environment (`production`, `preview`,
      `development`); `release` and `dist` stay the SDK's own, the names the
      store build's maps are uploaded under.
- [ ] Build:
  ```bash
  cd apps/mobile
  eas build --platform ios --profile production
  eas build --platform android --profile production
  ```
- [ ] Submit to App Store / Play Console (see [Store submission](#store-submission-owner))
- [ ] On-device QA per [`docs/QA_MATRIX.md`](QA_MATRIX.md), including the iPad
      and store-build passes

### What the store build declares

`app.json` asks only for what the app uses, so review sees no unexplained
permission. Changing any of it is a native change: it changes the native
fingerprint, so it needs a new store build ([Over-the-air updates](#over-the-air-updates-eas-update)).

- **iOS purpose strings** have one copy, `native-locales/en.json`: `app.config.ts`
  writes it to `ios.infoPlist` and to every config plugin option that writes the
  same key (`lib/__tests__/appStoreConfig.test.ts` checks this), because the
  plugins' order decides which text wins. One
  microphone string covers dictation and Live Talk; one camera string covers
  photo attachments and the maths scanner.
- **No background audio.** Read-aloud stops and Live Talk hangs up when the app
  leaves the foreground, so `expo-audio` has `enableBackgroundPlayback: false`:
  no `UIBackgroundModes` on iOS, no foreground service on Android.
- **Not declared:** Face ID, Always location and Android media read access
  (`READ_MEDIA_*`; saving to the gallery is write-only and the photo picker needs
  none), plus WebRTC's `SYSTEM_ALERT_WINDOW` and `BLUETOOTH`
  (`android.blockedPermissions`). No motion and no temporary precise location:
  `expo-location`'s `motionUsagePermission: false` compiles its Core Motion code
  out (`EXPO_LOCATION_DISABLE_MOTION`), so the binary uses no motion API and needs
  no `NSMotionUsageDescription` (ITMS-90683 does not apply).
- **Translated prompts:** each usage description is in every app language
  (`app.json` `locales`, `native-locales/<lang>.json`, written to `<lang>.lproj/InfoPlist.strings`
  by prebuild); `lib/__tests__/appStoreConfig.test.ts` holds every file to every key.
- **Export compliance:** `ios.config.usesNonExemptEncryption: false` (HTTPS
  only), so App Store Connect does not ask on every build.
- **Privacy manifest:** `ios.privacyManifests` in `app.json`, which `expo prebuild`
  writes to `ios/Raylem/PrivacyInfo.xcprivacy`. It lists the data the app
  collects (the [App Privacy answers](#app-privacy-answers-draft) below) with
  `NSPrivacyTracking: false`, and the one required-reason API the app's own code
  reaches: file timestamps, `C617.1`, for the modification times and sizes of its
  own cache and document files, read through `expo-file-system` (whose manifest
  gives only the SDK wrapper reason, `0A2A.1`). Each SDK declares its own
  required-reason APIs (user defaults, system boot time, disk space) in its
  manifest, and `pod install` copies them into the app's (React Native's privacy
  manifest aggregation, on unless `apple.privacyManifestAggregationEnabled` is
  `false`). `lib/__tests__/appStoreConfig.test.ts` holds both lists.
- Expo's dev launcher adds a local-network prompt to Info.plist; its own Release
  build phase ("Strip Local Network Keys for Release") removes it from store builds.

### Store submission (owner)

- [ ] **Subscriptions ship with the first build.** Submit both products from
      [§4b](#4b-plans-and-revenuecat-free-and-pro) (Pro monthly and yearly, each
      with its 3-day free trial) for review together with the first app version
      (App Store Connect: add them on the version page under In-App Purchases and
      Subscriptions; Play: activate both base plans and the trial offers). A product that is not approved does not load.
- [ ] **RevenueCat offering first.** The current offering must hold the
      `$rc_monthly` and `$rc_annual` packages before review. Without them the
      plan sheet's buy buttons stay disabled (`features/billing/components/UpgradeSheet.tsx`),
      and a paywall that cannot buy is rejected.
- [ ] **App Review notes:** sign in with the store-review account: give its
      email and password in the review notes (App Store Connect: App Review
      Information → Sign-In Information; Play Console: App content → App access),
      and tell the reviewer to tap "I have an account", then "Continue with email",
      and type the email and password
      ([Store-review sign-in](#store-review-sign-in-owner)). The line under the
      sign-in buttons says "By continuing, you agree that AI services like OpenAI and
      Anthropic answer your chats, and to the Terms and Privacy Policy", with both
      links in it; the Privacy Policy describes the third-party AI processing of
      chats and voice. The server records that tap as the
      account's AI-data consent with the sign-in. Chat, memory, to-dos
      and the maths scanner work on Free. Voice input, read-aloud and Live Talk
      need Pro: start the free trial or buy it with the sandbox account (no
      charge) to test the microphone features. Before submitting, set
      `REVENUECAT_SANDBOX_ALLOWED_USER_IDS='["*"]'` so that purchase grants Pro, and set
      it back after review ([Test purchases and App Review](#test-purchases-and-app-review)).
- [ ] **After the first upload**, watch App Store Connect email for
      **ITMS-91053** (the binary uses a required-reason API that no privacy
      manifest declares). If it names an API category, add it with the right
      reason under `ios.privacyManifests.NSPrivacyAccessedAPITypes` in `app.json`
      (and in the test's list) and rebuild.
- [ ] **App Privacy (App Store) and Data safety (Play):** answer from the
      [draft below](#app-privacy-answers-draft). None of it is used for tracking
      or sold. Play's Data safety form asks for the same data in its own
      categories: [Play draft](#play-data-safety-answers-draft).
- [ ] Play Console → App content: the build declares no `READ_MEDIA_*` or
      foreground-service permission, so the photo and video permissions and
      foreground service declarations do not apply

#### Store-review sign-in (owner)

App Review and Play review need an account to sign in with, and they cannot receive our
emailed codes or use our Google or Apple accounts. The store-review account
(`modules/account/review_login.py`) is made on its first sign-in: the reviewer taps the login
screen's "I have an account", then "Continue with email", and types its email and password. Turn
it on for each store review and off after. It is off unless both
`REVIEW_LOGIN_EMAIL` and `REVIEW_LOGIN_PASSWORD_HASH` are set; production refuses to boot
with only one of them, or with a hash that is not one. The account is an ordinary Free
account made on its first sign-in, so the reviewer starts the trial in the store's sandbox
([Test purchases and App Review](#test-purchases-and-app-review)). A wrong email and a wrong
password get the same answer, and tries are limited to 10 a minute per address and per
email.

1. Pick an address for the account that is not anyone's Google or Apple sign-in (for
   example `review@getraylem.com`), and a long random password (a password manager's, 20
   characters or more).
2. Make its hash. The password is typed at a hidden prompt, twice, and only the hash is
   printed:

   ```bash
   cd apps/api
   uv run python -m app.modules.account.review_password
   ```

3. Stage both on Fly (the hash goes in single quotes: it holds `$`):

   ```bash
   fly secrets set --app recall-learn-api --stage \
     REVIEW_LOGIN_EMAIL='review@getraylem.com' \
     REVIEW_LOGIN_PASSWORD_HASH='scrypt$16384$8$1$…'
   ```

4. Put the email and password in each store's review notes (App Store Connect: App Review
   Information → Sign-In Information; Play Console: App content → App access, "All or some
   functionality is restricted", with the instruction to tap "I have an account", then "Continue with email").
5. To change the password, make a new hash and set it again. To turn the password sign-in off once
   the review is done (everyone else's email sign-in stays),
   unset both
   (`fly secrets unset REVIEW_LOGIN_EMAIL REVIEW_LOGIN_PASSWORD_HASH`); the account stays
   and can be deleted in the app like any other. Set them again before the next update goes
   to review: every update is reviewed.

#### Age rating: 13+ (owner)

Raylem is for people 13 and older: the Terms say so (`content/terms.py`, "You must be at least
13 years old"; under the age of majority, with a parent's or guardian's permission), and the
privacy policy says it is not meant for children under 13. The store listings are framed for
13+ to match: no "for kids" wording, no Kids category, no Designed for Families. Answers to
record in each questionnaire (owner submits; change this list if an answer changes):

**App Store Connect → App Information → Age Rating** (the 2025 questionnaire):

| Question | Answer | Why |
|---|---|---|
| Parental controls | No | The app has none |
| Age assurance | No | Age is not verified; the Terms set 13+ |
| Unrestricted web access | No | Links open in the browser outside the app; the HTML preview is sandboxed and loads no site of the user's choosing |
| User-generated content shared with others | Yes | Share makes a public link to a copy of the chat (`modules/sharing/`) that anyone holding it can read. An app user reports a link through Help (the support email), and the owner deletes it with the [local admin](#local-admin), as its sharer's own delete does. The public page (`GET /s/{id}`) has no report path, by the owner's choice (2026-12-20): it is there to spread the app; `SHARE_LINKS_ENABLED=false` turns every link off |
| Messaging and chat with other people | No | The user chats with an AI only |
| Advertising | No | |
| Gambling (simulated or real), contests | No | |
| Violence, horror, sexual content or nudity, mature or suggestive themes | None | The app shows none of its own; AI replies follow their providers' safety rules |
| Profanity or crude humor | Infrequent/Mild | In banter a reply may say "damn" or "oh shit" as a friend would, never to someone the chat or memory hints is under 18 |
| Alcohol, tobacco or drug use or references | Infrequent/Mild | It can answer a question about them (chemistry, health) |
| Medical or treatment information | Infrequent/Mild | It can answer health questions; the Terms say it is not professional advice |
| Made for Kids | No | |

The result must come out at **13+** (raise to 16+ only if the questionnaire insists; never
below 13+). **Age Ratings Override**: none.

**Google Play Console → App content:**

- **Content rating (IARC):** category "All Other App Types" (a reference/AI assistant).
  Violence, sexuality, language, controlled substances, crude humor: No (the app's own
  content); interacts with other users: No; shares the user's location with other users: No;
  digital purchases: Yes (Pro); unrestricted internet access: No. Expect Teen / PEGI 12 /
  USK 12; the IARC certificate replaces it if it differs.
- **Target audience and content:** age groups **13–15, 16–17 and 18 and over** only, never
  under 13, so the app is outside the Families policy. "Appeal to children": No.
- **AI-generated content:** Raylem generates text and images with AI. Play's policy asks for
  an in-app way to report offensive output: the thumbs-down on every reply ("Bad response")
  is that report.
- **News app:** No. **Government app:** No. **Health app:** No.

#### App Privacy answers (draft)

The same rows as the privacy manifest (`ios.privacyManifests` in `app.json`) and
the hosted privacy policy (`apps/api/app/content/privacy_policy.py`). "Linked"
means tied to the account. Tracking (Apple's sense: combining with other
companies' data for advertising, or sharing with data brokers) is **No** for
every row, and the manifest says `NSPrivacyTracking: false`.

| App Store Connect data type | Linked | Tracking | Purposes | What the app collects |
|---|---|---|---|---|
| Contact Info → Email Address | Yes | No | App Functionality | Sign-in; new-password codes; welcome and receipt emails |
| Contact Info → Name | Yes | No | App Functionality, Product Personalization | Sign-in and profile name; the greeting and the model's answers use it |
| Location → Precise Location | Yes | No | App Functionality | A nearby or "where am I" message carries the phone's coordinates; when the phone finds no place name, the label sent is the coordinates to four decimals, which reaches the model and the web search |
| Location → Coarse Location | Yes | No | App Functionality | The city, region and country saved while Use my location is on |
| User Content → Photos or Videos | Yes | No | App Functionality | Attached photos, maths scans, the profile photo |
| User Content → Audio Data | Yes | No | App Functionality | Voice input and Live Talk: the mic streamed to OpenAI for transcription, or a recorded clip sent through Raylem's server to OpenAI or the Whisper host on OpenRouter; Raylem keeps the text, not the audio. Live Talk's replies are spoken from their text by Kokoro (OpenRouter) or Google's Gemini |
| User Content → Other User Content | Yes | No | App Functionality, Product Personalization | Messages, chats, memory, to-dos, attached files, custom instructions, thumbs-up/down feedback |
| Identifiers → User ID | Yes | No | App Functionality, Analytics | The account id, also RevenueCat's app user id; product events are stored under it |
| Identifiers → Device ID | Yes | No | App Functionality, Analytics | This install's id (`lib/installationId.ts`), sent with the push token and product events; the push token |
| Purchases → Purchase History | Yes | No | App Functionality, Analytics | Plan and subscription status (RevenueCat); purchase started, succeeded and failed events |
| Usage Data → Product Interaction | Yes | No | Analytics | Metadata-only product events: paywall views, purchase outcomes, notification permission, how a chat turn ended |
| Diagnostics → Performance Data | Yes | No | Analytics, App Functionality | How quickly replies start (bucketed product events); Sentry traces when the DSN is set |
| Diagnostics → Crash Data | No | No | App Functionality | Sentry crash reports when the DSN is set: no user id, no message text (`lib/sentry.ts`) |
| Diagnostics → Other Diagnostic Data | Yes | No | App Functionality | Sentry error reports (a screen or message that failed to draw, store and push failures), same rules; a chat that could not be created or read, a failed upload or purchase, and a reply block the app would not draw or that crashed carry ids and codes only, never message text. Linked because the server's error reports are tagged with the account id (`core/log_context.py`), kept so a support request can find them (owner's choice, 2026-11-30); the phone's carry no user |
| Other Data → Other Data Types | Yes | No | App Functionality, Product Personalization | Optional profile fields (age, country, job); each signed-in session's device name or model |

Not collected: phone number, physical address, contacts, health or fitness,
financial info (Apple or Google take payment), browsing history, search history
(the app has no search of saved chats) and advertising data.
Sensitive Info is not a row of its own: memory keeps or uses a sensitive fact only
when the user asks it to remember one or turns on Include sensitive topics, which is
off for every account (owner, 2026-11-30; migration `0142`), and it is then the
user's own words (Other User Content). The iOS privacy manifest needs no change for
it: it declares no Sensitive Info type, and with the switch off by default the app
collects none unasked. The Crash Data and Other Diagnostic
Data rows, and Sentry's share of Performance Data, apply only when the store
build sets `EXPO_PUBLIC_SENTRY_DSN`; the Sentry SDK's own manifest declares them
in every build.

#### Play Data safety answers (draft)

The same facts in Play Console's categories (App content → Data safety). Matches the
code as of 2026-11-30; re-check with the App Privacy table above and the privacy policy
whenever either changes.

- **Does your app collect or share any of the required user data types?** Yes.
- **Is all of the user data collected by your app encrypted in transit?** Yes (HTTPS and
  WSS to the API; TLS to every provider).
- **Do you provide a way for users to request that their data is deleted?** Yes: in the
  app (Settings → Data controls → Delete your account) and on the web
  (`https://<api-host>/legal/delete-account`).
- **Shared:** No for every row. Each outside service that receives data processes it for
  Raylem (OpenRouter and the model hosts it routes to, with `data_collection: "deny"`;
  OpenAI; Mathpix; Tavily; R2, Neon, Upstash, Fly, Sentry, Resend, RevenueCat, Expo), which
  Play does not count as sharing. Two transfers are the user's own action, also not sharing:
  a search the user's question needs, which falls back to DuckDuckGo when Tavily fails, and
  a chemical name sent to PubChem (no account data). Owner to confirm.
- **Processed ephemerally:** No for every row (each is saved, or sent with a message that is).

| Play category → type | Collected | Required or optional | Purposes | What and why |
|---|---|---|---|---|
| Location → Approximate location | Yes | Optional (Use my location) | App functionality | City, region and country saved while Use my location is on |
| Location → Precise location | Yes | Optional | App functionality | A nearby or "where am I" message carries the phone's coordinates (not saved to the account) |
| Personal info → Name | Yes | Required | App functionality, Personalization, Account management | Google or Apple sign-in name; profile name |
| Personal info → Email address | Yes | Required | App functionality, Account management, Developer communications | Sign-in, including new-password codes; welcome and receipt emails |
| Personal info → User IDs | Yes | Required | App functionality, Analytics, Account management | Account id (also RevenueCat's app user id); product events and server error reports carry it |
| Personal info → Other info | Yes | Optional | App functionality, Personalization | Optional profile fields (age, country, job), custom instructions |
| Financial info → Purchase history | Yes | Optional | App functionality, Analytics | Plan and subscription status (RevenueCat); purchase outcome events. Payment itself is Google's |
| Messages → Other in-app messages | Yes | Required | App functionality, Personalization | Chat messages and replies, sent to the model providers to answer them |
| Photos and videos → Photos | Yes | Optional | App functionality | Attached photos, scans, profile photo, AI images |
| Audio → Voice or sound recordings | Yes | Optional | App functionality | Voice input and live talk audio: streamed to OpenAI for transcription, or a recorded clip sent through Raylem's server to OpenAI or the Whisper host on OpenRouter; the text is kept, not the audio. Replies are spoken from their text by Kokoro (OpenRouter) or Google's Gemini |
| Files and docs | Yes | Optional | App functionality | Attached documents and the text read from them |
| App activity → App interactions | Yes | Required | Analytics | Metadata-only product events (paywall views, purchase outcomes, notification permission, how a turn ended); 90 days, then unlinked daily totals |
| App activity → Other user-generated content | Yes | Optional | App functionality, Personalization | Memory facts, to-dos and reminders, thumbs-up/down feedback |
| App info and performance → Crash logs | Yes | Required when the build has a Sentry DSN | App functionality | Phone crash reports (no user id, no message text) |
| App info and performance → Diagnostics | Yes | Required when Sentry is configured | App functionality | Phone and server error reports; the server's carry the account id; no bodies, queries or message text |
| App info and performance → Other app performance data | Yes | Required | Analytics, App functionality | How quickly replies start (bucketed events); Sentry traces of 10% of requests, scrubbed like errors |
| Device or other IDs | Yes | Optional (notifications) | App functionality, Analytics | This install's id and the push token |

Not collected: phone number, address, race or ethnicity, political or religious beliefs,
sexual orientation, other personal characteristics as their own field (memory may hold
what the user writes about themselves: Other user-generated content), credit or payment
info, health and fitness, emails or SMS, calendar, contacts, music, other audio, video,
installed apps, web browsing, in-app search history (the app has no search of saved chats).

### Over-the-air updates (EAS Update)

JavaScript and asset changes reach installed apps without a store release.
Builds made with the `production` profile listen on the `production` channel
(`preview` builds on `preview`). The app checks on launch, downloads in the
background, and runs the new code from the next launch.

- [ ] In EAS environment variables, keep every `EXPO_PUBLIC_*` value as
      **Plain text** or **Sensitive** (not **Secret**) in the `production` and
      `preview` environments, so `eas update` can bundle them
- [ ] Publish: GitHub **Actions → Publish app update** (channel + message), or
  ```bash
  cd apps/mobile
  RECALL_UPDATE_PROFILE=production eas update --channel production \
    --environment production --message "what changed"
  ```
- [ ] **How an update is gated.** A build takes only updates for its own runtime
      version, and the runtime version is the project's native fingerprint
      (`apps/mobile/app.json`, `runtimeVersion.policy: "fingerprint"`): a hash
      of every package with native code and its version, the config plugins and
      their files, the resolved app config, `patches/` and `package.json`'s
      scripts. Any native change (a new native module or a native package's
      version, an Expo SDK upgrade, a config plugin, permission or app config
      change) gives a new fingerprint, so no installed build can take an update
      that needs native code it lacks. JavaScript, assets and copy keep it.
  - Every package with native code is pinned to one exact version in
    `apps/mobile/package.json`, so a lockfile refresh cannot move native code
    quietly (`lib/__tests__/nativeVersionsPinned.test.ts` fails on a range).
  - **Publish app update** checks, before it publishes, that the update's
    fingerprint is the one the channel's newest finished build has, on each
    platform the channel has a build for
    (`apps/mobile/scripts/check-update-runtime.cjs`, under the channel's EAS
    environment, so the config resolves as on the build worker). A platform
    with no build on the channel is skipped, with a note in the log (a preview
    channel may have an iPhone build only); a channel with no build at all
    fails. When a platform's fingerprint differs, the run fails and says so:
    ship a store build first (`deploy.yml`), then the update.
    `eas fingerprint:compare --build-id <id>` shows what changed.
  - The fingerprint comes from the config `app.config.ts` resolves, so the
    values it reads must be the same for the build and the update: keep
    `SENTRY_ORG`, `SENTRY_PROJECT` and every `EXPO_PUBLIC_*` value **Plain
    text** or **Sensitive** in EAS. Files the config names are committed for the same
    reason (`google-services.json`: the fingerprint hashes its contents). A **Secret** one is missing when the
    update resolves the config, the fingerprints differ and the gate fails.
  - No `version` bump is needed for updates. Bump `version` for a store
    release as usual; it does not decide which builds take an update.
- [ ] Builds made before `expo-updates` was added cannot receive updates; install
      a new build once
- [ ] **Deploy the API before the app** (store build or update) whenever the app
      starts sending something new. An older API refuses fields it does not know:
      the chat analytics fields `paint_bucket` (on `chat_ttft`) and
      `send_ready_bucket` (on `chat_turn_outcome`), and the newer `error_code` values
      on `chat_turn_outcome` (`failed`, `not_found`, `consent_required`, …), get a 422
      there. The API refuses the whole batch for one unknown value, and the app drops
      a refused post without retrying and stops that flush, so every event queued
      with it (other chat timings, a paywall or purchase event) is lost too, until the
      API is out. An older API also sends a picture turn's spend-cap frame without
      `feature`, so a new app words it as the chat-wide cap line, and a picture turn's
      `failed` frame without `feature: "image_generation"`, so a failed picture in a
      chat turn reads "Couldn't get a reply. Try again." And an older API
      has no `GET /attachments/status` (it answers 405): a new app's document lines
      read "Checking file…" on every chat page, and stop asking after about eight minutes
      (never "Couldn't read this file", which only the server's answer shows).
- [ ] Review [`docs/ROLLBACK.md`](ROLLBACK.md) before the first store submission

---

## 6. Google Sign-In

- [ ] OAuth consent screen published (sign-in scopes only: openid, email, profile)
- [ ] Client IDs match the mobile bundle IDs and `GOOGLE_CLIENT_ID`
- [ ] **Android: one Android OAuth client per signing certificate**, all with
      package `com.raylem.app` (the app signs in with the web client ID; these
      clients only vouch for the certificate). Google is the only sign-in on
      Android, so a missing one fails every sign-in with `DEVELOPER_ERROR`:
  - **Play app signing key**: Play Console → Test and release → App integrity
    → App signing → *App signing key certificate* SHA-1. Play re-signs the
    bundle with this key, so every install from Play (production and testing
    tracks) carries it. Registering only the EAS key breaks every Play user.
  - **EAS upload key**: `eas credentials --platform android` → production
    keystore SHA-1 (Play lists it as *Upload key certificate*). Covers preview
    and other builds installed outside Play.
  - **Debug key**: `./scripts/android-debug-sha1.sh`, for local dev builds only.
- [ ] Old deployments: unset `GOOGLE_CLIENT_SECRET` and `OAUTH_TOKEN_ENCRYPTION_KEY`
      (`fly secrets unset ...`); Calendar/Gmail were removed in migration `0106`

---

## 7. Landing & support

- [ ] Landing page live
- [ ] Support URL for store listings
- [ ] `SUPPORT_EMAIL` (Fly secret) set to `support@getraylem.com`, a mailbox you read. The privacy
      policy, terms and account-deletion pages show it as the contact; production boot refuses
      to start while it is empty
- [ ] `EXPO_PUBLIC_SUPPORT_EMAIL` (EAS environment variable) set to `support@getraylem.com` too.
      Settings → Help's Contact support emails it; a build
      without it hides that row and says support is not set up
- [ ] `EXPO_PUBLIC_SHARE_URL` (EAS environment variable) set to the app's get link on our own
      domain (for example `https://getraylem.com/get`), and that path redirecting an iPhone to the
      App Store listing and anything else to Google Play. Every shared chat and PDF ends with
      "Shared from Raylem …" and this link, with `?ref=share` added so installs from shares can
      be counted; a build without it names the app with no link
- [ ] Privacy policy + terms URLs for both stores: `https://<api-host>/legal/privacy` and
      `https://<api-host>/legal/terms`
- [ ] Play Console → App content → Data safety → **Delete account URL**:
      `https://<api-host>/legal/delete-account` (public, no sign-in: deleting in the app,
      asking by email from the account's address, what is deleted and what is kept for how long)
- [ ] Owner review of the legal copy in `apps/api/app/content/` (`privacy_policy.py`,
      `terms.py`, `account_deletion.py`); bump `LEGAL_EFFECTIVE_DATE` in `legal.py` with any
      change. App Store App Privacy and Play Data safety answers must match it, including
      third-party AI (OpenRouter and the model providers, OpenAI for voice, Mathpix, Tavily
      and its public-search backup)
- [ ] Every account agrees once, before anything goes to outside AI services
      (`users.ai_data_consent_at`, migration `0112`). On the phone it is recorded with
      the sign-in: the sign-in page's line under its buttons (`login.agree_line`, 
      "By continuing, you agree that AI services like OpenAI and Anthropic answer your chats, and to the Terms and Privacy Policy.", the owner's short line of 2026-12-07; the Privacy Policy
      names every service, OpenRouter included) with the Terms and Privacy links, and every sign-in sends `ai_data_consent: true`. An account
      without it (from before, or a client that sends no flag:
      an older phone, web slice 1) is asked on the consent screen (phone `/consent`, the web's own) and agrees
      with `PATCH /auth/me`. Change that line, the consent screen and the policy together.
      The server refuses chat (a scanned photo is a chat turn), speech, pictures and memory edits until then (`consent_required`)

### Shared links (`modules/sharing/`)

Share in a chat's menu makes `https://<share host>/s/<id>`: a web page anyone holding it can
read, which opens in Raylem instead when the app is installed. The API serves everything the
host needs (`/s/*`, `/s/assets/*`, `/.well-known/apple-app-site-association`,
`/.well-known/assetlinks.json`); the host only has to reach it.

- [ ] Pick the share host. The API's own host works (`https://<api-host>`); a short domain of
      our own (for example `https://getraylem.com`) needs its `/s/*` and `/.well-known/*` paths
      proxied to the API, without redirects (Apple fetches the association file directly).
- [ ] `PUBLIC_SHARE_BASE_URL` (Fly secret) set to that host's origin (`https://getraylem.com`, no
      trailing slash). Empty, a link names the API as the request reached it: fine locally,
      wrong behind a proxy.
- [ ] `SHARE_APP_STORE_URL` and `SHARE_PLAY_STORE_URL` (Fly secrets) set to the store listings:
      the page's **Get Raylem** goes to the App Store on an iPhone or iPad, Google Play
      elsewhere, with `?ref=share_page` added. Neither set: the page has no button.
      A forced update (`MIN_APP_VERSION`, [ROLLBACK.md](./ROLLBACK.md#mobile-release-recovery))
      sends old builds to the same two listings.
- [ ] `APPLE_TEAM_ID` (Fly secret, Apple Developer → Membership; the same one Sign in with Apple's
      revoke uses, §4) and, if the bundle id is not
      `com.raylem.app`, `IOS_BUNDLE_ID`: the association file is served only with a team id.
      Check `https://<share host>/.well-known/apple-app-site-association` answers JSON with
      `<TEAM>.com.raylem.app` and `/s/*`.
- [ ] `ANDROID_CERT_SHA256` (Fly secret): the SHA-256 fingerprint of the **app signing key**
      from Play Console → Setup → App signing (and the upload key's, comma-separated, to test
      a sideloaded build), and `ANDROID_PACKAGE` if not `com.raylem.app`. Check
      `https://<share host>/.well-known/assetlinks.json`, then Play Console → Deep links
      shows the host verified.
- [ ] `EXPO_PUBLIC_SHARE_HOST` (EAS environment variable) set to the bare host (`getraylem.com`):
      the build adds `applinks:getraylem.com` (iOS Associated Domains) and a verified Android
      app link for `https://getraylem.com/s/*`. Native: a new store build, not an OTA update.
      Apple: the App ID needs the Associated Domains capability (EAS turns it on when it
      syncs capabilities).
- [ ] Open a link on a phone with the app (opens the read-only chat) and without it (the
      page, with Get Raylem), and paste one in Messages and WhatsApp (the preview card).
- [ ] `SHARE_LINKS_ENABLED=false` is the kill switch: every sharing route answers 404 and
      existing links show the "not available" page.
- A reported link (it comes through Help, the support email): open it in the
  [local admin](#local-admin) by its URL and delete it there.

---

## 8. Observability and email

- [ ] `SENTRY_DSN` on the API (required: production boot refuses to start
      without it); mobile: `EXPO_PUBLIC_SENTRY_DSN` plus the upload variables in
      [§5](#5-mobile-eas). In Sentry, add an alert rule on the API project: "a
      new issue is created" and "an issue is seen more than 50 times in 1 hour",
      sent to the owner's email and phone (Sentry's mobile app), so a server error
      reaches a person and not only the dashboard. The API traces 10% of requests
      (`SENTRY_TRACES_SAMPLE_RATE`, default `0.1`; the phone also 10%). A trace is
      scrubbed like an error: no request body is read (`max_request_body_size="never"`),
      no query string, cookie or auth header is kept, and an outgoing call names only its
      host (`core/sentry.py`, `tests/core/test_sentry_traces.py`). Set the rate to `0`
      to send no traces at all.
- [ ] From a production machine, check the web-search fallback finds something:
      `fly ssh console -C "python -c \"from app.gateways.web_search_gateway import _search_duckduckgo_sync as s; print(len(s('python release', 3)))\""`.
      It asks DuckDuckGo only (the privacy policy names no other engine); on 2026-11-30
      DuckDuckGo answered a development machine with its bot check, so a failed Tavily
      search found nothing there. If production gets the same, the fallback is no help:
      say so to the owner rather than widening the engines.
- [ ] **Outside uptime monitor** on `https://<app>.fly.dev/health/dependencies`.
      Fly's own checks run inside Fly and alert nobody; this one runs outside and
      pages. The endpoint answers `200 {"status":"ok"}` only when Postgres and
      Redis both answer (sign-in, chat and quota need both), 503 with
      `Retry-After` otherwise. It needs no token, is not rate-limited, and each
      Machine probes its dependencies at most once per 5 s however often it is
      asked. (`/health/ready`, Fly's routing check, answers 200 with
      `"redis": "degraded"` on purpose so a Redis blip does not drain the fleet,
      so it is the wrong URL to watch.) `scripts/qa-smoke.sh --live` checks both.
      Set it up with one of:
  - **Better Stack (Uptime)**: Monitors → Create monitor → "Alert us when the
    URL becomes unavailable" → URL `https://<app>.fly.dev/health/dependencies`;
    check frequency 1 minute (3 minutes on the free plan); Advanced settings →
    request timeout 15 s, "Expected status codes" 200, recovery period 3
    minutes, confirmation period 1 minute (one failed check alone does not
    page); regions: at least two in North America plus one more. On-call: the
    owner by email, push (Better Stack's app) and SMS or call.
  - **UptimeRobot**: Add New Monitor → type **HTTP(s)** (or **Keyword**, keyword
    `"status":"ok"`, alert when it does not exist) → URL as above; monitoring
    interval 1 minute (5 minutes on the free plan); request timeout 15 s; alert
    contacts: the owner's email and the UptimeRobot app's push; "notify after 2
    failures" if the plan offers it.
  - Then test it once: point a second, temporary monitor at
    `https://<app>.fly.dev/health/does-not-exist` (404), confirm the page reaches
    the phone, and delete that monitor. Add `/health` too only if you want to
    tell "machines down" from "Postgres or Redis down" in the alert.
- [ ] **Second monitor, for the worker**, on `https://<app>.fly.dev/health/worker`,
      set up as the first (same frequency, timeout, confirmation and on-call). The
      worker has no public URL, so every jobs loop writes the time to Redis every 30 s
      (`core/jobs/beacon.py`) and this API route reads it: `200 {"status":"ok"}` while
      one wrote within 3 minutes, else 503 with `"problem"`: `worker_silent` (no jobs
      loop ran: crashed, hung, or scaled to zero), `schedulers_stale` (the jobs loop runs
      but a scheduler, such as reminder pushes, engagement or billing reconcile, stopped
      checking in for 2 minutes without ending: the worker's watchdog notes it in Redis
      every 10 s, the same staleness its own `worker-health` check fails on),
      `jobs_waiting` (the oldest job no worker took has waited 10 minutes, the age the
      worker's own Sentry report warns at), or `redis_unreachable`. It reads Redis, never the worker, so a
      dead worker still pages; each Machine reads it at most once per 15 s. No Fly
      check reads it: a stopped worker pages, it never takes the API out of routing.
      `scripts/qa-smoke.sh --live` checks it too.
      (Dead letters are still reported by the worker alone, to Sentry: only a running
      worker makes them.)
- [ ] The worker's own `worker-health` check (port 8001) gates its deploys and shows in
      `fly checks list`; the monitor above is what pages, a quiet scheduler included, so
      no separate alert on `worker-health` is needed. A failing check never
      restarts a Machine; the worker exits by itself (and `[[restart]]` brings it back)
      only when its jobs loop or a scheduler dies.
- [ ] Email (Resend). `EMAIL_ENABLED` defaults to on. Set `RESEND_API_KEY` and
      `EMAIL_FROM` (an address on a domain verified in Resend) for the welcome and
      receipt emails and the forgotten-password codes (reminders are push only). A code
      (`modules/account/email_code.py`) is the only way back in for a forgotten
      password, so launch with email on. Without a key outside development
      and test nothing is sent: each send reports "not sent" and both processes log
      `EMAIL_ENABLED=true but RESEND_API_KEY is not set` at boot. `EMAIL_ENABLED=false`
      turns every email off: "Forgot password?" then answers 503 `email_code_unsent`.
- [ ] Apple's Private Email Relay: in Apple Developer → Certificates, Identifiers &
      Profiles → Services → Sign in with Apple for Email Communication, register the
      sending domain (and `EMAIL_FROM`) and pass its SPF check. Without it Apple drops
      every email to a Hide My Email address: those accounts get no welcome and no
      sign-in code.
- [ ] Engagement pushes. `ENGAGEMENT_PUSH_ENABLED` defaults to on (it needs
      `PUSH_ENABLED`): the worker sends answer-ready pushes every minute and nudges
      every half hour. Set it to `false` to stop both at once.

---

## Verification commands

```bash
# Static checks (migration file, env template)
./scripts/qa-smoke.sh

# Against running local or deployed API
API_URL=https://your-api.fly.dev ./scripts/qa-smoke.sh --live

# Full provisioning report
./scripts/verify-production.sh
API_URL=https://your-api.fly.dev ./scripts/verify-production.sh --live
```

---

## Load and abuse limits

Defaults are sized per shared-CPU `app` machine (two run). Override with Fly secrets
or `[env]` only when you have a measured reason.

**Memory:** the API warms `SYMPY_MAX_WORKERS` (3) SymPy workers at boot, each
its own process. Measured PSS: the API about 270 MB at boot and 400 MB under
load; each worker 90–150 MB (150 once a chemistry fence loads RDKit). That is
550–850 MB, more than a 512 MB machine without swap. With both document
workers running the peak was about 990 MB on Python 3.12, and Python 3.14 takes
11–14% more (importing the API: 355 MB RSS against 312 MB; the three warmed
SymPy workers: 527 MB against 473 MB), about 1.1 GB, past a 1 GB machine. So
`fly.toml` gives the `app` machine 2 GB. On 512 MB, run `SYMPY_MAX_WORKERS=1` and accept that a
second maths turn inside the 2 s slot wait gets an unverified answer.
Documents parse and PDF pages render in their own processes
(`DOCUMENT_POOL_WORKERS`, 2), each about 70 MB, started on a machine's first
document and killed at the parse timeout; the `worker` machine runs no more
index jobs at once than it has of them. The `worker` machine imports the whole API
too (355 MB on Python 3.14) and indexes documents in those two processes: about
500 MB at peak, all of the 512 MB it had, so `fly.toml` gives it 1 GB.

| Setting | Default | What it protects |
|---------|---------|------------------|
| `MAX_REQUEST_BODY_BYTES` | `1048576` (1 MiB) | Every HTTP body. A declared `Content-Length` over the cap gets 413 before a byte is read; a chunked body is cut off one chunk past it. `0` disables. |
| `MAX_UPLOAD_REQUEST_BODY_BYTES` | `12582912` (12 MiB) | Photo/audio routes only: `/speech/transcribe`, `/attachments/{id}/upload`. Each route still checks its exact limit. |
| `ATTACHMENT_OCR_MAX_PAGE_PIXELS` | `4000000` | Pixel budget per rendered PDF page (scanned-PDF OCR, chat path and index job). The page size comes from the file: a 435-byte PDF with one 14400x14400 pt page peaked at 5.1 GB RSS before; now 259 MB. A letter page at the default 1.5x scale (~1.1 MP) is unaffected. |
| `ATTACHMENT_IMAGE_MAX_DECODE_PIXELS` | `16000000` | Largest decode for a gallery thumbnail (`GET /attachments/{id}/file?w=`), which now runs off the event loop. JPEG decodes at a reduced scale first, so phone photos work; a lossless image past the budget gets 422. A 505 KiB 13000x13000 PNG used to add ~650 MB RSS and block the loop 1.4s. `0` disables. |
| `JOBS_STREAM_MAX_LEN` | `50000` | Hard ceiling on the `recall:jobs` Redis Stream, applied on every `XADD`. The worker trims only entries that were delivered and acked, so the ceiling bites only when no worker has read for a long time; past it the oldest jobs are dropped, and the queue metrics warn at 90%. `0` disables. |
| uvicorn `--ws-max-size` (in `fly.toml` and `apps/api/Dockerfile`) | `2097152` (2 MiB) | Largest WebSocket frame (uvicorn default 16 MiB). A chat frame is at most ~130 KB; a live talk clip, one frame of base64, up to ~1.9 MB (a noisy room's 40 s before the speech and 45 s of it, held under the cap by `liveVad.test.ts`). Change both files together. |
| WebSocket frame budget (`modules/chat/transport/ws_limits.py`) | 120 frames/min per socket | Every frame after auth counts, including pings, cancels and invalid JSON (only message/regenerate were limited). A ping is answered with a pong; the phone pings once per socket and when a send goes unanswered. Over budget the server sends `{"code": "rate_limited"}` and closes with 1008; a reply in progress is still saved. |
| `WS_MAX_SOCKETS_PER_USER` | `5` | Open chat WebSockets per user across every `app` machine (the phone holds one per open chat screen, and closes it in the background). Past it a new socket is closed with code 4429 and the phone sends over SSE instead. Counted in Redis (`wssock:{user}`, one 90 s lease per socket, renewed every 30 s), so a machine that dies frees its sockets within 90 s; with Redis unreachable a new socket is refused (the phone uses SSE). `0` disables. |
| `WS_IDLE_TIMEOUT_SECONDS` | `300` | A chat socket that sends no frame between turns for this long is closed with code 4408 (never during a turn). The phone opens a new socket when the user starts to write (keyboard up, first character) or on its next send, with no error shown; it never pings to keep an idle socket open. Sockets used to stay open indefinitely, so idle authenticated sockets could fill Fly's `hard_limit` of 200 per machine. `0` disables. |
| `WS_AUTH_TIMEOUT_SECONDS` | `10` | A new chat socket that has not sent its auth frame by then gets an `Auth timeout` error and is closed, so a connect that never authenticates cannot hold a socket open. |
| `R2_CONNECT_TIMEOUT_SECONDS` / `R2_READ_TIMEOUT_SECONDS` / `R2_MAX_ATTEMPTS` | `5` / `20` / `3` | boto3 calls to R2 (attachment reads on the chat path, deletes, sweeps). botocore's defaults were 60s + 60s with 5 attempts, each holding a default-executor thread (5 on one CPU). Retries use botocore's `standard` mode (jittered backoff). |
| `GOOGLE_AUTH_TIMEOUT_SECONDS` | `10` | Google cert fetch during sign-in (google-auth defaulted to 120s). A failed or slow fetch answers 503 + `Retry-After`, not 500 or 401. |
| Link preview (`modules/link_preview/service.py`) | 8s per fetch, 3 open per user, 20/min | `fetch_safely` takes an overall deadline (DNS, every redirect hop, the body): a server dripping one byte per read used to hold a request open for minutes. A fourth uncached preview while three are open answers 429 + `Retry-After` (Redis sorted set; a crashed fetch ages out after 30s). |
| `DB_CONNECT_TIMEOUT_SECONDS` / `DB_COMMAND_TIMEOUT_SECONDS` | `10` / `120` | asyncpg connect (default was 60s) and every statement (default was unbounded), the idle ping included (`DB_IDLE_PING_SECONDS` below), so a half-open pooled connection can no longer hang a request. Client-side, so it works through Neon's pooler. Generous because account delete is one cascading `DELETE`. Migrations are not affected. A pool, connect or statement timeout, or a dropped connection, now answers `503` + `Retry-After: 5` instead of a bare 500. |
| `DB_IDLE_PING_SECONDS` | `10` | A pooled Postgres connection idle this long is pinged on checkout: one simple `SELECT 1`, outside any transaction, so PgBouncer's transaction mode is fine with it. One used more recently is trusted, and one the server already closed (Neon suspend, a restart) is replaced without a round trip (`core/pool_liveness.py`). This replaced `pool_pre_ping`, which pinged on every checkout with three round trips (BEGIN, `;`, ROLLBACK: about 36 ms to Neon) before each session's first query. A connection that died within the window and that asyncpg has not yet seen close fails its first statement, and the pool recycles every older connection. A chat turn's reads, the save of its message and the save of its reply then run once more on a new connection (`pool_liveness.run_unit`, only when none of their statements had succeeded, so nothing is written twice). Any other request answers `503` + `Retry-After`, which the phone does not retry by itself: the user sees the error and tries again. `0` pings every checkout again. |
| `LIBRARY_STORAGE_BYTES` / `_PRO` | 400 MiB / 4 GiB | Bytes one account keeps: its attachment rows (uploads, generated pictures, a resend's copies, which go with their chat) plus uploads still pending, checked at presign and shown in Settings → Storage. A web lookup's reference photos are part of their message and not counted. Over it: 409 `storage_full`; the user deletes files to make room. Generated pictures count toward it but are not refused by it. |
| `DAILY_DOCUMENT_LIMIT` / `_PRO` | `10` / `100` | Document (PDF, Word, text) uploads per user per UTC day, reserved at presign, on a plan that does not list `daily_document_uploads` in `FOLLOW_MESSAGES*` (Free does: its count is unused). Each is read and parsed on the API machine; a turn reads its files two at a time and drops a document's bytes once its excerpt is taken. |
| `CHAT_HISTORY_RAG_SEARCH_WINDOW` / `ATTACHMENT_RAG_SEARCH_WINDOW` | `2000` / `2000` | Chunks one recall search ranks: the user's (or the chat's) newest. Exact distances over a bounded set; older chunks stay with their chat. |
| `ANALYTICS_EVENT_RETENTION_DAYS` | `90` | Product events older than this are counted into `product_event_daily` and deleted by an hourly worker cycle (`ANALYTICS_RETENTION_DELETE_BATCH` 5,000 rows a statement, `ANALYTICS_RETENTION_MAX_DELETES_PER_CYCLE` 200,000 a run). `0` keeps them. |
| `JOB_TIMEOUT_SECONDS` | `900` | Deadline for one attempt of one background job. An attempt that runs out goes to the DLQ without retry. Any other failure retries later (15 s, 1 min, 4 min, 16 min, 30 min, ±20%) and goes to the DLQ after the sixth attempt. An entry delivered more than 5 times without an ack (it keeps killing the worker) also goes to the DLQ on reclaim. |

**Deploys and in-flight replies.** On SIGINT/SIGTERM the API drains its chat
turns before uvicorn's graceful wait ends (`core/shutdown.py` chains uvicorn's
signal handlers and starts `modules/chat/shutdown_drain.py`; uvicorn itself runs
the app's shutdown only after that wait). Each turn still running gets 20 s to
finish on its own and save in full. uvicorn closes chat WebSockets with 1012 at
the signal, which is no Stop: the turn goes on and saves, and the phone
reconnects to the new machine and reloads the chat until the reply lands (it
polls for about 40 s, longer while the server answers 503); an SSE stream stays open and finishes on screen. A turn
still running after 20 s is stopped the way the user's Stop does: its partial
reply is saved (`completion: "interrupted"`) and its chat's prepare lock and
finalize marker are released within the 8 s left before
`--timeout-graceful-shutdown` (30s); Fly's `kill_timeout` (45s) leaves room for
the lifespan shutdown after it. A turn sent during the stop is refused with
"The server is restarting" (`user_message_saved: false`, so the phone offers
Retry). Before, every turn was stopped at the signal, so every deploy cut every
reply in progress. If a machine dies without the signal (OOM, host
failure), the prepare lock (`chatprep:{chat}`, TTL 30s, refreshed every 10s)
and the finalize marker (`chatfinal:{chat}`, TTL 30s) expire on their own: the
chat answers `busy` for at most 30 seconds.

Readiness answers inside Fly's 5s check timeout: `/health/ready` gives Postgres 3s
(then 503) and Redis 1s (then `"redis": "degraded"`, still 200); the worker's
probe gives Redis 3s. A stalled Redis used to time out readiness on every
machine at once. `/health/dependencies`, the phone's connection check, asks
both at once under the same limits and answers 503 when either fails. Each
process keeps that answer 5s and runs one probe at a time, so however many
phones ask, a machine probes Postgres and Redis at most once per 5s.

### Spend and daily tokens

**`DAILY_GLOBAL_SPEND_USD`** is a kill-switch on estimated provider dollars per
UTC day (Redis `spend_musd:<date>`, `core/spend_counter.py`), the guard against a runaway
bill. It stops **Free**; Pro keeps working until everyone's spend reaches Pro's own hard cap,
`DAILY_GLOBAL_SPEND_USD_PRO` (unset: three times the global cap,
`entitlements.PRO_SPEND_CAP_TIMES_FREE`). Beside it each user has a **daily ceiling**
across every feature, `DAILY_USER_SPEND_USD` (Free $0.50) / `_PRO` ($5), on their own
counter (`spendu:<user>:<date>`): every cost below is added to the global counter and to
the counter of the user it was spent for (the signed-in user of the request or turn, or
the user a background job was queued for; `core/spend_counter.bind_spender`, carried on
job entries). A user at their ceiling gets `user_spend_cap` on every paid action (the
phone words it: "You've hit today's limit. It resets at …"); nobody else is
touched. What adds to them:

- every model call, at what OpenRouter reports it charged (`usage.cost`, the serving
  endpoint's price with its cache reads and writes), else its own tokens at its own model's
  catalog price, by the gateway that makes it, whether or not a reply saves (`gateways/llm_spend.py`): a chat turn's
  reply stream (every attempt, and a stopped one from the text it sent) and its tool
  selection rounds, memory extraction and consolidation, titles,
  compression, follow-up questions, attachment OCR, embeddings,
  the reference resolver, maths extraction;
- a fixed price per call for images, photo lookup, scan reads and voice input
  (`services/quota/spend.py`);
- every web search that reached Tavily, $0.008 (`TAVILY_SEARCH_SPEND_USD`, one basic
  credit; `web_search.search_cache`); DuckDuckGo costs nothing;
- Listen (read aloud) per clip by its characters, at its model's catalog price
  (`ChatModel.usd_per_m_chars`: Kokoro $4 per 1M, Gemini Flash-Lite TTS $11 per 1M, Gemini Flash TTS $16.5 per 1M;
  `modules/speech/service.synthesize_speech`);

Live talk adds what its calls cost, as any other turn does (2026-12-15: it is the chat's own
turn spoken, so the owner's live-talk exemption of 2026-12-01 went with the realtime model):
the transcription, the chat turn and each spoken clip. A call that reaches a spend limit ends
at its next turn, with the limit's code.

**Alerts.** When everyone's spend reaches 50, 80 and 100 % of Free's cap and of Pro's
hard cap, the API logs a warning and sends a Sentry event ("Spend alert: free cap at
80%"), each level once a UTC day across all machines (a `SET NX` per level and day;
`services/quota/spend_alerts.py`); a user reaching their own ceiling raises one event a
day ("a user reached their daily ceiling", the user id only in the log line). Route
these Sentry events to the owner's phone (an alert rule on the message prefix
`Spend alert:`).

Once the day's total reaches a plan's cap, until 00:00 UTC, for that plan's users:

- a new chat message or regenerate is refused before any model call. Both
  transports send `{"type": "error", "code": "spend_cap", "message": "Raylem is at
  capacity for today, so new messages are paused. Try again after midnight
  UTC."}`. It has no `quota_exceeded` code, so the phone shows that text and
  not its upgrade prompt (the user's own allowance is not used up);
- image generation, photo lookup, voice, live talk and scan reads answer 429
  "… temporarily unavailable";
- background model jobs, the tool loop and follow-up questions are skipped.

A Redis error counts as over the cap (fail closed). A turn's checks made together
(its admission and the reads it starts beside the reply) share one read for a second
(`TURN_SPEND_SHARED_SECONDS`); its tool loop, follow-ups and jobs read again. Known gap: the tool rounds
of a turn that ends in a generated image are not charged (the image is).

**Daily tokens.** A turn reserves its estimate (the message plus
`MAX_OUTPUT_TOKENS`, x the model's quota multiplier) before it runs, or
whatever is left of the day when less is, and finalize settles to the actual
usage; a failed or cancelled turn gives the reservation back. Turns in
different chats share that one remaining budget, so opening many chats at once
cannot multiply the day's allowance. A turn that starts is not cut short to
fit: past the limit its extra tokens are forfeit (the counter is clipped), so
one turn is the most a user can go over. While a turn runs, the usage shown in
Settings includes its reservation.

**Scanned PDFs.** A PDF's pages with no usable text layer (a scan, or a short
caption over a page-sized image) are read with up to
`ATTACHMENT_OCR_INDEX_MAX_PAGES` vision calls by the index job, which first
takes one of the owner's daily scanned-document slots
(`DAILY_SCANNED_DOCUMENT_LIMIT*`, Pro 100). Every file the job reads counts, a
Library resend's copy included (the copy is read again and never passes the
presign's document count). Free's follow its messages: the PDF's own message
covers it, so a turn that sends a PDF keeps its message even when stopped before the
reply. At the cap those pages stay unread: a file with text elsewhere is
searchable in part (`partial`), a scan alone reads "Couldn't read this file",
and no later day's allowance reads it again (sending it in a chat again does).
The slot goes back when no vision call ran: every page read from its text
layer, or the render failed before OCR.

---

## Cost telemetry dashboard queries

Each finalized chat turn logs `turn_cost … cost_usd=… catalog_cost_usd=… turn_cost_usd=…`.
`cost_usd` is the reply's own calls (the stream attempt it kept, the tool-selection rounds in
`chat/tool_loop/rounds.py`, a lesson's calls in `chat/lesson/lesson_calls.py`, the claim check
in `chat/claim_check.py`): what OpenRouter reported
charging for each (`usage.cost`, the serving endpoint's own price with its cache reads and
writes), or catalog prices × **raw** input/output tokens (not quota-weighted) for a call that
reported none (`cost_estimated_calls` counts them). `catalog_cost_usd` is the catalog's price
for those same calls, each at its own model's rate (`stream_usage.CATALOG`).
`cached_input_tokens` and `cache_write_tokens` are the reply's own prompt cache, under the
reply's model; the side calls' cache tokens (a tool selection on another model, a lesson
card) are `side_cache_tokens`, and their input `side_input_tokens` (of `input_tokens`, which
the token quota counts whole), so `context_cache_eval logs` reads the reply's cache share
against the reply's own input; each such call logs a `call_cache model=…` line under its own
model.
`turn_cost_usd` is what the turn spent before its reply saved: every model call it made
(the reply's, the turn's read `chat/decision/decider_read.py`, the side readers: formal,
figure, chart and money; a scan's Mathpix OCR, metered as a reported cost) and the other
paid calls it waited for (a web search, a photo lookup:
`core/spend_counter.record_global_spend`), in whichever task resumed its stream
(`core/turn_spend.spending`: a Stop on live talk resumes it in the socket's task). None of
the side readers' tokens count on the user's quota. On the Redis spend counter only, never
in a turn's cost, whatever the timing: the calls a turn does not wait for, started with
`core/turn_spend.outside_turn` (its follow-up questions `chat/related/related_prompts.py`,
an answer photo `images/answer_photo.py`, a picture beside the reply
`images/reply_picture.py`, the memory cache warm `memory/retrieval.py`, and the query embed
memory, past-chat and document search share, `gateways/embedding_gateway.get_or_embed_query`,
which outlives its callers' waits), all voice (`services/quota/spend.record_voice_spend`: live talk's
clips are spoken while and after its reply saves), and background jobs (memory, titles,
summaries). A reader still running when the turn settles (one the reply stopped waiting for)
is on the Redis counter only too. `usage_daily.est_cost_usd` accumulates `turn_cost_usd`.

`reply_cost_usd`, `reply_catalog_cost_usd` and `reply_estimated_calls` are the reply's own
calls alone, the side calls' share (`stream_usage.SIDE_COST`) taken out: one model's.
`context_cache_eval logs` prints the ratio of `reply_cost_usd` to `reply_catalog_cost_usd`
per model on turns whose reply read nothing from the cache and wrote nothing to it and whose
reply's every call reported its cost, so a catalog price that drifted shows, never blended with a
side call's model (a line from before these fields gives no ratio). It also reads the `call_cache` line each structured
side call logs (`charge_response`: structured and tool-selection calls, lesson cards among them; its
input and what it read from or wrote to the cache) into a second table, each model's own
cache hit rate. The Decider read and the vision, text and embedding calls log none, so that
table leaves them out. Apply migration
`0061_usage_daily_est_cost_usd` before relying on the column.

**`usage_daily.est_cost_usd` changes meaning on the day #3146 deploys.** Before it, a day's
row held its chat replies at the catalog's price; from it, the whole turn (the read and side
readers, searches and OCR beside the reply) at what the providers reported charging. The
local admin's daily "Chat cost" column (`queries.SPEND_BY_DAY`), and every spend it shows,
steps up on that date: compare days on one side of it only.

The queries themselves (spend for one user this month, the top spenders over a span of
days, daily platform spend, and the admin's other counts) live in one place,
`apps/api/app/modules/admin_console/queries.py`, and the [local admin](#local-admin) runs them.

Note: `input_tokens` / `output_tokens` on `usage_daily` are **quota-weighted**;
`est_cost_usd` is independent of the quota multiplier. Compare log lines
(`turn_cost`) to catalog prices when validating the 3.5× R1 weight.

---

## Local admin

A read-only dashboard on the owner's Mac (`apps/api/app/modules/admin_console/`), never in the
app and never hosted: the last 14 days' sign-ups, active users, messages sent and chat cost,
the top 10 spenders today and over the 14 days, Pro accounts and trials as the database holds
them, failed background jobs, and an account by email or id (plan, created, last message,
today's messages and cost, this month's cost, its shared links). It shows no message text: of
what users wrote, only a shared link's title.

```bash
ADMIN_DATABASE_URL='postgresql://raylem_admin_read:<password>@<host>/<database>?sslmode=require' \
  ./scripts/dev.sh admin          # http://127.0.0.1:8077
```

It listens on `127.0.0.1` only and refuses any other `--host`; it answers only a browser that
calls it `127.0.0.1` or `localhost`, and reads every page in a read-only transaction, whatever
the URL's role could do. The variables come from the environment, not `.env`: each run names its
database. The development database works too:
`ADMIN_DATABASE_URL="$(grep ^DATABASE_URL= apps/api/.env | cut -d= -f2-)" ./scripts/dev.sh admin`.

- `ADMIN_REDIS_URL` (optional): the jobs Redis (`REDIS_URL`), which the admin only reads
  (`XREVRANGE` of the dead letters). Failed jobs show as their type, time and exception, never
  their payload, which holds chat text. Replay them with
  `scripts/replay_dlq.py`.
- `ADMIN_WRITE_DATABASE_URL` (optional): turns on the one write, deleting a shared link
  someone reported. Without it the link page shows no Delete. The delete is sharing's own
  (`sharing.service.delete_share`): the link's page and copy go, as when its sharer deletes it.
  Set it only for the run that deletes.

**The roles (owner, once, on the production branch).** In the Neon SQL Editor, as the
database's owner role (the one `DATABASE_URL` names), with `<database>` the name at the end of
`DATABASE_URL`. Neon refuses a weak password: use a long random one (`openssl rand -hex 24`: hex, so the URL needs no escaping).
Each role reads only the columns the admin uses (`queries.py`, `links.py`, and the account
page's shared links through sharing's own `repository.list_for_user`, which
`test_grants.py` holds to the grant below); of `messages`, the author, role and time, never
the text.

```sql
-- Reading: ADMIN_DATABASE_URL
CREATE ROLE raylem_admin_read WITH LOGIN PASSWORD '<password>';
ALTER ROLE raylem_admin_read SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE <database> TO raylem_admin_read;
GRANT USAGE ON SCHEMA public TO raylem_admin_read;
GRANT SELECT (id, email, plan, plan_trial, plan_period_started_at, created_at)
  ON users TO raylem_admin_read;
GRANT SELECT (user_id, role, created_at) ON messages TO raylem_admin_read;
GRANT SELECT (user_id, date, input_tokens, output_tokens, est_cost_usd)
  ON usage_daily TO raylem_admin_read;
GRANT SELECT (id, user_id, chat_id, title, created_at) ON chat_shares TO raylem_admin_read;

-- Deleting a reported link: ADMIN_WRITE_DATABASE_URL
CREATE ROLE raylem_admin_links WITH LOGIN PASSWORD '<another password>';
GRANT CONNECT ON DATABASE <database> TO raylem_admin_links;
GRANT USAGE ON SCHEMA public TO raylem_admin_links;
GRANT SELECT (id, email) ON users TO raylem_admin_links;
GRANT SELECT (id, user_id, title, created_at), DELETE ON chat_shares TO raylem_admin_links;
```

The URL is the production branch's connection string with the role and its password in
place of the owner's. A page that fails, with "permission denied for table" in the terminal,
reads a column the grants above do not cover: grant that column, never the whole table. To take
a role's access away: `ALTER ROLE raylem_admin_links NOLOGIN;`.

---

## Launch status (2026-12-06, after the rename to Raylem)

The app is Raylem: bundle id and package `com.raylem.app`, URL scheme `raylem`
(#2893). These names stay as they are: the Expo slug `recall`, the RevenueCat
entitlement `recall_pro`, the Fly app, the database, the Redis keys and the env
var names.

### Done

- [x] **Google Cloud** (project ID `recall-500819`, display name "Raylem"):
  - the iOS OAuth client for `com.raylem.app`, set as
    `EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID` in the local mobile `.env`;
  - the Android OAuth client for the debug keystore;
  - on the consent screen, the app name Raylem and the app icon as its logo;
  - the Play Developer API and Pub/Sub turned on;
  - the service account `revenuecat-play@…` (Pub/Sub Admin, Monitoring Viewer).
- [x] **Google Play:** the app Raylem (`com.raylem.app`) created in the personal
  developer account. The RevenueCat service account is invited with access to
  Raylem only.
- [x] **RevenueCat:**
  - the project is renamed Raylem and has its icon;
  - the Play app `com.raylem.app` is created, and its service-account JSON is uploaded;
  - the entitlement `recall_pro` exists, with `$rc_monthly` and `$rc_annual`;
  - the Test Store keys are in the local `.env`.
- [x] **Apple Developer Program:** enrolled as an Individual, Team ID `F239H5G86A`.
  The App ID `com.raylem.app` is registered with Sign in with Apple, Push
  Notifications, Associated Domains and In-App Purchase.
- [x] **Sentry:** the projects `recall-api` and `recall-mobile` exist; the API DSN
  is staged as a Fly secret (§8).
- [x] **Fly** app `recall-learn-api` is created and its secrets are staged.
  Neon, Upstash and R2 are checked against production (§1–§4).

### Left (in order)

1. **Apple, owner:**
   - accept the App Store Connect Terms of Service;
   - sign the Paid Apps agreement, with bank and tax details;
   - ~~create the Sign in with Apple key (.p8) and set `APPLE_TEAM_ID`,
     `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY` and `APPLE_CLIENT_ID=com.raylem.app` on Fly~~
     (done: all four are staged on Fly);
   - create the In-App Purchase key (.p8) and upload it in RevenueCat, which
     saves the App Store app there.
2. **Apple, after the terms:**
   - the App Store Connect app record;
   - the subscription group, monthly and yearly, each with a 3-day free trial (§4b).
3. **RevenueCat:** confirm the Play credentials turned valid (it can take up to 36 hours).
   Then attach the store products to `recall_pro` and the offering, and put the
   real `appl_`/`goog_` SDK keys in the EAS environment.
4. **Google Play:**
   - upload the first AAB (step 7's Android production build comes first); then create the
     subscription with monthly and yearly base plans and a 3-day trial;
   - run a closed test with 12 or more testers for 14 days, which a personal
     account needs before production;
   - declare trader status (due by February 2027);
   - review the public developer name.
5. **Domain `getraylem.com` (planned; §7 uses it), owner:** register it, then publish:
   - the landing page, support email, privacy policy and terms (§7);
   - the share host (§7, Shared links).

   It unblocks publishing the OAuth consent screen, which needs Google's brand
   verification because of the logo.
6. **Android OAuth clients** for the EAS upload key and the Play app-signing key (§6).
7. **EAS:**
   - push credentials: commit `apps/mobile/google-services.json` and upload the FCM V1
     key for Android, the APNs key for iOS ([§5, Push notifications](#5-mobile-eas));
   - the production builds (iOS and Android);
   - `EXPO_PUBLIC_SENTRY_DSN`, `SENTRY_AUTH_TOKEN`, `SENTRY_ORG` (`ubyte`) and
     `SENTRY_PROJECT` (`recall-mobile`) (§5);
   - `EXPO_PUBLIC_EAS_PROJECT_ID` (not set yet), plus the values the release config
     guard requires (`easBuildConfig.js`): `EXPO_PUBLIC_API_URL`,
     `EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID` and, for iOS, `EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID`
     (the Raylem iOS client; today only in the local `.env`).
8. **Store-review account, owner:** make the password's hash with
   `uv run python -m app.modules.account.review_password`, stage `REVIEW_LOGIN_EMAIL` and
   `REVIEW_LOGIN_PASSWORD_HASH` on Fly, and give the email and password in both stores'
   review notes ([Store-review sign-in](#store-review-sign-in-owner)).
9. **Deploy:** the remaining Fly secret `SUPPORT_EMAIL` (production boot refuses
   without it; `REVENUECAT_SECRET_KEY` and `APPLE_*` are staged), then the deploy and
   `/health/ready`, then on-device QA. Before it (infrastructure check, 2026-12-07):
   - **GitHub deploy secrets.** Neither `FLY_API_TOKEN` nor `EXPO_TOKEN` is set, in the
     repository or in its `Production` environment (GitHub environment names ignore
     case, so the workflow's `production` is that one), so Actions → Deploy cannot run.
     Add both there as environment secrets ([Deploying](#deploying)). The break-glass
     `scripts/deploy-api.sh` refuses a checkout with untracked files, so run it from a
     clean clone of `main`.
   - **`EMAIL_FROM` while `RESEND_API_KEY` is staged.** Unset, the sender is the code's
     default `noreply@recall.app`, a domain that is not ours: Resend refuses it, and each
     welcome and receipt email retries and then lands in the jobs DLQ. Set `EMAIL_FROM` to
     an address on a domain verified in Resend (§8), or `EMAIL_ENABLED=false` until
     `getraylem.com` is verified.
   - **`PUBLIC_SHARE_BASE_URL` is staged.** Every shared link names that host, so it must
     serve the API's `/s/*` and `/.well-known/*` from the first day. Until
     `getraylem.com` is registered and proxied (item 5), set it to
     `https://recall-learn-api.fly.dev` ([Shared links](#shared-links-modulessharing)),
     and give the store builds the same host in `EXPO_PUBLIC_SHARE_HOST`
     (`recall-learn-api.fly.dev`): the app opens only links on the host its build names,
     so with `getraylem.com` there a fly.dev link always opens in the browser. Moving to
     `getraylem.com` later is a new store build, and links already shared on the old
     host then open in the browser.

   Optional, unset on Fly: `MATHPIX_APP_ID`/`MATHPIX_APP_KEY` (without them a maths photo
   is read by the vision model), `SHARE_APP_STORE_URL`/`SHARE_PLAY_STORE_URL` and
   `ANDROID_CERT_SHA256` (without it `/.well-known/assetlinks.json` is not served).
10. **Optional:** to show a company name in the stores instead of a personal one,
    convert to an Organization. That needs a legal entity and a D-U-N-S number,
    and Apple Support takes a few days to 2 weeks.

---

## Owner actions (you — not code)

These cannot be finished in a PR. Track them in the app under Lists → **Launch**
(created for the local Dev User), or follow [`docs/PRODUCTION.md`](./docs/PRODUCTION.md).

0. Move every account in §0 to its paid plan, with spending limits
1. Install `flyctl` + `fly auth login`
2. Confirm Neon `DATABASE_URL` + `uv run alembic current` matches `uv run alembic heads`
3. Confirm Upstash `REDIS_URL` (`rediss://`) from the Fly region
4. Cloudflare R2 bucket + Fly secrets: `STORAGE_BACKEND=r2` + `R2_*`
5. The remaining Fly secret, `SUPPORT_EMAIL` (the rest are staged; see Launch status, item 8)
6. `fly scale count app=2 worker=1` →
   deploy (Actions → Deploy) → `GET /health/ready`
7. EAS production builds (iOS + Android) with `EXPO_PUBLIC_API_URL=https://<api>`
8. On-device QA — [`docs/QA_MATRIX.md`](./docs/QA_MATRIX.md)
9. Google OAuth consent screen published (sign-in only)
10. Landing page + support URL + privacy/terms for store listings
11. `SENTRY_DSN` on the API (required) + mobile EAS secrets; Sentry alert rules and the
    outside uptime monitor (§8)
12. Redis eviction off in the Upstash console (§2)
13. Rehearse the database restore and write it down ([ROLLBACK.md](ROLLBACK.md#restoring-data));
    decide on the backup outside Neon (§1)
14. Shared links: share host, `PUBLIC_SHARE_BASE_URL`, store URLs, `APPLE_TEAM_ID`,
    `ANDROID_CERT_SHA256`, `EXPO_PUBLIC_SHARE_HOST` (§7, Shared links)

---

## Launch blockers (from FEATURES.md)

1. Cost guards (speech, Tavily, R1 weight) — done in code
2. Provision Neon, Redis, R2, Fly, EAS
3. Landing page + support URL
4. On-device QA matrix (iOS + Android)
5. R2 production attachments end-to-end

## Find one turn

"My reply at 14:32 was wrong, or never came." Everything about it from one id:

1. The account's id from its email (`users.id`), then the question's row in `messages`
   (`user_id`, `role = 'user'`, the time). Its `client_message_id` is the id the phone gave it.
2. Search the logs for that id. Every line of the turn carries it as `message`, with `turn`,
   `chat_id`, `user_id` and `request_id`, and so does every line of the jobs the turn queued
   (title, memory, compress, message index), with their `job` and `job_type`.
3. A regenerated reply, or one from an old app, has no such id: search `chat_id`, or the reply's
   own row id, which the turn's `turn_trace` line holds as `message_id`.

| Line | Says |
|---|---|
| `turn_trace` | What the turn decided: the route and why, model, tools, solver, passes that changed the text, how it ended |
| `turn_cost` | Tokens and dollars |
| `chat_stream_timing` | Where the time went |
| `job_done` | One background job's run: `outcome` (`ok`, `skipped`, `retried`, `failed`, `gave_up`, `discarded`, `timed_out`), attempt, how long it ran and waited |
| `slow_query` | A database statement that took a second or longer, without its values |

Sentry tags its events with the same ids. `fly logs` shows only recent lines, so look soon.
