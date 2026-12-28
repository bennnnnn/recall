"""MCP adapter tests."""

import asyncio
from dataclasses import replace
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.timezone import resolve_timezone
from app.gateways.mcp.registry import get
from app.modules.math.sympy_tool import SympyAdapter
from app.modules.web_search import WebSearchAdapter
from app.process_bootstrap import setup_mcp_adapters
from app.tests.tool_context import tool_context


def _today(zone: str) -> str:
    """Today on the user's clock, as a page writes it ("December 06 2026")."""
    return datetime.now(resolve_timezone(zone)).strftime("%B %d %Y")


def test_sympy_adapter_shim_is_the_math_tool():
    import app.modules.math.sympy_tool as legacy
    import app.modules.math.sympy_tool as math_tool

    assert legacy is math_tool
    assert legacy.SympyAdapter is SympyAdapter


@pytest.mark.asyncio
async def test_web_search_adapter_missing_query():
    adapter = WebSearchAdapter(Settings())
    ctx = tool_context()
    result = await adapter.invoke({}, ctx)
    assert "Missing query" in result.content
    # A call that never searched does not use up the turn's one search.
    assert ctx.first_results == {}


@pytest.mark.asyncio
async def test_web_search_adapter_uses_cached_search_with_the_turn_context(fake_redis):
    """Model-initiated web_search must go through search_cache (Tavily quota)."""
    from app.gateways.web_search_gateway import WebSearchHit

    user = MagicMock()
    user.id = uuid4()
    adapter = WebSearchAdapter(Settings(web_search_enabled=True, mock_llm_enabled=True))
    hit = WebSearchHit(title="T", url="https://example.com", snippet="s")
    ctx = tool_context(user=user, redis=fake_redis)

    with patch(
        "app.modules.web_search.tool.run_cached_search",
        AsyncMock(return_value=([hit], ["q"])),
    ) as cached:
        result = await adapter.invoke({"query": "latest news"}, ctx)

    cached.assert_awaited_once()
    assert cached.await_args.args[1] == ["latest news"]
    assert cached.await_args.kwargs["user"] is user
    assert cached.await_args.kwargs["redis"] is fake_redis
    # The turn's one Tavily budget, by reference.
    assert cached.await_args.kwargs["budget"] is ctx.tavily_budget
    assert "BEGIN UNTRUSTED CONTENT — web search" in result.content
    assert "- T: https://example.com" in result.content
    assert result.data is not None
    assert result.data["hits"] == [
        {"title": "T", "url": "https://example.com", "snippet": "s"},
    ]


@pytest.mark.asyncio
async def test_web_search_adapter_searches_today_s_news_pages(fake_redis):
    """Today's date written into the query found pages about the date ("How long until
    December 6, 2026?") for "whats going on in the news today" (jordan#113, 2026-12-05):
    the words stay the read's, and the search is for news pages from the last day."""
    from app.gateways.web_search_gateway import WebSearchHit

    adapter = WebSearchAdapter(Settings(web_search_enabled=True, mock_llm_enabled=True))
    today = _today("America/Los_Angeles")
    hit = WebSearchHit(title="T", url="https://example.com", snippet=f"Reported {today}.")
    cached = AsyncMock(return_value=([hit], ["q"]))
    ctx = tool_context(
        redis=fake_redis,
        user_query="What's in the news in the U.S. today?",
        user_timezone="America/Los_Angeles",
    )

    with patch("app.modules.web_search.tool.run_cached_search", cached):
        result = await adapter.invoke({"query": "major U.S. news today"}, ctx)

    assert cached.await_args.args[1] == ["major U.S. news today"]
    assert cached.await_args.kwargs["news_range"] == "day"
    assert "Only 1 matching result(s) were verified" in result.content
    assert "do not invent extra items" in result.content


