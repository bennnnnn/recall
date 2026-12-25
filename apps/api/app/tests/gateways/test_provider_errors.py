"""A provider's error is logged by its codes, never by the words it may repeat."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.gateways.provider_errors import error_codes


@pytest.mark.parametrize(
    "body, codes",
    [
        (
            {
                "error": {
                    "message": "Prompt 'my ex Sara' was flagged",
                    "type": "invalid_request_error",
                    "param": "session.audio.input",
                    "code": "moderation_blocked",
                }
            },
            "code=moderation_blocked type=invalid_request_error param=session.audio.input",
        ),
        (
            {
                "error": {
                    "code": 400,
                    "message": "no",
                    "metadata": {"provider_name": "Azure", "raw": "Sara"},
                }
            },
            "code=400 provider_name=Azure",
        ),
        (
            {"error": {"code": 400, "metadata": {"provider_name": "Google AI Studio"}}},
            "code=400 provider_name=Google AI Studio",
        ),
        ({"error": {"metadata": {"provider_name": "we refused to read this about Sara"}}}, "none"),
        # A sentence where a code belongs is no code.
        ({"error": {"code": "the prompt about Sara was refused"}}, "none"),
        ({"error": "Sara"}, "none"),
        (["Sara"], "none"),
    ],
)
def test_only_codes_are_kept(body: Any, codes: str) -> None:
    assert error_codes(httpx.Response(400, json=body)) == codes


def test_a_body_that_is_no_json_says_none() -> None:
    assert error_codes(httpx.Response(502, text="<html>Sara</html>")) == "none"
