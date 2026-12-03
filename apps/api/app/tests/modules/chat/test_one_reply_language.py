"""A reply stays in one language, and words for other readers stay in theirs.

From the 590-turn live test (2026-12-03): "do benzylic next but short" got one English
sentence, then Chinese (aisha#80); "can you explain that to her in spanish so i can just
forward it" translated the English lines meant for the neighbours' card (daniel#157). The rule
is the reply-language line of the first system message, which every turn carries.
"""

from __future__ import annotations

import pytest

from app.services.text.locale import REPLY_LANGUAGE_ORDER, locale_system_hint
from app.tests.modules.chat.test_prompt_cache_layout import _real_prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "history"),
    [
        (
            "ok that actually makes sense. do benzylic next but short",
            (
                ("user", "why are tertiary carbocations more stable than primary?"),
                ("assistant", "Hyperconjugation: more alkyl groups share the positive charge."),
            ),
        ),
        (
            "can you explain that to her in spanish so i can just forward it",
            (
                (
                    "user",
                    "my mother in law wants to know how to say merry christmas and happy new "
                    "year to our neighbors in english, she wants to write it on a card",
                ),
                ("assistant", "**Merry Christmas and a Happy New Year to our neighbors!**"),
            ),
        ),
    ],
)
async def test_the_failing_turns_carry_the_one_language_rule(
    text: str, history: tuple[tuple[str, str], ...]
) -> None:
    messages = await _real_prompt(text, history)
    assert messages[0]["content"].endswith(locale_system_hint("en"))
    # The sentence this change adds, so the test fails without it.
    assert "never switching partway" in REPLY_LANGUAGE_ORDER  # safety phrase
    assert "stay in that language" in REPLY_LANGUAGE_ORDER  # safety phrase
