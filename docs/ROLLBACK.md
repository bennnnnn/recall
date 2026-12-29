# Production rollback

Use this runbook when a release passes deployment but causes production errors.
Rollback is an incident action, not a substitute for the pre-launch gate.

The commands below name the Fly app as `$FLY_APP`. Its name is set in one place,
`fly.toml`'s `app =` line; from the repository root:

```bash
export FLY_APP="$(./scripts/fly-app-name.sh)"
```

## Before every deploy

1. Merge to `main` and let API CI (and Mobile CI) pass on that commit. The
   Deploy workflow refuses any other branch and any commit whose CI has not
   passed ([PRODUCTION.md §4](PRODUCTION.md#deploying)).
2. Confirm `cd apps/api && uv run alembic current` (against production) matches
   `uv run alembic heads`, and read the migrations this deploy adds: each must
   follow [expand, then contract](#schema-changes-expand-then-contract).
3. Record the current Git SHA, Fly image reference, mobile build numbers, and any
   secret or `fly.toml` changes in the release notes. Deploys label the image
   `git-<sha>`, so `fly releases --image` shows which commit each release ran.
4. Keep the previous production environment file in secure storage. Never commit it.
5. Know the database restore window and that a restore was rehearsed this
   quarter ([Restoring data](#restoring-data)).

## Schema changes: expand, then contract

The release command migrates before any Machine is replaced, blue-green keeps
the old release serving until the new one passes its checks, the old worker
keeps running jobs until it is stopped, and a rollback redeploys an older image
on the newer schema. So every schema change must work with the code before and
after it:

1. **Expand** (release N): add tables, nullable columns or columns with a
   default, new indexes (`CREATE INDEX CONCURRENTLY` in an `autocommit_block`
   on large tables). Code in release N may write both shapes and must not need
   the new one to exist yet in other processes.
2. **Migrate readers** (release N or N+1): code stops reading and writing the
   old column or table. Backfills run as their own migration or job.
3. **Contract** (a later release, once no deployed or rollback-candidate image
   reads the old shape): drop, rename or retype. In `upgrade()`, say why it is
   safe with a comment the CI guard looks for:
   `# expand-contract: release <sha/PR> stopped reading users.legacy_flag`.

Contracts waiting for a later release: drop `messages.search_text` (#3334
stopped naming it; an image from before it still selects it, so none may be rolled back to after
the drop). The `embedding_json` columns,
`users.response_style` and the retired `suggestions` table were dropped by migration
`0134` before any release shipped, so no deployed image could still read them.

Migration `0153` splits one push switch into two: `users.push_answers_enabled` (new)
beside `users.push_engagement_enabled` (now suggestions only; clients call it
`push_suggestions_enabled`). It copies existing opt-outs once, and neither the API nor the
app keeps a combined switch, since none shipped before it (2026-12-20). Rolling back past it
is safe for the schema, but the image from before it differs both ways:

- **Settings:** the current app sends only the two split fields, which that image's API
  ignores. It shows both switches on, and a tap saves nothing and says nothing: on the
  rolled-back image the current app cannot change these two switches. No client writes the
  old combined field, so rolling forward again needs no copy.
- **Pushes:** that image's worker sends every engagement push, answer-ready included, by
  `push_engagement_enabled` alone, both ways: a user with answers off and suggestions on
  still gets answer-ready pushes, and one with answers on and suggestions off gets none,
  until it rolls forward.

`app/tests/architecture/test_migration_safety.py` fails on a migration after
`0111` whose `upgrade()` drops, renames or retypes without that comment, and on
more than one alembic head. `0099` and `0106` dropped columns in the same
release as the code; those cannot be undone by redeploying an earlier image
(see below). Never rewrite a migration that has run in production.

Background jobs follow the same rule. A worker that has no handler for an entry's type
(the old worker during a blue-green deploy, or the restored one after a rollback) holds the
entry and looks again every 10 minutes for a day before dead-lettering it, so the release
that knows the type runs it. Add a job type in one release and enqueue it only after it is
deployed everywhere when possible. A new payload field is optional for one release: the
handler reads it with `payload.get(...)` and a default, so entries the previous release
queued still run, and only a later release may require it.

Every migration transaction has `lock_timeout = 5s` and `statement_timeout =
4min` (`alembic/env.py`). A migration that cannot get its lock fails the
release command and the old release keeps serving: rerun the deploy later. A
long data migration belongs in a job, not in one statement.

## API rollback

Fly rollback means redeploying a known-good image; it does not revert secrets,
configuration, or database data.

```bash
fly releases --app "$FLY_APP" --image
# --skip-release-command: the database is already at the newer release's head,
# which the older image's alembic does not know ("Can't locate revision"), so
# its `alembic upgrade head` would fail the rollback.
fly deploy --app "$FLY_APP" --image <known-good-image-reference> --skip-release-command
```

Before redeploying an image, check that it runs on the current schema: it must
not read a column or table a later migration dropped or renamed. With
expand/contract that holds for the previous release; it does not hold across
`0099` (learning tables) or `0106` (Google integration columns), so do not roll
back past either. The redeploy uses the blue-green strategy in the current
`fly.toml`, so the old image must pass the health checks before it takes
traffic. Leave the release command on only when the newer release added no
migration.

Rolling back past `0127` (to-dos with a date and no time): an earlier image runs on
the schema, but it does not know `todo_items.due_has_time`. It reads each date-only
to-do as due at 00:00 on its day, so its push scheduler would send every
open one the night before, at midnight minus the user's lead time, and the phone lists
them at 12:00 AM. Before redeploying such an image, mark their reminders sent, so that
image never sends them (the release with `0127` sends none either way):

```sql
UPDATE todo_items
SET notification_sent_at = now()
WHERE due_has_time = false AND checked = false AND due_at IS NOT NULL;
```

A date-only to-do the user gives a time later gets its markers cleared with its new
`due_at`, as any edit of the time does. A repeating one stays on its day for a push user
(the earlier image moves a repeat on only after it sends), and for anyone else the
earlier list moves it on and clears its markers, but nothing sends it: push is off for
them and email skips repeats. The release with `0127` moves each to its next day again on
the next list read.

After redeploy:

```bash
API_URL=https://<api-host> ./scripts/verify-production.sh --live
fly status --app "$FLY_APP"
fly logs --app "$FLY_APP"
```

`verify-production.sh --live` fails unless API readiness reports Redis `ok`,
the worker answers its health check and `alembic current` on Fly equals the
repository's head; it lists anything it could not check. If configuration
changed, restore the prior reviewed `fly.toml` and secrets separately, then
deploy the known-good image again.

## Turning one feature off

When one feature is the problem, turn it off instead of rolling the image back. Each
`*_enabled` setting in `apps/api/app/core/settings/` is read from the environment variable
of the same name in capitals, and CLAUDE.md's flag list says what each one turns off.
A secret applies to both process groups (`app` and `worker`, one Fly app), and setting it
restarts the Machines as a new release of the same image:

```bash
fly secrets set MCP_TOOL_LOOP_ENABLED=false --app "$FLY_APP"   # off
fly secrets unset MCP_TOOL_LOOP_ENABLED --app "$FLY_APP"       # back to the default
```

The switches built for a chat turn's riskiest steps: `mcp_tool_loop_enabled` (the tool
loop; nothing searches), `live_read_enabled` (the fast read of each message; word rules
decide instead), `reply_search_tool_enabled`, `formal_reader_enabled`,
`physics_cross_check_enabled`, `money_enabled`, `image_generation_enabled`,
`image_search_enabled` and `chat_history_rag_enabled`. The worker's schedulers have their
own: `server_todo_push_enabled`, `engagement_push_enabled`,
`billing_reconcile_enabled`; `email_enabled` stops every email.

## Database migration failure

The Fly release command runs `alembic upgrade head` before new machines start. If it
fails, the application image does not replace the healthy release.

- `canceling statement due to lock timeout`: another query held the table. Find
  it (`SELECT pid, now() - xact_start, query FROM pg_stat_activity WHERE state
  <> 'idle' ORDER BY 2 DESC;`) and rerun the deploy when it is gone.
- Do not run an automatic downgrade against production data.
- Inspect the failed migration and database state.
- Prefer a forward fix that is compatible with the currently running application.
- Test the repair against a Neon branch of production (a branch from "now", or
  from a past timestamp to reproduce the state before the failure).
- Run `uv run alembic current` and `uv run alembic heads` after recovery.

If a migration completed but the new application is unhealthy, verify the prior image
is schema-compatible before redeploying it. Otherwise ship a forward-compatible fix.

## Restoring data

For lost or corrupted rows (a bad migration, a bad job, an operator mistake). Neon
restores from its history inside the project's restore window
([PRODUCTION.md §1](PRODUCTION.md#backups-and-restore-owner-before-launch)); the
`neon` CLI is `neonctl` in older installs. `production` below is the Neon
project's production branch.

1. Note the last good time (UTC, RFC 3339) from logs, Sentry or the release list
   (`fly releases --app "$FLY_APP" --image`).
2. Make a branch of production as it was then (it does not touch production):

   ```bash
   neon branches create --project-id <project> --name restore-<date> \
     --parent 2026-12-01T09:30:00Z --no-secrets
   neon connection-string restore-<date> --project-id <project>
   ```

   A timestamp as `--parent` branches the project's default branch at that time.
3. Check the branch is the state you want: `cd apps/api && DATABASE_URL=<branch URL,
   postgresql+asyncpg://…> uv run alembic current`, then the rows you lost with
   `psql "<branch URL>"` (count them, read a known one).
4. Bring the data back, the smallest way that covers the loss:
   - **A few rows or one table:** copy them from the branch into production
     (`pg_dump --data-only --table=<table> "<branch URL>"`, filtered, then
     `psql "<production URL>"`, in one transaction). Nothing else changes and
     no writes are lost.
   - **The whole database:** stop writes first (`fly scale count app=0 worker=0
     --app "$FLY_APP"`; the phone shows the server as unreachable), then restore
     production to the time, keeping the replaced state:

     ```bash
     neon branches restore production ^self@2026-12-01T09:30:00Z \
       --project-id <project> --preserve-under-name production-before-restore-<date>
     ```

     The connection string stays the same, so no secret changes. (Repointing
     `DATABASE_URL` at the restore branch with `fly secrets set` works too, but
     moves production onto a branch.) Keep the app and worker stopped: first delete
     again every account deleted after the restored time, or a restored shared link is
     readable and a deleted account can sign in again. From your machine, with
     production's `DATABASE_URL` and `REDIS_URL` in the shell (`apps/api/.env.production`):
     `cd apps/api && uv run python -m app.modules.account.replay_deletions <restored
     time, e.g. 2026-12-01T09:30:00Z>` lists them, and again with `--apply` deletes them
     (each delete notes its account in Redis for 35 days, `deletion_ledger.py`). Only then
     `fly scale count app=2 worker=1 --app "$FLY_APP"`. Every write after that time is
     lost; say so to affected users.
5. Run `alembic current` against the restored database: a restore to before a
   migration needs the matching image (or `alembic upgrade head`) next.
6. Clear the cached user rows: `redis-cli --scan --pattern 'usergen:*' | xargs
   redis-cli del` against production Redis ([PRODUCTION.md §2](PRODUCTION.md#2-redis-upstash)).
   Redis itself is not restored: quota counters and queued jobs stay as they are.
7. Delete the restore branch once production is confirmed (`neon branches delete
   restore-<date>`); keep `production-before-restore-<date>` for a week.

R2 attachments are not versioned: deleted objects do not come back with a
database restore ([PRODUCTION.md §3](PRODUCTION.md#3-object-storage-cloudflare-r2)).

### Rehearsal (before launch, then every quarter)

A restore nobody has run is a guess. Run steps 1 to 3 against production with
a time an hour ago, never step 4, and time it:

1. Make the branch at a timestamp an hour back (step 2).
2. Point a local API at it (`DATABASE_URL=<branch URL> uv run alembic current`
   must print the repository's head) and read one row you know changed since:
   it must show the old value.
3. Restore the newest dump from the backup outside Neon too, once it exists
   (`pg_restore --no-owner --dbname <scratch database>`, then the same checks),
   so the copy outside Neon is known to open.
4. Delete the branch and write the result here.

| Date | Who | Restore window seen | Branch ready in | Dump restored | Notes |
|------|-----|---------------------|-----------------|---------------|-------|
| 2026-12-19 | Claude (owner's ask) | 7 days (`history_retention_seconds` 604800) | ~1 s | — (no dump outside Neon yet) | Project `recall-prod` (dawn-truth-41798447). Branch `restore-drill-2026-12-19` from production at 2026-12-14T00:00Z resolved to its last write (2026-12-12 15:29Z): schema `0144`, 15 tables, 61 indexes, and without the `pg_stat_statements` added that day, so the past state. `alembic upgrade head` on it ran `0144` to `0150` in 6 s and `alembic check` found no difference from the models. Production has no users yet, so no row was compared. The branch expired on its own (`expires_at`). |

## Worker and job recovery

Confirm the worker is present and healthy:

```bash
fly scale count app=2 worker=1 --app "$FLY_APP"
fly ssh console --app "$FLY_APP" --process-group worker -C 'curl -sf http://127.0.0.1:8001/health/ready'
```

From outside Fly, the API's `GET /health/worker` reads what the worker writes to Redis
(`apps/api/app/core/jobs/beacon.py`): 200 `{"status":"ok"}`, or 503 with a `problem`.
The deploy's smoke check reads it too; a failure there comes after the release is live,
so it is a reason to look, not to roll back on its own:

- `worker_silent`: no jobs loop wrote for 3 minutes. Check the worker exists and runs
  (the commands above, `fly logs --process-group worker`).
- `schedulers_stale`: the jobs loop runs but a scheduler (reminders, engagement, billing)
  stopped checking in for 2 minutes. Read the worker's logs; restarting its Machine clears it.
- `jobs_waiting`: the oldest job no worker took waited 10 minutes: too few workers or a
  stuck one. Inspect the queue (below) and scale the worker if it is only behind.
- `redis_unreachable`: the API could not read Redis.

Rolling the API back to an image from before `/health/worker` existed makes that route
404, so the outside monitor pages: pause it while that image runs.

The worker restarts itself: it exits with status 1 when its jobs consumer or a
scheduler dies, and Fly's `[[restart]] policy = "always"` starts it again. A
failing health check alone never restarts a Machine, so a worker that is up but
not ready (Redis unreachable: it keeps retrying) shows only in `fly checks list`
and the logs.

A failed job retries by itself for about 50 minutes before it is dead-lettered, and once
an hour the worker re-enqueues dead letters of types that are safe to run twice
(`storage_sweep`, `account_sweep_backstop`, `attachment_index`, `transactional_email`), each
at most three times. A letter its handler refused for good (a deleted user's email, a file
whose parse ran out of time) never comes back by itself; `--list` marks it `"discarded": true`,
and only a hand replay runs it again.
Dead letters older than seven days are trimmed. Inspect the queue before replaying
anything else:

```bash
cd apps/api
uv run python ../../scripts/replay_dlq.py --list
```

Replay only after the failing handler or dependency is fixed. Do not repeatedly replay
poison jobs into the same failure.

## Mobile release recovery

A bad JavaScript update (EAS Update) is undone over the air: republish the previous
update group to the same channel from the EAS dashboard (Updates → `production`), or
run `eas update:republish --group <previous-group-id>`. Installed apps pick it up on
their next two launches, as with any update.

A bad native release must be replaced through App Store Connect and Play Console.

1. Stop the staged rollout or pause the release.
2. Keep the prior approved version available where the store allows it.
3. Build the fix from a reviewed commit with the production EAS profile.
4. Re-run the physical-device sections in `docs/QA_MATRIX.md`.
5. Submit an expedited review only when user impact justifies it.
6. Once the fixed version is live in both stores, and only if the bad one must not be
   used at all (it corrupts data, or the API can no longer serve it), set
   `MIN_APP_VERSION` (Fly secret) to the fixed version, e.g. `1.4.1`. The gate compares
   the release, never the build number (iOS and Android count builds apart, and EAS
   raises only those): the fix must ship with a higher `version` in
   `apps/mobile/app.json`, and every phone must be able to get it before you set the
   secret: the Google Play release rolled out to 100 % (a staged rollout offers the fix to
   only part of the users, and the rest would see "Update Raylem" with no update in their
   store) and the iOS release live on the App Store for every user (not waiting for or
   held after review, nor in a phased release). Set it earlier and a phone its store offers
   no fix is told to update anyway; set it above the fix's `version` and every phone, the
   fixed ones included, is. Every call from an
   older build gets 426 `update_required`, and the phone shows only "Update Raylem" with
   a link to its store (`SHARE_APP_STORE_URL` / `SHARE_PLAY_STORE_URL`; production boot
   refuses the setting without both). Health routes, sign-out and calls naming no
   version are still served. Remove the secret to serve every version again (a phone already showing the
   update screen keeps it until the app is reopened). Builds from before the update
   screen existed show the 426 as an ordinary error.

Never rotate `JWT_SECRET` as a rollback shortcut; rotation signs every user out. Never
force a database downgrade solely to match a mobile version.
