"""Authenticated account update, logout, and deletion workflows."""

import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Collection
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import user_cache
from app.core.access_tokens import REVOKED_SINCE_PREFIX, signed_session_id
from app.core.config import Settings
from app.core.db import SessionLocal
from app.core.jobs import JobSkipped, enqueue, purge_user_jobs, schedule_job
from app.core.validation import normalize_avatar_url
from app.exceptions import (
    AuthenticationError,
    DomainError,
    OpenCallsUnconfirmedError,
    RedisUnavailableError,
)
from app.gateways import apple_revoke
from app.models.orm import User
from app.models.schemas.auth import PUSH_SUGGESTIONS_COLUMN
from app.modules import memory as memory_service
from app.modules.account import quota_carryover
from app.modules.account import tokens as tokens_service
from app.modules.account.deletion_ledger import record_deleted
from app.modules.attachments import service as attachments_service
from app.modules.billing import plan as plan_service
from app.modules.chat import service as chats_service
from app.modules.memory import crud as memory_crud
from app.modules.sharing import service as sharing_service
from app.modules.todos import service as todos_service
from app.repositories import push_tokens as push_tokens_repo
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)


async def update_account(
    session: AsyncSession,
    user: User,
    settings: Settings,
    fields: dict[str, Any],
) -> User:
    # The suggestions switch is stored in the nudges' indexed column.
    if "push_suggestions_enabled" in fields:
        fields[PUSH_SUGGESTIONS_COLUMN] = fields.pop("push_suggestions_enabled")
    # An older app still sends default_model: it chooses through the same rule.
    chosen = fields.pop("default_model", None)
    if chosen is not None and "enabled_models" not in fields:
        fields["enabled_models"] = plan_service.models_choosing(user, settings, chosen)
    if "enabled_models" in fields:
        fields["enabled_models"] = plan_service.validate_enabled_models_for_update(
            user,
            fields["enabled_models"],
            settings,
        )
    # A rename changes which saved name facts the memory block keeps (memory.user_name),
    # and Include sensitive topics which private facts it may use (memory.retrieval).
    memory_changed = any(
        field in fields and fields[field] != getattr(user, field)
        for field in ("memory_enabled", "memory_include_sensitive", "name")
    )
    # Only a PATCH that names a zone reads the old one.
    new_zone = fields.get("timezone")
    zones = (user.timezone, new_zone) if isinstance(new_zone, str) and new_zone else None
    zone_moved = zones is not None and zones[0] != zones[1]
    if fields.get("avatar_url") or zone_moved:
        try:
            if fields.get("avatar_url"):
                fields["avatar_url"] = await _claimed_avatar(session, user, fields["avatar_url"])
            updated = await users_repo.update(session, user, commit=False, **fields)
            user_id = updated.id
            if zones is not None and zone_moved:
                # A date alone stays on its day in the new zone, in the same commit.
                await todos_service.keep_date_only_days(
                    session, user_id, old_timezone=zones[0], new_timezone=zones[1]
                )
            await session.commit()
            await user_cache.publish_change(user_id)
            await session.refresh(updated)
        except BaseException:
            await session.rollback()
            raise
    else:
        updated = await users_repo.update(session, user, **fields)
    if memory_changed:
        await memory_service.invalidate_memory_block(user.id)
    return updated


async def _claimed_avatar(session: AsyncSession, user: User, raw: str) -> str:
    """The uploaded photo's path, claimed as this user's profile photo."""
    avatar_url = normalize_avatar_url(raw)
    if avatar_url is None:
        raise ValueError("Choose an uploaded photo that has finished uploading.")
    attachment_id = UUID(avatar_url.split("/")[2])
    if not await attachments_service.claim_profile_photo(session, attachment_id, user.id):
        raise ValueError("Choose an uploaded photo that has finished uploading.")
    return avatar_url


async def upgrade_to_pro_for_dev(
    session: AsyncSession,
    user: User,
    *,
    plan: str = "pro",
) -> User:
    return await users_repo.update(session, user, plan=plan)


