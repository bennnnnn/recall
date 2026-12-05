#!/usr/bin/env -S uv run python
"""Send the banter corpus to a running API and have a strong model judge each reply.

The chats and the rubric are apps/api/app/tests/behavior/banter_corpus.json and
banter_judge.py. Like scripts/battery.py this goes through the real HTTP stream, one chat per
corpus entry with its history kept, on dev accounts of its own (banter@ and banter-pro@
recall.local), so the replies are the real models'. Each plan runs in its own thread. The run's
replies, each turn's model, input tokens and first-word time, and the judge's verdicts land in
tmp/banter/<label>.json; ``--rescore`` judges a saved run again, sending nothing.

Usage (the API must be running; the judge needs OPENROUTER_API_KEY in the environment):
    python3 scripts/banter_eval.py --api http://127.0.0.1:8010 --label main
    python3 scripts/banter_eval.py --plan pro --only owner-banter --label probe
    python3 scripts/banter_eval.py --plan pro --model qwen-3.7-flash --account banter-q --label qwen
    python3 scripts/banter_eval.py --rescore tmp/banter/main.json
    python3 scripts/banter_eval.py --compare tmp/banter/main.json tmp/banter/after.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "apps" / "api"))

from battery import Battery  # noqa: E402

from app.tests.behavior.banter_judge import (  # noqa: E402
    RUBRIC,
    BanterChat,
    load,
    tally,
    transcript,
    verdicts,
)

JUDGE_MODEL = "anthropic/claude-sonnet-5.5"
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
_PRINT = threading.Lock()


def _say(text: str) -> None:
    with _PRINT:
        print(text, flush=True)


def _input_tokens(battery: Battery, pro: bool) -> int | None:
    """The day's input so far in quota units (tokens times the model's quota multiplier):
    the same model on both sides of a comparison keeps it a token count."""
    try:
        response = battery.client.get("/chats/usage/today", headers=battery._headers(pro))
        response.raise_for_status()
        return response.json().get("input_tokens")
    except (httpx.HTTPError, ValueError):
        return None


def run_plan(
    api: str, pro: bool, chats: Sequence[BanterChat], model: str, account: str
) -> list[dict[str, Any]]:
    plan = "pro" if pro else "free"
    battery = Battery(api, model=model, account=account)
    battery.check_api()
    battery.login(pro)
    rows = []
    for chat in chats:
        # The last chat's memory job runs first, so its facts never reach this one.
        battery._clear_memory(pro)
        created = battery.client.post("/chats", headers=battery._headers(pro), json={})
        created.raise_for_status()
        chat_id = created.json()["id"]
        turns = []
        for turn in chat.turns:
            battery._reset_quota(pro)
            sent = battery._send(pro, chat_id, turn.text, None)
            turns.append(
                {
                    "user": turn.text,
                    "reply": sent.reply,
                    "error": sent.error,
                    "model": sent.model,
                    "first_s": None if sent.first_token_s is None else round(sent.first_token_s, 2),
                    "input_tokens": _input_tokens(battery, pro),
                }
            )
        _say(f"{plan:4} {chat.id:26} {len(turns)} turns  {chat_id}")
        rows.append({"id": chat.id, "plan": plan, "chat_id": chat_id, "turns": turns})
    return rows


def judge(chat: BanterChat, replies: Sequence[str], key: str) -> dict[str, Any] | None:
    body = {
        "model": JUDGE_MODEL,
        "messages": [
            {"role": "system", "content": RUBRIC},
            {"role": "user", "content": transcript(chat, replies)},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": 4000,
    }
    for _ in range(3):
        try:
            response = httpx.post(
                OPENROUTER, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=120
            )
            response.raise_for_status()
            text = response.json()["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise ValueError("the judge wrote no text")
            start, end = text.find("{"), text.rfind("}")
            return json.loads(text[start : end + 1])
        except (httpx.HTTPError, ValueError, KeyError, IndexError):
            time.sleep(2)
    return None


def judge_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        sys.exit("The judge needs OPENROUTER_API_KEY in the environment.")
    return key


def judge_all(rows: list[dict[str, Any]], chats: dict[str, BanterChat]) -> None:
    key = judge_key()

    def one(row: dict[str, Any]) -> None:
        replies = [turn["reply"] or "" for turn in row["turns"]]
        row["judged"] = judge(chats[row["id"]], replies, key)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(one, rows))
    unjudged = [f"{row['plan']}:{row['id']}" for row in rows if row["judged"] is None]
    if unjudged:
        _say(f"The judge failed on {len(unjudged)} chats, scored 0: {', '.join(unjudged)}")


def report(rows: list[dict[str, Any]], chats: dict[str, BanterChat]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for plan in ("free", "pro"):
        mine = [row for row in rows if row["plan"] == plan]
        if not mine:
            continue
        judged = [
            (
                chats[row["id"]],
                verdicts(chats[row["id"]], [t["reply"] or "" for t in row["turns"]], row["judged"]),
            )
            for row in mine
        ]
        for row, (_chat, found) in zip(mine, judged, strict=True):
            for turn, verdict in zip(row["turns"], found, strict=True):
                turn["verdict"] = {
                    "score": verdict.score,
                    "flags": verdict.flags,
                    "why": verdict.why,
                    "passed": verdict.passed,
                }
        by = tally(judged)
        out[plan] = {
            name: {
                "passed": t.passed,
                "total": t.total,
                "rate": round(t.rate, 3),
                "mean": round(t.mean, 2),
                "flags": dict(sorted(t.flags.items(), key=lambda kv: -kv[1])),
            }
            for name, t in sorted(by.items())
        }
        print(f"\n{plan.upper()}")
        for name, t in sorted(by.items(), key=lambda kv: (kv[0] == "all", kv[0])):
            top = ", ".join(
                f"{flag} {n}" for flag, n in sorted(t.flags.items(), key=lambda kv: -kv[1])[:4]
            )
            print(f"  {name:13} {t.passed:>3}/{t.total:<3} {t.rate:6.1%}  mean {t.mean:.2f}  {top}")
    return out


def _cell(row: dict[str, Any] | None) -> str:
    if not row:
        return "-"
    return f"{row['passed']:>3}/{row['total']:<3} {row['rate']:6.1%} {row['mean']:.2f}"


def compare(before: dict[str, Any], after: dict[str, Any]) -> None:
    for plan in ("free", "pro"):
        if plan not in before["summary"] or plan not in after["summary"]:
            continue
        print(f"\n{plan.upper()}  category      before            after")
        b, a = before["summary"][plan], after["summary"][plan]
        for name in sorted(set(b) | set(a), key=lambda n: (n == "all", n)):
            print(f"  {name:13} {_cell(b.get(name)):22} {_cell(a.get(name))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8010")
    parser.add_argument("--label", default="run")
    parser.add_argument("--plan", choices=("free", "pro", "both"), default="both")
    parser.add_argument("--only", help="comma-separated chat ids")
    parser.add_argument("--category", help="one category of chats")
    parser.add_argument("--model", default="auto", help="one model alias for every turn")
    parser.add_argument("--out", default=str(ROOT / "tmp" / "banter"))
    parser.add_argument(
        "--account", default="banter", help="dev account name, so runs can go side by side"
    )
    parser.add_argument("--rescore", help="judge a saved run again, sending nothing")
    parser.add_argument("--compare", nargs=2, help="two saved runs' summaries side by side")
    args = parser.parse_args()
    if args.compare:
        before, after = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare)
        compare(before, after)
        return
    judge_key()
    chats = {chat.id: chat for chat in load()}
    if args.rescore:
        saved = json.loads(Path(args.rescore).read_text(encoding="utf-8"))
        rows = saved["rows"]
        judge_all(rows, chats)
        saved["summary"] = report(rows, chats)
        Path(args.rescore).write_text(json.dumps(saved, indent=1, ensure_ascii=False))
        return
    chosen = list(chats.values())
    if args.only:
        wanted = set(args.only.split(","))
        chosen = [chat for chat in chosen if chat.id in wanted]
    if args.category:
        chosen = [chat for chat in chosen if chat.category == args.category]
    plans = [False, True] if args.plan == "both" else [args.plan == "pro"]
    with ThreadPoolExecutor(max_workers=len(plans)) as pool:
        results = list(
            pool.map(lambda pro: run_plan(args.api, pro, chosen, args.model, args.account), plans)
        )
    rows = [row for result in results for row in result]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{args.label}.json"
    record: dict[str, Any] = {"label": args.label, "api": args.api, "model": args.model}
    # The replies are saved before the judge reads them, so a failed judge loses no run
    # (``--rescore`` judges the file again).
    path.write_text(json.dumps({**record, "rows": rows}, indent=1, ensure_ascii=False), "utf-8")
    judge_all(rows, chats)
    record |= {"summary": report(rows, chats), "rows": rows}
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nRun record: {path}")


if __name__ == "__main__":
    main()