@pytest.mark.asyncio
async def test_web_search_adapter_rejects_old_results_for_ai_developments_today(fake_redis):
    from app.gateways.web_search_gateway import WebSearchHit

    adapter = WebSearchAdapter(Settings(web_search_enabled=True, mock_llm_enabled=True))
    stale = WebSearchHit(
        title="Meta releases Llama 3",
        url="https://example.com/old",
        snippet="Published April 18, 2024.",
    )
    cached = AsyncMock(return_value=([stale], ["q"]))
    ctx = tool_context(
        redis=fake_redis,
        user_query="What are the three most important AI developments today?",
        user_timezone="America/Los_Angeles",
    )

    with patch("app.modules.web_search.tool.run_cached_search", cached):
        result = await adapter.invoke({"query": "AI developments today"}, ctx)

    # Developments are no ask for the news: the general search, its old pages still dropped.
    assert cached.await_args.kwargs["news_range"] is None
    assert "Only 0 independently dated same-day result(s) were found" in result.content
    assert result.data is None


@pytest.mark.asyncio
async def test_web_search_adapter_does_not_expand_one_today_source_into_three_items(fake_redis):
    from app.gateways.web_search_gateway import WebSearchHit

    adapter = WebSearchAdapter(Settings(web_search_enabled=True, mock_llm_enabled=True))
    today = _today("America/Los_Angeles")
    one_hit = WebSearchHit(
        title="AI roundup",
        url="https://example.com/today",
        snippet=f"Updated {today}.",
    )
    cached = AsyncMock(return_value=([one_hit], ["q"]))
    ctx = tool_context(
        redis=fake_redis,
        user_query="What are the three most important AI developments today?",
        user_timezone="America/Los_Angeles",
    )

    with patch("app.modules.web_search.tool.run_cached_search", cached):
        result = await adapter.invoke({"query": "AI developments today"}, ctx)

    assert "Only 1 independently dated same-day result(s) were found" in result.content
    assert "split one source into multiple developments" in result.content
    assert result.data is None


@pytest.mark.asyncio
async def test_web_search_adapter_does_not_call_gateway_directly():
    """Regression: adapter must not bypass quota via web_search_gateway.search_web."""
    adapter = WebSearchAdapter(Settings(web_search_enabled=True, mock_llm_enabled=True))
    with (
        patch(
            "app.modules.web_search.tool.run_cached_search",
            AsyncMock(return_value=([], ["q"])),
        ),
        patch("app.gateways.web_search_gateway.search_web", AsyncMock()) as direct,
    ):
        result = await adapter.invoke({"query": "anything"}, tool_context())
    direct.assert_not_awaited()
    assert result.content.startswith("No results:")


@pytest.mark.asyncio
async def test_web_search_adapter_second_invoke_reuses_first_result(fake_redis):
    from app.gateways.web_search_gateway import WebSearchHit

    user = MagicMock()
    user.id = uuid4()
    adapter = WebSearchAdapter(Settings(web_search_enabled=True, mock_llm_enabled=True))
    hit = WebSearchHit(title="T", url="https://example.com", snippet="s")
    cached = AsyncMock(return_value=([hit], ["q"]))
    ctx = tool_context(user=user, redis=fake_redis)

    with patch("app.modules.web_search.tool.run_cached_search", cached):
        first = await adapter.invoke({"query": "latest news"}, ctx)
        second = await adapter.invoke({"query": "something else"}, ctx)

    cached.assert_awaited_once()
    assert second.content == first.content
    assert second.data == first.data


@pytest.mark.asyncio
async def test_web_search_adapter_searches_once_per_turn_not_per_process(fake_redis):
    """The once-per-turn result lives on the turn's context, so the next turn searches."""
    from app.gateways.web_search_gateway import WebSearchHit

    adapter = WebSearchAdapter(Settings(web_search_enabled=True, mock_llm_enabled=True))
    cached = AsyncMock(
        return_value=([WebSearchHit(title="T", url="https://e.com", snippet="")], [])
    )

    with patch("app.modules.web_search.tool.run_cached_search", cached):
        await adapter.invoke({"query": "latest news"}, tool_context(redis=fake_redis))
        await adapter.invoke({"query": "latest news"}, tool_context(redis=fake_redis))

    assert cached.await_count == 2


def test_mcp_registry_setup():
    from app.gateways.mcp.registry import clear

    clear()
    setup_mcp_adapters(Settings())
    assert get("web_search") is not None
    # Recall has no calendar integration, so the model is never offered one.
    assert get("calendar") is None
    clear()


def test_mcp_registry_registers_image_search_when_enabled():
    from app.gateways.mcp.registry import clear

    clear()
    setup_mcp_adapters(Settings(image_search_enabled=True))
    assert get("search_image") is not None
    clear()

    setup_mcp_adapters(Settings(image_search_enabled=False))
    assert get("search_image") is None
    clear()