async def logout(
    session: AsyncSession,
    redis: Redis,
    settings: Settings,
    *,
    access_token: str | None,
    refresh_token: str | None,
    expo_push_token: str | None = None,
) -> None:
    """End this device's session; with ``expo_push_token``, this device stops getting the
    account's reminders too. Signed out, a phone kept showing them on its lock screen.
    """
    # Resolve the owner before revocation. Registration takes the same user lock,
    # then checks the credential again, so a stalled old request cannot reclaim it.
    owner = None
    proof = None
    if access_token or refresh_token:
        owner = await _session_owner(redis, settings, access_token, refresh_token)

        # A database failure after revocation must not strand a push registration.
        # Bind this single-purpose retry to the exact logout and device. No raw
        # credentials or push tokens are stored. Successful cleanup removes it.
        def proof_key(device: str | None) -> str:
            fingerprint = json.dumps([access_token, refresh_token, device]).encode()
            return "logout:push:" + hashlib.sha256(fingerprint).hexdigest()

        proof = proof_key(expo_push_token)
        if owner is None:
            retained = await redis.get(proof)
            if not retained and expo_push_token:
                # A retry may now know a push token that timed out on the phone.
                # The earlier proof authorizes only its original session's rows.
                proof = proof_key(None)
                retained = await redis.get(proof)
                expo_push_token = None
            if retained:
                account, sid = json.loads(retained)
                owner = (UUID(account), sid)
        if owner is not None:
            await users_repo.lock_for_delete(session, owner[0])
            await redis.set(
                proof,
                json.dumps([str(owner[0]), owner[1]]),
                ex=settings.jwt_refresh_expire_days * 86400,
                nx=True,
            )
    if access_token and not refresh_token:
        # No refresh token (the phone could not read it): this device's session only, and
        # its refresh token too while the account's set still holds it.
        if owner is None:
            user_id = await tokens_service.verify_access_token(redis, access_token, settings)
            session_id = tokens_service.session_id_from_access_token(access_token, settings)
        else:
            user_id, session_id = owner
        if session_id:
            await tokens_service.end_session(redis, user_id, session_id, settings=settings)
    # The session ends, every access token it issued with it, not only the one presented.
    await tokens_service.end_own_session(
        redis, settings, access_token=access_token, refresh_token=refresh_token
    )
    if owner is not None and owner[1]:
        # A committed rotation may have lost its response. The phone may
        # still remember the previous Expo token, or none at all.
        await push_tokens_repo.stage_session_removal(session, owner[0], owner[1])
    committed = False
    if owner is not None and expo_push_token:
        user_id, registered_by = owner
        previous = await push_tokens_repo.registration_session(session, user_id, expo_push_token)
        # An older session revoked elsewhere can no longer unregister its device.
        if (
            previous
            and previous != registered_by
            and not await tokens_service.session_is_live(redis, user_id, previous)
        ):
            registered_by = previous
        if not previous or previous == registered_by:
            await push_tokens_repo.delete_token(
                session, user_id, expo_push_token, registered_by=registered_by
            )
            committed = True
    if owner is not None and proof:
        if not committed:
            await session.commit()
        await redis.delete(proof)


async def revoke_device(
    session: AsyncSession,
    redis: Redis,
    user_id: UUID,
    session_id: str,
    *,
    current_session_id: str | None,
    settings: Settings,
) -> None:
    """Remote sign-out removes the device's notifications without waiting for it to reconnect."""
    if current_session_id and session_id == current_session_id:
        raise tokens_service.CurrentSessionError("Cannot revoke the current session")
    await users_repo.lock_for_delete(session, user_id)
    # Stage the delete before revocation. If the commit fails afterward,
    # the exact account/session registration proves cleanup is still owed
    # on a retry, even though Redis has already forgotten the refresh family.
    removed = await push_tokens_repo.stage_session_removal(session, user_id, session_id)
    try:
        await tokens_service.revoke_session(
            redis, user_id, session_id, current_session_id=current_session_id, settings=settings
        )
    except tokens_service.SessionNotFoundError:
        if not removed:
            raise
    await session.commit()


async def logout_everywhere(
    session: AsyncSession,
    redis: Redis,
    settings: Settings,
    user_id: UUID,
    *,
    access_token: str | None,
) -> None:
    """End every session, and forget every device's push token: no signed-out phone keeps
    getting this account's reminders."""
    # Commit the removal while authentication still permits a retry. Each
    # commit releases the registration lock, so reacquire it and confirm the
    # account is empty before revoking, holding the lock through revocation.
    for _ in range(3):
        await users_repo.lock_for_delete(session, user_id)
        if not await push_tokens_repo.list_for_user(session, user_id):
            await tokens_service.purge_user_sessions(redis, user_id, settings)
            if access_token:
                await tokens_service.revoke_access_token(redis, access_token, settings)
            return
        await push_tokens_repo.delete_for_user(session, user_id)
    raise DomainError("Devices are still registering. Retry sign out.", status_code=503)


async def _session_owner(
    redis: Redis, settings: Settings, access_token: str | None, refresh_token: str | None
) -> tuple[UUID, str | None] | None:
    """The account a live access or refresh token of this device belongs to, and its
    session (None for an access token from before sessions were named)."""
    if access_token:
        try:
            user_id = await tokens_service.verify_access_token(redis, access_token, settings)
            return user_id, signed_session_id(access_token, settings)
        except AuthenticationError:
            pass  # expired: the refresh token still proves the session
    return (
        await tokens_service.refresh_token_session(redis, refresh_token) if refresh_token else None
    )


