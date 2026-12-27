"""``POST /math/calculate``: the answer, nothing to show, the rate limit and a slow draft."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.core.sympy_slots import WorkerBusyError
from app.main import create_app
from app.modules.math.calculator.worked_out import CalculatorAnswer

_API = "app.modules.math.calculator.api"


def _post(draft: str, *, allowed: bool = True, solve: AsyncMock | None = None):
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    with (
        patch(f"{_API}.get_redis_client", return_value=MagicMock()),
        patch(f"{_API}.allow_request_unless_down", AsyncMock(return_value=allowed)),
        patch(f"{_API}.run_sympy", solve or AsyncMock(return_value=None)),
    ):
        return TestClient(app).post("/math/calculate", json={"draft": draft})


def test_an_answer_is_returned():
    solve = AsyncMock(return_value=CalculatorAnswer("value", "= 2 x"))
    assert _post("$x+x$", solve=solve).json() == {"kind": "value", "latex": "= 2 x"}


def test_a_draft_with_nothing_to_show_or_too_slow_is_empty():
    empty = {"kind": None, "latex": ""}
    assert _post("$x$").json() == empty
    assert _post("$x$", solve=AsyncMock(side_effect=TimeoutError)).json() == empty


def test_a_draft_no_worker_was_free_for_is_no_empty_answer():
    # The phone keeps an empty answer for the draft, and never asks for it again.
    assert _post("$x+x$", solve=AsyncMock(side_effect=WorkerBusyError)).status_code == 429


def test_a_draft_is_bounded_and_rate_limited():
    assert _post("x" * 401).status_code == 422
    assert _post("$x+x$", allowed=False).status_code == 429


def test_a_visitor_with_no_account_is_refused():
    assert (
        TestClient(create_app()).post("/math/calculate", json={"draft": "x+x"}).status_code == 401
    )