def test_mcp_registry_sympy_absent_when_math_tools_disabled():
    """PR 5: math_tools_enabled=False must unregister the model-callable
    "sympy" MCP tool — without this gate, the model could still reach SymPy
    via the tool even when the operator disabled math_tools_enabled (which
    otherwise gates only the pre-stream build_math_augmentation path)."""
    from app.gateways.mcp.registry import clear

    clear()
    setup_mcp_adapters(Settings(math_tools_enabled=False))
    assert get("sympy") is None

    clear()
    setup_mcp_adapters(Settings(math_tools_enabled=True))
    assert get("sympy") is not None


def test_sympy_adapter_describe_does_not_advertise_physics() -> None:
    description = SympyAdapter(Settings()).describe().lower()
    assert "kinematics" not in description
    assert "projectile" not in description
    assert "f=ma" not in description
    assert "scalar-energy" not in description


@pytest.mark.asyncio
async def test_sympy_adapter_rejects_rce_payload_via_solve():
    """The model can call this tool directly — it must not be a second,
    unguarded path to the same eval() gadget the direct math_solve fix
    blocks (see test_math_service.py's parametrized RCE test)."""
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {
            "action": "solve",
            "lhs": "x.__class__.__bases__[0].__subclasses__()[400]('id')",
            "rhs": "0",
            "variables": ["x"],
        },
        tool_context(),
    )
    assert "Math error" in result.content


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action, expr, variable",
    [
        ("simplify", "x + x", "x"),
        ("diff", "x**2", "x"),
        ("integrate", "2*x", "x"),
        ("factor", "x**2 - 1", "x"),
        ("expand", "(x - 1)*(x + 1)", "x"),
    ],
)
async def test_sympy_adapter_dispatches_simplify_diff_integrate(action, expr, variable):
    """BUG FIX: schemas/tools.py declared "simplify"/"diff"/"integrate" as
    valid actions, but invoke() had no branch for them — a model call with
    one of these actions fell through to the free-text intent-extraction
    fallback instead of calling the already-implemented math_solve
    functions. factor/expand were advertised in describe() without handlers.

    Parity fix (math review #1): these now attach a canonical ```answer
    fence so validate_math_fences corrects the model's final answer to the
    verified SymPy value — same invariant _action_solve enforces for
    equation solves."""
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {"action": action, "expr": expr, "variable": variable}, tool_context()
    )
    assert "Result:" in result.content
    assert "```answer\n" not in result.content
    assert result.data is not None
    assert result.data["canonical_fence"]["type"] == "answer"
    assert result.data["canonical_fence"]["content"].strip()


@pytest.mark.asyncio
async def test_sympy_adapter_expr_op_definite_integrate_attaches_answer():
    """A definite integral gets the same canonical ```answer fence as an
    indefinite one (parity with the heuristic _verified_block_calculus)."""
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {"action": "integrate", "expr": "x**2", "variable": "x", "lower": "0", "upper": "1"},
        tool_context(),
    )
    assert "Result:" in result.content
    assert "```answer\n" not in result.content
    assert result.data is not None
    assert result.data["canonical_fence"]["type"] == "answer"
    # ∫₀¹ x² dx = 1/3
    assert "frac{1}{3}" in result.data["canonical_fence"]["content"]
    from app.modules.chat.tool_loop.results import ToolResults
    from app.modules.math.fence import validate_math_fences_worker

    collected = ToolResults()
    collected.merge(result, fence=None, answer=None)
    assert collected.verified_math() is None  # An unmatched call lends no plot.
    collected.merge(
        result, fence=result.data["canonical_fence"], answer=result.data["canonical_answer"]
    )
    checked = validate_math_fences_worker("The value is one third.", collected.verified_math())
    assert checked.count("```graph") == 1 and '"regions":[{' in checked


