"""Check a PR's Codex review against the current head. Use --request to ask for a missing pass."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from typing import Any

BOT = "chatgpt-codex-connector[bot]"
ACTIONS = "github-actions[bot]"
# How long a request from the revision workflow is given for Codex to take it up. Past it,
# the bot's request counts as ignored and the author may ask from their own account.
BOT_REQUEST_GRACE = timedelta(minutes=15)
STATE = re.compile(r"<!-- codex-review-state:v1 (.*?) -->")
FOCUS = {
    "chat": "Trace sends, retries, deletion, pagination at the cap, and reordered reads across chat switches.",
    "attachments": "Follow file ownership, cache eviction, cancellation, partial extraction and viewer recovery.",
    "auth": "Follow startup, token rotation, logout and late results across account switches.",
    "todos": "Distinguish repeated delivery of one alert from separate alerts with the same reminder ID.",
    "jobs": "Exercise overlapping workers, deadlines, stale state and failed writes.",
}


def review_status(comments: list[dict], head: str) -> str:
    for comment in reversed(comments):
        if comment["user"]["login"] != BOT:
            continue
        match = STATE.search(comment.get("body") or "")
        if not match:
            continue
        try:
            review = json.loads(match[1])["code_review"]
            if review["commit_sha"] != head:
                return "stale"
            if review["status"] == "running":
                return "running"
            if review["status"] != "completed":
                # The run on this head ended without a review ("failed", "cancelled"): it may
                # be asked for again.
                return "failed"
            if review["has_unresolved_findings"] is False:
                return "reviewed"
            return "findings" if review["has_unresolved_findings"] else "incomplete"
        except (ValueError, KeyError, TypeError):
            return "incomplete"
    return "missing"


def request_opening(head: str) -> str:
    """The words every request for ``head`` opens with, whichever copy of this script wrote
    the rest: the base branch's (the workflow) and the author's may word the focus apart."""
    return f"@codex review the complete diff at {head}."


def request_text(head: str, files: list[dict], changes: int) -> str:
    areas = {part.lower() for file in files for part in file["filename"].split("/")}
    focus = " ".join(line for name, line in FOCUS.items() if name in areas)
    large = len(files) > 6 or changes > 400
    depth = (
        "Review each subsystem separately, then check their boundaries."
        if large
        else ""
    )
    return " ".join(
        filter(
            None,
            (
                request_opening(head),
                depth,
                focus,
                "Follow AGENTS.md. Check real callers and tests for missing assertions, including concrete P2 and P3 defects. State any coverage gaps. Review only.",
            ),
        )
    )


def gh(path: str, *args: str) -> Any:
    result = subprocess.check_output(["gh", "api", path, *args], text=True)
    return json.loads(result)


def requester() -> str:
    """Who posts a request from here. In Actions the token can't read `user`: it is the bot."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return ACTIONS
    return str(gh("user")["login"])


def asked(comment: dict, me: str, now: datetime | None = None) -> bool:
    """Whether a matching request stands: this account's own, or any other account's while
    Codex may still take it up (the author's `--request` seconds before the workflow runs,
    or the workflow's before the author's). One posted long ago by someone else was
    ignored, and must not stop this account asking again (AGENTS.md)."""
    if comment["user"]["login"] == me:
        return True
    posted = datetime.fromisoformat(comment["created_at"])
    return (now or datetime.now(UTC)) - posted < BOT_REQUEST_GRACE


def last_state(comments: list[dict]) -> str:
    """When Codex last said how its review stands ("": never). Codex edits one state comment
    in place, so its ``updated_at`` is when it last spoke; a request before then was answered
    by that state, so it no longer stands."""
    for comment in reversed(comments):
        if comment["user"]["login"] == BOT and STATE.search(comment.get("body") or ""):
            return str(comment.get("updated_at") or comment.get("created_at") or "")
    return ""


def check(repo: str, number: int, request: bool) -> str:
    base = f"repos/{repo}"
    path = f"{base}/pulls/{number}"
    pr = gh(path)
    if pr["state"] != "open" or pr["draft"]:
        return "not ready"
    head = pr["head"]["sha"]
    discussion = f"{base}/issues/{number}/comments"
    pages = gh(discussion + "?per_page=100", "--paginate", "--slurp")
    comments = [c for page in pages for c in page]
    status = review_status(comments, head)
    if request and status in ("stale", "missing", "failed"):
        pages = gh(path + "/files?per_page=100", "--paginate", "--slurp")
        files = [f for page in pages for f in page]
        text = request_text(head, files, pr["additions"] + pr["deletions"])
        # After a failed run on this head, only a request since it stands.
        if status == "failed":
            answered = last_state(comments)
            since = [c for c in comments if str(c.get("created_at") or "") > answered]
        else:
            since = comments
        opening = request_opening(head)
        if any(
            (c.get("body") or "").startswith(opening) and asked(c, requester())
            for c in since
        ):
            status = "requested"
        else:
            if gh(path)["head"]["sha"] != head:
                return "changed during check"
            gh(discussion, "-f", "body=" + text)
            status = "requested"
    if status == "reviewed":
        latest = gh(path)
        if (
            latest["head"]["sha"] != head
            or latest["state"] != "open"
            or latest["draft"]
        ):
            return "changed during check"
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", type=int)
    parser.add_argument("--repo", default="bennnnnn/recall")
    parser.add_argument("--request", action="store_true")
    parser.add_argument(
        "--request-only",
        action="store_true",
        help=(
            "With --request: exit 0 once a review is requested, running or has findings "
            "(the revision workflow's use); without it, only a completed review exits 0"
        ),
    )
    args = parser.parse_args()
    status = check(args.repo, args.number, args.request)
    print(f"#{args.number} Codex review is {status}.")
    if args.request_only and status in ("requested", "running", "findings"):
        return
    if status != "reviewed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
