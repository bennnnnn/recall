"""The memory audit's fixes (2026-12-11): self-recall says what it left out, and the word
fallback reads every script."""

from app.modules.memory.lexical import overlap, terms
from app.modules.memory.models import Memory
from app.modules.memory.selection import LEFT_OUT_NOTE, format_memory_block


def _fact(index: int) -> Memory:
    return Memory(
        text=f"User fact number {index} about something they said once",
        type="fact",
        topic="notes",
        sensitivity="normal",
        status="active",
        importance=0.5,
    )


def test_self_recall_says_how_many_facts_did_not_fit() -> None:
    facts = [_fact(index) for index in range(40)]
    block = format_memory_block(facts, max_chars=600, say_left_out=True)
    shown = block.count("User fact number")
    assert block.endswith(LEFT_OUT_NOTE.format(count=40 - shown))
    # The usual blocks say nothing, and a store that fits says nothing either.
    note = LEFT_OUT_NOTE.split("{count}")[1]
    assert note not in format_memory_block(facts, max_chars=600)
    assert note not in format_memory_block(facts[:2], max_chars=6000, say_left_out=True)


def test_words_in_any_script_are_matched() -> None:
    assert {"ቡና", "café"} <= terms("ቡና እወዳለሁ። I love café au lait")
    assert overlap(terms("ቡና የት ልጠጣ?"), "User loves ቡና in the morning") == 1
    assert terms("how should I structure auth") == {"structure", "auth"}
    # Review of #3012: marks stay in a word, a Latin word ends where another script starts,
    # and an alphabet's short words are no terms.
    assert "क्रिकेट" in terms("मुझे क्रिकेट पसंद है")
    assert "react" in terms("React를 배우고 있어요")
    assert "python" in terms("我想学Python")
    assert terms("Как мне настроить почту?") == {"настроить", "почту"}
    # Vietnamese letters are Latin, whole; Chinese and Japanese are read in character pairs.
    assert {"tiếng", "nhật"} <= terms("Tôi muốn học tiếng Nhật")
    assert overlap(terms("我想学数学"), "User studies 数学") == 1