@pytest.mark.asyncio
async def test_sympy_adapter_expr_op_unclosed_integral_emits_honesty_note():
    """When SymPy can't find a closed form (hands back a literal Integral),
    the adapter must NOT attach a ```answer / canonical fence — the model
    must not be told to copy an unverified value as verified. Mirrors
    _verified_block_calculus's solved=False branch."""
    adapter = SympyAdapter(Settings())
    # x**x has no elementary antiderivative — SymPy leaves it as an unevaluated
    # Integral(...) rather than raising, so `solved` is False.
    result = await adapter.invoke(
        {"action": "integrate", "expr": "x**x", "variable": "x"}, tool_context()
    )
    assert "could not find a closed-form result" in result.content
    assert "Do NOT claim this as a verified answer" in result.content
    assert "```answer" not in result.content
    assert result.data is None


@pytest.mark.asyncio
async def test_sympy_adapter_dispatches_parity_actions():
    """BUG FIX (math audit): the MCP tool surface was smaller than the heuristic
    path — system/limit/series/newton had no structured action, so the model
    couldn't call them directly. They now route to the existing verified
    math_solve functions."""
    adapter = SympyAdapter(Settings())

    limit_res = await adapter.invoke(
        {"action": "limit", "expr": "sin(x)/x", "variable": "x", "point": "0"}, tool_context()
    )
    assert "Result:" in limit_res.content
    assert "```answer\n" not in limit_res.content
    assert limit_res.data is not None
    assert limit_res.data["canonical_fence"]["type"] == "answer"
    # lim_{x→0} sin(x)/x = 1
    assert limit_res.data["canonical_fence"]["content"].strip() == "1"

    series_res = await adapter.invoke(
        {"action": "series", "expr": "x", "variable": "x", "start": "1", "end": "10"},
        tool_context(),
    )
    assert "Result:" in series_res.content
    assert "```answer\n" not in series_res.content
    assert series_res.data is not None
    assert series_res.data["canonical_fence"]["type"] == "answer"
    # Σ_{1..10} x = 55
    assert series_res.data["canonical_fence"]["content"].strip() == "55"

    newton_res = await adapter.invoke(
        {"action": "newton", "expr": "x**2 - 2", "variable": "x", "guess": 1.0}, tool_context()
    )
    assert "converged=True" in newton_res.content
    assert "```answer\n" not in newton_res.content
    assert "1.41" in newton_res.content  # √2 ≈ 1.4142…
    assert newton_res.data is not None
    assert newton_res.data["canonical_fence"]["type"] == "answer"
    assert "1.41" in newton_res.data["canonical_fence"]["content"]

    system_res = await adapter.invoke(
        {
            "action": "system",
            "equations": [["x + y", "3"], ["x - y", "1"]],
            "variables": ["x", "y"],
        },
        tool_context(),
    )
    # x = 2, y = 1.
    assert "2" in system_res.content
    assert "1" in system_res.content


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("asked", "equations", "answer"),
    [
        ("solve x^2+y^2=1, x+y=5", [["x^2+y^2", "1"], ["x+y", "5"]], "no real solution"),
        ("the complex solutions of x^2+y^2=1, x+y=5", [["x^2+y^2", "1"], ["x+y", "5"]], "i"),
        # True at every n pi, not at 0 and pi alone.
        ("solve sin(x)=0, y=x", [["sin(x)", "0"], ["y", "x"]], None),
        # Any x where a = 0, and no real x where a < 0; x + y = a has its one solution always.
        ("solve ax=0, y=1", [["a*x", "0"], ["y", "1"]], None),
        # Roots in every row: each named as a letter, few solutions are left, and these are all.
        ("sqrt(x+y)=3, sqrt(x-y)=1", [["sqrt(x+y)", "3"], ["sqrt(x-y)", "1"]], "x = 5, y = 4"),
        (
            "sqrt(x+1)+y=5, sqrt(x+1)-y=1",
            [["sqrt(x+1)+y", "5"], ["sqrt(x+1)-y", "1"]],
            "x = 8, y = 2",
        ),
        ("sqrt((x+y)^2)=x+y, sqrt(x-y)=1", [["sqrt((x+y)^2)", "x+y"], ["sqrt(x-y)", "1"]], None),
        # -8 solves it too, and an odd root of a negative is real.
        ("x^(2/3)=4, y=x", [["x^(2/3)", "4"], ["y", "x"]], None),
        ("(x+y)^(2/3)=4, x=y", [["(x+y)^(2/3)", "4"], ["x", "y"]], None),
        ("x^(2/3)=4, 2x^(2/3)=8", [["x^(2/3)", "4"], ["2x^(2/3)+0y", "8"]], None),
        ("cbrt(x)+y=3, y=1", [["cbrt(x)+y", "3"], ["y", "1"]], "x = 8, y = 1"),
        # Each meets twice, and one was given. An unknown in an exponent alone, or a row undone
        # by a logarithm, has no second.
        ("y=2^x, y=x+1", [["y", "2^x"], ["y", "x+1"]], None),
        ("y=4^x, y=2x+1", [["y", "4^x"], ["y", "2x+1"]], None),
        ("y=e^x, y=x+2", [["y", "exp(x)"], ["y", "x+2"]], None),
        ("y=ln(x), y=x-2", [["y", "ln(x)"], ["y", "x-2"]], None),
        ("y=2^x, y=8", [["y", "2^x"], ["y", "8"]], "x = 3, y = 8"),
        ("2^(x+y)=32, x-y=1", [["2^(x+y)", "32"], ["x-y", "1"]], "x = 3, y = 2"),
        ("ln(x)+y=3, y=3", [["ln(x)+y", "3"], ["y", "3"]], "x = 1, y = 3"),
        # Complex solutions at every 2 pi n i, not at 0 alone.
        ("all complex solutions of e^x=1, y=x", [["exp(x)", "1"], ["y", "x"]], None),
        ("solve e^x=1, y=x", [["exp(x)", "1"], ["y", "x"]], "x = 0"),
        ("solve ax=0, x=1, y=1", [["a*x", "0"], ["x", "1"], ["y", "1"]], None),
        # Every x >= 0 with y = 2 too, not x = -1 alone.
        ("solve", [["(x+1)*sqrt(x^2)", "(x+1)*x"], ["y", "2"]], None),
        ("solve", [["sqrt(x)+sqrt(y)", "5"], ["sqrt(x)-sqrt(y)", "1"]], "x = 9, y = 4"),
        ("solve", [["sqrt(x+1)+y", "5"], ["x-y", "0"]], "x = 3"),
        ("solve x^2=a, y=1", [["x^2", "a"], ["y", "1"]], None),
        ("solve ax=ay, x=y", [["a*x", "a*y"], ["x", "y"]], None),
        ("solve x+y=a, x-y=4", [["x+y", "a"], ["x-y", "4"]], "a"),
    ],
)
async def test_sympy_adapter_system_answers_what_was_asked(asked, equations, answer):
    ctx = replace(tool_context(), user_query=asked)
    result = await SympyAdapter(Settings()).invoke(
        {"action": "system", "equations": equations, "variables": ["x", "y"]}, ctx
    )
    if answer is None:
        assert result.data is None
        return
    assert result.data is not None
    card = result.data["canonical_answer"]
    assert answer in card and ("x = " in card) == (answer != "no real solution")