# The account's sweep is also scheduled before its rows commit, in case the one queued
# after the commit is lost (Redis failing at that moment, or the process ending). It runs
# this long after and skips an account still there; a delete commits well within it.
# Its own type: a worker from before the existence check holds an entry of a type it
# does not know (docs/ROLLBACK.md), where it would sweep a live account's files.
SWEEP_BACKSTOP_SECONDS = 600
SWEEP_JOB = "storage_sweep"
SWEEP_BACKSTOP_JOB = "account_sweep_backstop"


async def delete_account(
    session: AsyncSession,
    redis: Redis,
    settings: Settings,
    user: User,
    *,
    apple_authorization_code: str | None = None,
) -> None:
    """Delete the account and everything stored for it: complete, or refused whole.

    1. The usage counters are carried (``quota_carryover``). Redis failing refuses the
       delete (503 ``unavailable``) with nothing undone.
    2. One transaction deletes every row; before it commits, the account's sweep is
       scheduled as a backstop (Redis refusing that refuses the delete too). The database
       failing rolls it all back: 503 ``unavailable``, still signed in, so the phone's
       retry deletes it, and the backstop finds the account and leaves it alone.
    3. Committed, the account is gone. Only then what is outside the database: every
       session ends and the sweep is queued at once; the sweep (``sweep_deleted_account``)
       hangs up any live call still open, then deletes the stored files in the worker,
       under the account's prefix, so the request makes no storage call. None of these
       fails the request: each is idempotent and the sweep does it again.

    The sessions and files used to go first: the database failing after them left the
    account signed out everywhere with its files deleted and every other row kept, and
    the phone read its retry's 401 as "deleted".

    *apple_authorization_code* is a fresh Sign in with Apple code the phone
    asked for; with it, the user's Apple grant is revoked last, best effort
    (``gateways/apple_revoke.py``), so Apple being down never blocks the delete.
    """
    apple_sub = user.apple_sub
    user_id = user.id
    await quota_carryover.save_on_delete(redis, settings, user)
    sweep, storage_keys = await _erase_account(session, redis, user_id)
    try:
        # At once, so a restore before the sweep runs still deletes it again.
        await record_deleted(redis, user_id, now=time.time())
    except Exception:
        logger.warning("Deletion ledger write failed; the sweep records it", exc_info=True)
    try:
        await tokens_service.purge_user_sessions(redis, user_id, settings)
    except Exception:
        logger.warning("Session purge after delete failed; its sweep ends them", exc_info=True)
    await attachments_service.delete_account_files(user_id, storage_keys)
    await enqueue(redis, SWEEP_JOB, sweep, dedupe_key=_sweep_dedupe_key(user_id))
    if apple_sub and apple_authorization_code:
        await apple_revoke.revoke_authorization_code(
            settings, apple_authorization_code, expected_sub=apple_sub
        )
    elif apple_sub:
        logger.info("Apple-linked account deleted without an Apple code; grant not revoked")


async def _erase_account(
    session: AsyncSession, redis: Redis, user_id: UUID
) -> tuple[dict[str, object], list[str]]:
    """Every row in one transaction, its backstop sweep scheduled before the commit.

    Returns the sweep's payload and the stored files' keys. Rolls back and raises on any
    failure, so nothing is deleted.
    """
    from app.modules.conversation.history import forget_user_chats

    try:
        await users_repo.lock_for_delete(session, user_id)
        # Keyed by reply id, not user id, so only the rows can find them: read under the
        # lock, before the messages go, and dropped by the sweep.
        reply_ids = await chats_service.follow_up_reply_ids(session, user_id)
        sweep: dict[str, object] = {"user_id": str(user_id), "reply_ids": reply_ids}
        try:
            await schedule_job(
                redis,
                SWEEP_BACKSTOP_JOB,
                sweep,
                delay_s=SWEEP_BACKSTOP_SECONDS,
                dedupe_key=_sweep_dedupe_key(user_id),
            )
        except (RedisError, OSError) as exc:
            raise RedisUnavailableError() from exc
        storage_keys = await erase_user_rows(session, user_id, commit=False)
        await session.commit()
    except BaseException:
        await session.rollback()
        raise
    user_cache.forget_user(user_id)
    forget_user_chats(user_id)
    return sweep, storage_keys


def _sweep_dedupe_key(user_id: UUID) -> str:
    return f"{SWEEP_JOB}:{user_id}"


# Hangs up every live call the account has open (live talk, live dictation): speech's
# ``account_calls.hang_up_account_calls``, passed in by the job's handler, since speech
# reads account and account may not import it back.
HangUpCalls = Callable[[Redis, Settings, UUID], Awaitable[None]]


