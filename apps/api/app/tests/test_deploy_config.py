"""A deploy must not be an outage that cuts replies.

fly.toml had no kill_timeout (Fly stops a Machine 5s after its signal) and
uvicorn had no --timeout-graceful-shutdown, and the single app Machine was
replaced with the rolling default, which stops it before its replacement is
healthy. Chat turns finish, or stop and save, inside the 30s grace window,
which these numbers promise.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

_REPO = Path(__file__).resolve().parents[4]
_FLY = tomllib.loads((_REPO / "fly.toml").read_text())
_DOCKERFILE = (_REPO / "apps" / "api" / "Dockerfile").read_text()
GRACEFUL_SECONDS = 30
# Lifespan shutdown after uvicorn's drain: background tasks get up to 10s.
LIFESPAN_DRAIN_SECONDS = 10


def _graceful(command: str) -> int:
    found = re.search(r"--timeout-graceful-shutdown (\d+)", command)
    assert found is not None, f"no --timeout-graceful-shutdown in {command!r}"
    return int(found.group(1))


def test_uvicorn_drains_for_the_promised_window_in_both_launchers() -> None:
    docker_cmd = re.search(r"CMD \[.*uvicorn.*\]", _DOCKERFILE)
    assert docker_cmd is not None
    assert _graceful(_FLY["processes"]["app"]) == GRACEFUL_SECONDS
    assert _graceful(docker_cmd.group(0)) == GRACEFUL_SECONDS


def test_fly_waits_out_the_drain_before_killing() -> None:
    assert int(_FLY["kill_timeout"]) == 45
    assert int(_FLY["kill_timeout"]) > GRACEFUL_SECONDS + LIFESPAN_DRAIN_SECONDS


def test_bluegreen_has_a_health_check_for_every_process_group() -> None:
    """Blue-green waits for the new Machines' checks before moving traffic;
    a group without checks would count as healthy as soon as it started."""
    assert _FLY["deploy"]["strategy"] == "bluegreen"
    assert _FLY["deploy"]["release_command"].endswith("alembic upgrade head")
    groups = set(_FLY["processes"])
    checked = (
        set(_FLY["http_service"]["processes"]) if _FLY["http_service"].get("checks") else set()
    )
    checked |= {check["process"] for check in _FLY.get("checks", [])}
    assert groups <= checked, f"process groups without health checks: {groups - checked}"


def test_fly_checks_the_app_by_liveness_and_postgres_readiness_only() -> None:
    """/health/dependencies (the phone's connection check) answers 503 with Redis down.
    A Fly check on it would take every app Machine out of routing in a Redis blip."""
    paths = sorted(check["path"] for check in _FLY["http_service"]["checks"])
    assert paths == ["/health", "/health/ready"]


def test_chat_turns_finish_then_save_inside_uvicorns_wait() -> None:
    """The drain lets turns finish, then stops the rest with time to save (shutdown_drain)."""
    from app.modules.chat.shutdown_drain import FINISH_SECONDS, SAVE_SECONDS

    assert FINISH_SECONDS + SAVE_SECONDS < GRACEFUL_SECONDS


def test_two_app_machines_always_run() -> None:
    """One app Machine was one host failure from an outage (pre-launch review H10)."""
    assert int(_FLY["http_service"]["min_machines_running"]) >= 2
    assert _FLY["http_service"]["auto_stop_machines"] is False


def test_ci_tests_on_the_images_python() -> None:
    """CI let uv pick any 3.14 while the image pins one; both now name the same release."""
    image = re.search(r"^FROM python:(\d+\.\d+\.\d+)-slim", _DOCKERFILE, re.MULTILINE)
    assert image is not None
    workflow = (_REPO / ".github" / "workflows" / "api-ci.yml").read_text()
    pinned = re.findall(r'python-version: "([^"]+)"', workflow)
    assert pinned and set(pinned) == {image.group(1)}
    assert workflow.count("astral-sh/setup-uv@") == len(pinned)


def _vm_memory_mb(process: str) -> int:
    (vm,) = [vm for vm in _FLY["vm"] if vm["processes"] == [process]]
    size = str(vm["memory"]).lower()
    return int(size[:-2]) * 1024 if size.endswith("gb") else int(size.removesuffix("mb"))


def test_the_worker_has_room_for_the_api_and_its_document_processes() -> None:
    """The worker imports the whole API (355 MB on Python 3.14) and runs two document
    processes of about 70 MB: about 500 MB at peak, all of the 512 MB it had."""
    assert _vm_memory_mb("worker") >= 1024
    assert _vm_memory_mb("app") == 2048
