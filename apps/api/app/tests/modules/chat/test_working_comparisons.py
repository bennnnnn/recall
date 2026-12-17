"""The closing explanation must agree with the quantities in the final worked reply."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.working_comparisons import checked_comparison

_WORK = r"""**Given**
$v_1 = 3\,\mathrm{m/s}$
$v_2 = 0\,\mathrm{m/s}$

**Required**
$v$ (common velocity after impact)

**Solution**
$v = 6/3$
$v = 2\,\mathrm{m/s}$

**Answer**

```answer
verified: false
$2\,\mathrm{m/s}$ (right)
```

"""
_CLAIM = "The carts drift right together at half the original speed; the coupling absorbs energy."


def test_closing_speed_is_held_to_the_shared_velocity() -> None:
    reply = _WORK + _CLAIM
    checked = checked_comparison(reply)
    assert checked == reply.replace("half the original speed", "2 m/s")
    assert checked_comparison(checked) == checked


@pytest.mark.parametrize(
    "reply",
    [
        _WORK.replace("3\\,", "4\\,") + _CLAIM,
        _WORK.replace("0\\,", "1\\,") + _CLAIM,
        _WORK.replace("common velocity", "average velocity") + _CLAIM,
        _WORK.replace("m/s", "kg") + _CLAIM,
        _WORK + "If the carts drift right together at half the original speed, what changes?",
        _WORK + _CLAIM.replace("speed;", "speed, assuming equal masses;"),
        _WORK + "```text\n" + _CLAIM + "\n```",
    ],
)
def test_consistent_and_ambiguous_comparisons_stand(reply: str) -> None:
    assert checked_comparison(reply) == reply