@pytest.mark.asyncio
async def test_sympy_adapter_dsolve_and_second_diff():
    adapter = SympyAdapter(Settings())
    ode = await adapter.invoke(
        {"action": "dsolve", "expr": "dy/dx = y", "variable": "x"}, tool_context()
    )
    assert ode.data is not None
    assert ode.data["canonical_fence"]["type"] == "answer"
    low = ode.data["canonical_fence"]["content"].lower()
    assert "e" in low or "exp" in low or "c" in low

    d2 = await adapter.invoke(
        {"action": "diff", "expr": "x**4 - 3*x**2", "variable": "x", "order": 2}, tool_context()
    )
    assert d2.data is not None
    content = d2.data["canonical_fence"]["content"]
    assert "x^{3}" not in content
    assert "2 x^{2}" in content or "12" in content


@pytest.mark.asyncio
async def test_sympy_adapter_simplify_times_out_instead_of_blocking(
    thread_sympy_executor: None,
):
    """Uses the in-process thread executor so the local ``_hang`` closure is
    callable (closures aren't picklable across a subprocess boundary). The
    production ProcessPoolSympyExecutor's hard-kill-on-timeout is exercised
    separately in test_sympy_executor.py."""
    settings = Settings(stem_solve_timeout_seconds=0.05)
    adapter = SympyAdapter(settings)

    def _hang(expr, variable):
        import time

        time.sleep(1)
        raise AssertionError("should have been cancelled by the timeout")

    with patch("app.modules.math.sympy_tool.math_solve.simplify_expression", side_effect=_hang):
        result = await asyncio.wait_for(
            adapter.invoke(
                {"action": "simplify", "expr": "x + x", "variable": "x"}, tool_context()
            ),
            timeout=5,
        )
    assert "timed out" in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_a_broken_pool_could_not_compute(
    monkeypatch: pytest.MonkeyPatch,
    thread_sympy_executor: None,
):
    from concurrent.futures.process import BrokenProcessPool

    async def boom(*_args: object, **_kwargs: object) -> None:
        raise BrokenProcessPool("killed by sibling timeout")

    monkeypatch.setattr("app.core.sympy_executor.run_sympy", boom)
    adapter = SympyAdapter(Settings(stem_solve_timeout_seconds=5))
    result = await adapter.invoke(
        {"action": "simplify", "expr": "x + x", "variable": "x"}, tool_context()
    )
    # Each slot is a pool of one: a broken pool is this input's worker dying, no timeout to
    # wait out and send again.
    assert result.content == "Math error: SymPy could not compute this."


