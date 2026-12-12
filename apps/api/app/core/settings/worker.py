"""The background jobs worker: concurrency, stream bound, deadlines, health port."""

from pydantic import BaseModel


class WorkerSettings(BaseModel):
    # Max jobs one worker process runs at once; it keeps reading while a slot
    # is free, so a slow LLM job never holds back compress/topic/todo jobs.
    # Jobs spend nearly all their time awaiting a model, holding no database
    # connection (tests/architecture/test_session_awaits.py), so slots are cheap:
    # 32 keeps the worker count (and its connections) down at high turn rates.
    # Multi-call types keep their own caps (``max_running`` in background/handlers.py),
    # and the worker's database pool is set smaller than its slots in fly.toml.
    jobs_worker_concurrency: int = 32
    # Hard ceiling on the Redis jobs stream (entries), carried on every XADD. The
    # worker trims entries already run and acked on its reclaim cadence
    # (``queue.trim_jobs_stream``); this cap is for when no worker reads: past it the
    # oldest jobs are dropped, run or not, so Redis (quota, auth revocation, rate
    # limits) stays healthy. Never below 10,000 (``queue._MAXLEN``); 0 disables it.
    jobs_stream_max_len: int = 50_000
    # Deadline for one attempt of one background job. Each job holds one of the
    # worker's slots (``jobs.inflight``), so a hung handler holds that slot until
    # this ends it. An attempt that runs this long goes to the DLQ (not retried).
    # Generous: the memory history scan reads 40 chats (one extraction each, some seconds)
    # and resumes where it stopped.
    job_timeout_seconds: float = 900.0
    # Port of the worker's tiny /health/ready (deploy checks, uptime monitors;
    # Fly never restarts on a failing check, worker_main exits instead). 0
    # disables the worker health server (e.g. process_role=all dev).
    worker_health_port: int = 8001
    # Product events are kept this many days, then folded into per-day counts
    # (``product_event_daily``) and deleted: two rows a chat turn kept forever.
    analytics_event_retention_days: int = 90
    analytics_retention_interval_seconds: int = 3600
    # Rows deleted per statement, and per cycle, so a backlog drains in steps.
    analytics_retention_delete_batch: int = 5_000
    analytics_retention_max_deletes_per_cycle: int = 200_000
    # Hourly data retention: drafts never sent to, and daily usage rows past a year.
    data_retention_interval_seconds: int = 3600
    abandoned_draft_chat_hours: int = 168
    usage_daily_retention_days: int = 400
    data_retention_delete_batch: int = 1_000
    data_retention_max_deletes_per_cycle: int = 50_000
