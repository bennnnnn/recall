"""A reply's whitespace-only opening is held, never dropped, once real text follows."""

import pytest

from app.gateways import litellm_gateway


@pytest.mark.parametrize(
    "tokens, streamed, started",
    [
        (["", "Hi"], [[], ["", "Hi"]], True),
        (["\n", " ", "A", "b"], [[], [], ["\n", " ", "A"], ["b"]], True),
        (["Hi", " ", "there"], [["Hi"], [" "], ["there"]], True),
        (["  "], [[]], False),
        (["\n", "\t", " "], [[], [], []], False),
    ],
)
def test_blank_lead_releases_the_held_opening_with_the_first_text(
    tokens: list[str], streamed: list[list[str]], started: bool
) -> None:
    lead = litellm_gateway._BlankLead()
    assert [lead.release(token) for token in tokens] == streamed
    assert lead.started is started
