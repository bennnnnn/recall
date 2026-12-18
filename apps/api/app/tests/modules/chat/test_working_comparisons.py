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


def test_an_average_speed_card_cannot_overwrite_the_final_speed() -> None:
    work = _WORK.replace("v_1 = 3", "u = 10").replace("$v_2 = 0" + r"\,\mathrm{m/s}$", "")
    work = (
        work.replace("common velocity after impact", "average speed")
        .replace("$v = 6/3$", "$v_f = 10 + 10 = 20$\n$v = (10+20)/2$")
        .replace(r"2\,\mathrm", r"15\,\mathrm")
    )
    claim = "The final speed is twice the initial speed."
    assert checked_comparison(work + claim) == work + claim
    final = work.replace("average speed", "final speed") + claim
    assert checked_comparison(final) == final.replace("twice the initial speed", "15 m/s")


@pytest.mark.parametrize("number", ["12.50", "2000000"])
def test_comparison_preserves_the_digits_from_the_answer_card(number: str) -> None:
    work = _WORK.replace("6/3", f"{number} * 1").replace(r"2\,", number + r"\,")
    checked = checked_comparison(work + _CLAIM)
    assert checked == work + _CLAIM.replace("half the original speed", f"{number} m/s")