async def sweep_deleted_account(
    settings: Settings,
    redis: Redis,
    user_id: UUID,
    reply_ids: list[str],
    *,
    hang_up_calls: HangUpCalls,
) -> None:
    """Finish a committed account delete: the worker's ``storage_sweep``.

    First hangs up every live talk call and live dictation still open: the purge below
    drops the keys and the jobs that would end them, and the deleted account's phone
    cannot. Then ends every session, drops the cached follow-up questions, every Redis key
    and job naming the user, and every stored object left under its prefix. Each step is
    idempotent and a failure retries the job. The account is first noted in the
    deletion ledger, which a restore replays. A hang-up OpenAI does not confirm purges the
    rest anyway, keeps what ends that call, and retries. Raises ``JobSkipped`` while the
    account exists: the backstop of a delete that rolled back must leave it alone.
    """
    async with SessionLocal() as session:
        if await users_repo.get_by_id(session, user_id) is not None:
            raise JobSkipped("account still exists")
    # Noted again (the delete noted it; this covers Redis failing then): a restore from an
    # older backup deletes it again (``deletion_ledger``). First, so a failure retries it.
    await record_deleted(redis, user_id, now=time.time())
    open_calls: OpenCallsUnconfirmedError | None = None
    try:
        await hang_up_calls(redis, settings, user_id)
    except OpenCallsUnconfirmedError as exc:
        # The purge still runs: only the keys that find those calls and the jobs that
        # hang them up stay, so OpenAI refusing a hang-up never keeps the account's data.
        open_calls = exc
    keep_keys = open_calls.keys if open_calls else ()
    keep_jobs = open_calls.job_types if open_calls else frozenset()
    await tokens_service.purge_user_sessions(redis, user_id, settings)
    await chats_service.forget_follow_up_questions(redis, reply_ids)
    await purge_user_redis_keys(redis, user_id, keep=keep_keys)
    await purge_user_jobs(
        redis, user_id, keep_types=frozenset({SWEEP_JOB, SWEEP_BACKSTOP_JOB, *keep_jobs})
    )
    await attachments_service.sweep_account_storage(settings, user_id)
    if open_calls is not None:
        raise open_calls


# Kept after a delete: the cutoff that keeps the deleted account's already
# issued access tokens rejected (it expires with them), and job markers.
_KEEP_AFTER_DELETE_PREFIXES = (REVOKED_SINCE_PREFIX, "jobdone:")
_PURGE_SCAN_COUNT = 1000
_PURGE_BATCH = 500


async def erase_user_rows(
    session: AsyncSession, user_id: UUID, *, commit: bool = True
) -> list[str]:
    """Every row of the account, the user's own last; the keys of its stored files.

    Under the user's row lock (memory writers take it first) each module deletes its
    rows, children before the chats and the user they hang from; ``users_repo`` then
    deletes the core rows and the user. Commits unless ``commit=False``.
    """
    await users_repo.lock_for_delete(session, user_id)
    for delete_rows in (
        memory_crud.delete_user_rows,
        todos_service.delete_user_rows,
        sharing_service.delete_user_rows,
    ):
        await delete_rows(session, user_id)
    storage_keys = await attachments_service.delete_user_rows(session, user_id)
    await users_repo.delete_user(session, user_id, commit=commit)
    return storage_keys


async def purge_user_redis_keys(redis: Redis, user_id: UUID, *, keep: Collection[str] = ()) -> int:
    """Delete every Redis key that names a deleted user, but those in ``keep``. Returns
    the count.

    Memory caches, reminder and settings cards, web-search and voice
    lookups, usage counters and history-scan state are all keyed by user id.
    One SCAN pass covers them, including key families added later. Runs in
    the worker (``storage_sweep``): a full keyspace scan does not belong on
    the request path.
    """
    needle = str(user_id)
    batch: list[str] = []
    removed = 0
    async for raw in redis.scan_iter(match=f"*{needle}*", count=_PURGE_SCAN_COUNT):
        key = raw.decode() if isinstance(raw, bytes) else str(raw)
        if key.startswith(_KEEP_AFTER_DELETE_PREFIXES) or needle not in key or key in keep:
            continue
        batch.append(key)
        if len(batch) >= _PURGE_BATCH:
            removed += int(await redis.unlink(*batch) or 0)
            batch = []
    if batch:
        removed += int(await redis.unlink(*batch) or 0)
    if removed:
        logger.info("Account Redis purge user_id=%s removed=%s", user_id, removed)
    return removed


__all__ = [
    "SWEEP_BACKSTOP_JOB",
    "SWEEP_JOB",
    "delete_account",
    "logout",
    "purge_user_redis_keys",
    "sweep_deleted_account",
    "update_account",
    "upgrade_to_pro_for_dev",
]