@pytest.mark.asyncio
async def test_sympy_adapter_a_step_that_raises_could_not_compute(
    thread_sympy_executor: None,
):
    """A required step that raises in the pool is "could not compute", never "timed out"."""
    adapter = SympyAdapter(Settings(stem_solve_timeout_seconds=5))
    broken = RuntimeError("simplify bug")
    with patch("app.modules.math.sympy_tool.math_solve.simplify_expression", side_effect=broken):
        result = await adapter.invoke(
            {"action": "simplify", "expr": "x + x", "variable": "x"}, tool_context()
        )
    assert result.content == "Math error: SymPy could not compute this."


@pytest.mark.asyncio
async def test_sympy_adapter_an_optional_step_that_raises_keeps_the_answer(
    thread_sympy_executor: None,
):
    """The number line beside an inequality's answer is a step the call can do without: when
    it raises, the verified answer still comes back."""
    adapter = SympyAdapter(Settings(stem_solve_timeout_seconds=5))
    broken = RuntimeError("number line bug")
    with patch(
        "app.modules.math.sympy_tool.math_solve.number_line_spec_from_expr", side_effect=broken
    ):
        result = await adapter.invoke(
            {"action": "inequality", "lhs": "2*x + 1", "rhs": "5", "comparator": ">"},
            tool_context(),
        )
    assert "Verified result" in result.content
    assert result.data is not None and result.data.get("canonical_answer")


@pytest.mark.asyncio
async def test_sympy_adapter_reports_a_declined_value_as_its_reason(
    thread_sympy_executor: None,
):
    """A decline is not a timeout: the model is told the reason, not "timed out"."""
    from app.services.solving import SolveServiceError

    adapter = SympyAdapter(Settings(stem_solve_timeout_seconds=5))
    declined = SolveServiceError("could not verify: an odd root kept no real value")
    with patch("app.modules.math.sympy_tool.math_solve.simplify_expression", side_effect=declined):
        result = await adapter.invoke(
            {"action": "simplify", "expr": "x + x", "variable": "x"}, tool_context()
        )
    assert result.content == "Math error: could not verify: an odd root kept no real value"


@pytest.mark.asyncio
async def test_sympy_adapter_says_a_step_that_found_nothing(
    monkeypatch: pytest.MonkeyPatch,
    thread_sympy_executor: None,
):
    """A step that returned nothing is said as that, never as a timeout."""
    monkeypatch.setattr("app.modules.math.ode.solve_ode", lambda *_args: None)
    result = await SympyAdapter(Settings(stem_solve_timeout_seconds=5)).invoke(
        {"action": "dsolve", "expr": "y' = y"}, tool_context()
    )
    assert result.content == "Math error: SymPy found no result for this input."


@pytest.mark.asyncio
async def test_sympy_adapter_solve_times_out_instead_of_blocking(
    monkeypatch: pytest.MonkeyPatch,
    thread_sympy_executor: None,
):
    """BUG FIX (was silent): this adapter used to call math_solve directly,
    synchronously, with no timeout — unlike every chat-path caller. A hung
    expression must now time out instead of blocking the worker forever.

    Uses the in-process thread executor so the local ``_hang`` closure is
    callable (closures aren't picklable across a subprocess boundary)."""
    settings = Settings(stem_solve_timeout_seconds=0.05)
    adapter = SympyAdapter(settings)

    def _hang(data):
        import time

        time.sleep(1)
        raise AssertionError("should have been cancelled by the timeout")

    with patch("app.modules.math.sympy_tool.math_solve.solve_equation", side_effect=_hang):
        result = await asyncio.wait_for(
            adapter.invoke(
                {"action": "solve", "lhs": "x", "rhs": "0", "variables": ["x"]}, tool_context()
            ),
            timeout=5,
        )
    assert "timed out" in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_rectangle_includes_canonical_fence():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {"action": "rectangle", "width": 8, "height": 5, "unit": "cm"}, tool_context()
    )
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["type"] == "rectangle"
    assert fence["width"] == 8.0
    assert fence["height"] == 5.0
    assert "```geometry\n" not in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_integrate_definite():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {"action": "integrate", "expr": "x**2", "variable": "x", "lower": "0", "upper": "1"},
        tool_context(),
    )
    assert "Result:" in result.content
    assert "```answer\n" not in result.content
    assert result.data is not None
    assert result.data["canonical_fence"]["type"] == "answer"
    assert "frac{1}{3}" in result.data["canonical_fence"]["content"]


@pytest.mark.asyncio
async def test_sympy_adapter_square_includes_canonical_fence():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke({"action": "square", "side": 5, "unit": "cm"}, tool_context())
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["type"] == "square"
    assert fence["side"] == 5.0
    assert "```geometry\n" not in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_circle_includes_canonical_fence():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke({"action": "circle", "radius": 3, "unit": "cm"}, tool_context())
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["type"] == "circle"
    assert fence["radius"] == 3.0
    assert "```geometry\n" not in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_graph_includes_canonical_fence():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {"action": "graph", "expr": "x**2", "x_min": -2, "x_max": 2}, tool_context()
    )
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["type"] == "function"
    # SymPy's reading, in the grammar the phone resamples (graph_expr_text).
    assert fence["expr"] == "x^2"
    assert len(fence["points"]) >= 2
    assert "```graph\n" not in result.content


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "args, x_range, explicit",
    [
        # "Weeks 0 to 12": a 0 is a bound, not a missing one (it was read as -10).
        ({"x_min": 0, "x_max": 12}, (0.0, 12.0), True),
        ({"x_min": -3, "x_max": 3}, (-3.0, 3.0), True),
        ({}, (-10.0, 10.0), False),
    ],
)
async def test_sympy_graph_keeps_the_range_the_call_names(args, x_range, explicit):
    """The textbook's y = 2x + 1 for x from -3 to 3 (2026-11-13): the tool's graph opened on
    the school window, cutting the line off, as its range was not marked the learner's."""
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke({"action": "graph", "expr": "144 - 4*x", **args}, tool_context())
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert (fence["x_min"], fence["x_max"]) == x_range
    assert fence["domain_explicit"] is explicit


@pytest.mark.asyncio
async def test_sympy_graph_without_an_expression_does_not_sample_a_parabola():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke({"action": "graph"}, tool_context())
    assert result.data is None
    assert "x**2" not in result.content
    assert "expression" in result.content.lower()


@pytest.mark.asyncio
async def test_sympy_adapter_solve_includes_canonical_fence():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {"action": "solve", "lhs": "x**2 - 1", "rhs": "0", "variables": ["x"]}, tool_context()
    )
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["type"] == "answer"
    assert fence["content"]
    assert "```answer\n" not in result.content
    assert "x" in fence["content"] or "1" in fence["content"]


@pytest.mark.asyncio
async def test_sympy_adapter_system_includes_canonical_fence():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {
            "action": "system",
            "equations": [["x + y", "3"], ["x - y", "1"]],
            "variables": ["x", "y"],
        },
        tool_context(),
    )
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["type"] == "answer"
    assert "x" in fence["content"] and "y" in fence["content"]
    assert "```answer\n" not in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_inequality_includes_canonical_fence():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {
            "action": "inequality",
            "lhs": "x**2 - 1",
            "rhs": "0",
            "comparator": ">",
            "variables": ["x"],
        },
        tool_context(),
    )
    assert result.data is not None
    # BUG FIX: the MCP inequality path used to attach only an ```answer
    # canonical fence and no graph, so the solution set was never rendered
    # as an SVG. Now a one-variable inequality attaches the verified
    # number_line graph fence as canonical (the answer still ships in the
    # content text).
    fence = result.data["canonical_fence"]
    assert fence["type"] == "number_line"
    assert result.data.get("canonical_answer")
    assert "```answer\n" not in result.content
    assert "```graph\n" not in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_inequality_rejects_bad_comparator():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {"action": "inequality", "lhs": "x", "rhs": "0", "comparator": "!="}, tool_context()
    )
    assert "comparator" in result.content.lower()
    assert result.data is None


@pytest.mark.asyncio
async def test_sympy_adapter_graph_pair_via_expr2():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke(
        {
            "action": "graph",
            "expr": "x**2",
            "expr2": "2*x",
            "x_min": -2,
            "x_max": 2,
        },
        tool_context(),
    )
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["expr"] == "x^2"
    assert fence["expr2"] == "2x"
    assert fence["points2"] is not None
    assert len(fence["points2"]) >= 2
    assert fence["label2"]
    assert "```graph\n" not in result.content


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "call",
    [
        {"expr": "x**2"},
        {"expr": "x**2", "expr2": "2*x"},
        {"expr": "x**2 + y**2 = 1"},
        {"expr": "x > 3"},
    ],
)
async def test_sympy_adapter_graph_is_one_pool_job(monkeypatch, call):
    """A graph call was up to four pool round trips, two of them discarded when a second
    curve was asked (audit 2026-11-25): it is one, whatever it draws."""
    from app.core import sympy_executor

    real = sympy_executor.run_sympy
    jobs = []

    async def counting(fn, *args, **kwargs):
        jobs.append(fn)
        return await real(fn, *args, **kwargs)

    monkeypatch.setattr(sympy_executor, "run_sympy", counting)
    result = await SympyAdapter(Settings()).invoke({"action": "graph", **call}, tool_context())
    assert result.data is not None
    assert len(jobs) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "call, said",
    [
        ({"expr": "x + " * 70 + "1"}, "at most 256 characters"),
        ({"expr": "x**2", "expr2": "2*x", "variable2": "abcdefghij"}, "at most 8 characters"),
    ],
)
async def test_sympy_graph_input_the_schema_refuses_says_why(call, said):
    """A call past the schema's limits is told so, not "timed out" (it would retry it)."""
    result = await SympyAdapter(Settings()).invoke({"action": "graph", **call}, tool_context())
    assert result.data is None
    assert result.content.startswith("Math error:") and said in result.content
    assert "timed out" not in result.content


@pytest.mark.asyncio
async def test_sympy_graph_failure_is_logged_as_a_warning(monkeypatch, caplog):
    """A sample that raises in the pool worker, which logs nowhere, is logged by the API
    process at warning with its traceback, as it was before the call became one job."""
    import logging

    def broken(_data):
        raise RuntimeError("sampler bug")

    monkeypatch.setattr("app.modules.math.solve.graph.sample_function", broken)
    with caplog.at_level(logging.WARNING, logger="app.modules.math.sympy_tool"):
        result = await SympyAdapter(Settings()).invoke(
            {"action": "graph", "expr": "x**2"}, tool_context()
        )
    # A step that raised is no timeout: told "timed out", the model sends it again.
    assert result.content == "Math error: SymPy could not compute this."
    warned = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("RuntimeError: sampler bug" in r.getMessage() for r in warned)


@pytest.mark.asyncio
async def test_sympy_adapter_graph_ellipse_relation():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke({"action": "graph", "expr": "x**2 + y**2 = 1"}, tool_context())
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["points"][0] == fence["points"][-1]
    assert len(fence["points"]) >= 16
    assert "```graph\n" not in result.content


@pytest.mark.asyncio
async def test_sympy_adapter_graph_number_line_runs_off_loop():
    adapter = SympyAdapter(Settings())
    result = await adapter.invoke({"action": "graph", "expr": "x > 3"}, tool_context())
    assert result.data is not None
    fence = result.data["canonical_fence"]
    assert fence["type"] == "number_line"
    assert "```graph\n" not in result.content
