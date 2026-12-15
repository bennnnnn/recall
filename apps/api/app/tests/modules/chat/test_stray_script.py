"""Chinese (and Burmese) letters the turn has no use for are cut from a reply's prose."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chat.finalize.finalize_contracts import STOPPED_REPLY_PASSES
from app.modules.chat.stray_script import cut_script, cut_stray_scripts
from app.modules.turn_reading.script_names import StrayScriptName, names_script_language

_TAIL = " Keep the receipt, and tell your bank the same week you move house."


@pytest.mark.parametrize(
    "reply, cut",
    [
        # The leak the owner saw (2026-12-13): the word glued on, a slash after it.
        (
            "Update it when your address or地址/zip changes.",
            "Update it when your address or zip changes.",
        ),
        ("Make sure the zip/地址 matches.", "Make sure the zip matches."),
        ("Write the street/地址/postcode.", "Write the street/postcode."),
        (
            "Your mailing address (地址) is where letters go.",
            "Your mailing address is where letters go.",
        ),
        (
            "Your mailing address（地址）is where letters go.",
            "Your mailing address is where letters go.",
        ),
        ("**Address 地址**: where you live.", "**Address**: where you live."),
        ("You should rest地址, then try again.", "You should rest, then try again."),
        ("Open the setting 地址。Then restart.", "Open the setting. Then restart."),
        ("Words 地址 邮编 between.", "Words between."),
        ("Ends on a leak 地址", "Ends on a leak"),
        ("Ends on a leak 地址。", "Ends on a leak."),
    ],
)
def test_a_stray_run_is_cut_and_the_sentence_reads_on(reply: str, cut: str) -> None:
    assert cut_script(reply + _TAIL, "han") == cut + _TAIL


@pytest.mark.parametrize(
    "reply, cut",
    [
        (
            "- 地址: your street and number\n- Zip: the postal code",
            "- your street and number\n- Zip: the postal code",
        ),
        ("1. Item one\n2. **地址**\n3. Item three", "1. Item one\n3. Item three"),
        ("## 地址\nThe text under the heading.", "The text under the heading."),
        ("  - 地址 nested item\n", "  - nested item\n"),
    ],
)
def test_a_line_keeps_its_marker_or_goes_when_nothing_is_left(reply: str, cut: str) -> None:
    assert cut_script(reply + _TAIL, "han") == cut + _TAIL


@pytest.mark.parametrize(
    "reply",
    [
        "```python\nprint('地址')\n```\nThat prints the word to your console.",
        "Use `地址` as the dictionary key in the request body.",
        "See https://zh.wikipedia.org/wiki/地址 for the article.",
        "The [article](https://zh.wikipedia.org/wiki/地址) explains it.",
        '```chart\n{"labels": ["地址", "Zip"], "values": [1, 2]}\n```',
    ],
)
def test_code_links_and_fences_keep_every_character(reply: str) -> None:
    assert cut_script(reply + _TAIL, "han") == reply + _TAIL


@pytest.mark.parametrize(
    "reply",
    [
        # Japanese: kanji beside kana is Japanese text, never a stray.
        "東京 means Tokyo in Japanese: とうきょう." + _TAIL,
        # Korean beside its hanja.
        "학교 (學校) means school." + _TAIL,
        # A reply written in Chinese is no stray of a few letters.
        "你好！我是你的学习助手。今天想学什么？我们可以一起复习数学。",
        "No characters at all here." + _TAIL,
    ],
)
def test_a_reply_that_is_no_stray_is_left_whole(reply: str) -> None:
    assert cut_script(reply, "han") == reply


def test_burmese_letters_in_an_amharic_reply_are_cut() -> None:
    reply = "ሰላም ነው ዛሬ ጥሩ ቀን ነው ለመማር ዝግጁ ነህ ወይ? ဘယ်လို ደህና ነህ"
    assert cut_script(reply, "myanmar") == "ሰላም ነው ዛሬ ጥሩ ቀን ነው ለመማር ዝግጁ ነህ ወይ? ደህና ነህ"


def _state(
    reply: str,
    line: str,
    *,
    history: tuple[tuple[str, str], ...] = (),
    prompt: list[dict[str, Any]] | None = None,
    server_text: bool = False,
    redone: str | None = None,
) -> Any:
    """``redone``: the id of the history row a regenerate redoes (each row's id is its index)."""
    ctx = SimpleNamespace(
        user_message_content=line,
        stored_user_message=line,
        recent_messages=[
            SimpleNamespace(id=str(index), role=role, content=text)
            for index, (role, text) in enumerate(history)
        ],
        regenerate_backup=SimpleNamespace(message_id=redone) if redone is not None else None,
        prompt_messages=prompt
        if prompt is not None
        else [
            {"role": "system", "content": "You are Raylem."},
            *(
                {"role": role, "content": text}
                for index, (role, text) in enumerate(history)
                if str(index) != redone
            ),
            {"role": "user", "content": line},
        ],
    )
    return SimpleNamespace(text=reply, ctx=ctx, server_text=server_text)


_LEAK = "Update it when your address or地址/zip changes." + _TAIL
_CUT = "Update it when your address or zip changes." + _TAIL


def test_a_turn_with_no_use_for_chinese_loses_the_leak() -> None:
    assert cut_stray_scripts(_state(_LEAK, "when do I update my bank address?")) == _CUT


@pytest.mark.parametrize(
    "line",
    [
        "How do you say address in Mandarin?",
        "how do I write my name in Chinese",
        "¿Cómo se dice dirección en chino?",
        "Comment dit-on adresse en chinois ?",
        "Como se diz endereço em mandarim?",
        "Как будет адрес по-китайски?",
        "Çince adres nasıl denir?",
        "चीनी में पता कैसे कहते हैं?",
        "በቻይንኛ አድራሻ እንዴት ይባላል?",
        "what's the kanji for address",
        "what does 地址 mean?",
    ],
)
def test_a_turn_about_chinese_keeps_it(line: str) -> None:
    assert cut_stray_scripts(_state(_LEAK, line)) == _LEAK


def test_chinese_the_chat_already_holds_is_kept() -> None:
    history = (("user", "teach me some Mandarin"), ("assistant", "**你好** (nǐ hǎo) means hello."))
    assert cut_stray_scripts(_state(_LEAK, "and how do I say address?", history=history)) == _LEAK


def test_chinese_in_the_prompt_is_kept() -> None:
    prompt = [
        {"role": "system", "content": "Saved: the user's Chinese name is 李明."},
        {"role": "user", "content": "write my name on a card"},
    ]
    assert cut_stray_scripts(_state(_LEAK, "write my name on a card", prompt=prompt)) == _LEAK


def test_a_photo_turn_keeps_it() -> None:
    prompt = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "what does this sign say?"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
            ],
        }
    ]
    assert cut_stray_scripts(_state(_LEAK, "what does this sign say?", prompt=prompt)) == _LEAK


def test_a_server_reply_is_left_alone() -> None:
    assert cut_stray_scripts(_state(_LEAK, "hi", server_text=True)) == _LEAK


@pytest.mark.parametrize(
    "line",
    [
        "my chin hurts after the dentist",
        "Çini sanatı hakkında bilgi ver",
        "Bu çinko mu?",
        "the whale's song, кита песня",
        "mandar un correo a mi jefe",
    ],
)
def test_a_word_that_only_looks_like_a_name_names_nothing(line: str) -> None:
    assert not names_script_language(line, "han")


def test_burmese_names_its_language() -> None:
    assert names_script_language("ሰላም በበርማ ቋንቋ እንዴት ይባላል?", "myanmar")
    assert names_script_language("translate this to Burmese", "myanmar")
    assert not names_script_language("translate this to Burmese", "han")


# Review of #3064, round 1.


def test_the_share_is_read_from_the_prose_never_a_code_block() -> None:
    code = "\n".join(f"def step_{n}(value):\n    return value + {n}" for n in range(15))
    reply = f"这是一个函数列表。每个函数都加一个数。\n\n```python\n{code}\n```\n\n你可以按顺序调用它们。"
    assert cut_script(reply, "han") == reply


@pytest.mark.parametrize(
    "reply, cut",
    [
        ("- **地址**: your street and number", "- your street and number"),
        ("## **地址**: Addresses", "## Addresses"),
        ("**地址**: your street and number", "your street and number"),
    ],
)
def test_a_wrapped_run_opening_a_line_keeps_its_marker(reply: str, cut: str) -> None:
    assert cut_script(reply + _TAIL, "han") == cut + _TAIL


@pytest.mark.parametrize(
    "reply, cut",
    [
        ("Visit 地址 https://example.com today.", "Visit https://example.com today."),
        ("Run 地址 `npm i` now.", "Run `npm i` now."),
        ("See [地址](http://x.com) for more.", "See [地址](http://x.com) for more."),
        ("Text _地址_ more words.", "Text more words."),
        ("Write a (地址, zip) pair.", "Write a (zip) pair."),
        ("ሰላም ዛሬ ጥሩ ቀን ነው ဘယ်လို። ደህና", "ሰላም ዛሬ ጥሩ ቀን ነው። ደህና"),
        ("यह शब्द नया है 地址। अगला", "यह शब्द नया है। अगला"),
    ],
)
def test_what_follows_a_cut_reads_on(reply: str, cut: str) -> None:
    name: StrayScriptName = "myanmar" if "ሰላም" in reply else "han"
    assert cut_script(reply + _TAIL, name) == cut + _TAIL


@pytest.mark.parametrize(
    "line",
    ["Çincede merhaba nasıl denir?", "Bunu Çinceye çevir", "Çinliler ne yer?", "ÇİNCE ÖĞRENİYORUM"],
)
def test_a_turkish_line_naming_chinese_in_any_form_keeps_it(line: str) -> None:
    assert names_script_language(line, "han")
    assert cut_stray_scripts(_state(_LEAK, line)) == _LEAK


def test_a_language_an_earlier_line_named_keeps_it() -> None:
    history = (
        ("user", "How do you say thank you in Mandarin?"),
        ("assistant", "It's xièxie."),
    )
    assert (
        cut_stray_scripts(_state(_LEAK, "can you show me how it's written?", history=history))
        == _LEAK
    )


def test_an_earlier_photo_put_back_keeps_it() -> None:
    prompt: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "what's on this sign?"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
            ],
        },
        {"role": "assistant", "content": "A shop sign."},
        {"role": "user", "content": "and the small line under it?"},
    ]
    assert cut_stray_scripts(_state(_LEAK, "and the small line under it?", prompt=prompt)) == _LEAK


# Review of #3064, round 2.


def test_a_regenerate_reads_no_leak_from_the_reply_it_redoes() -> None:
    history = (("user", "when do I update my address?"), ("assistant", _LEAK))
    state = _state(_LEAK, "when do I update my address?", history=history, redone="1")
    assert cut_stray_scripts(state) == _CUT
    # The same row kept (no regenerate): the chat holds Chinese, so it stays.
    assert cut_stray_scripts(_state(_LEAK, "and my bank?", history=history)) == _LEAK


def test_a_stopped_reply_runs_the_cut() -> None:
    assert "stray_scripts" in STOPPED_REPLY_PASSES


@pytest.mark.parametrize(
    "reply",
    [
        "Run this:\n\n    print('地址')\n\nThat prints the word.",
        "Use ``d['地址']`` as the key in the request body.",
        'See [地址](http://x.com "the title") for more.',
    ],
)
def test_indented_code_double_backticks_and_titled_links_keep_it(reply: str) -> None:
    assert cut_script(reply + _TAIL, "han") == reply + _TAIL


@pytest.mark.parametrize(
    "line",
    [
        "How do I say thank you in Taiwanese?",
        "How do I say thank you in Hokkien?",
        "And in Hakka or Teochew?",
        "teach me a Hong Kong phrase for the market",
        "What should I write on a Lunar New Year card for grandma?",
        "how do I start Chinese calligraphy at home",
        "what's the character for 'water'?",
        "show me the stroke order for that",
        "¿Cómo se escribe agua en caracteres?",
        "Comment écrire eau en caractères ?",
        "Tayvanca teşekkürler nasıl denir?",
        "चीन की राजधानी क्या है?",
        "चीनी भाषा में नमस्ते कैसे कहते हैं?",
        "Как это сказать на путунхуа?",
    ],
)
def test_a_variety_place_festival_or_writing_word_keeps_it(line: str) -> None:
    assert names_script_language(line, "han")


@pytest.mark.parametrize(
    "line",
    [
        "चाय में कितनी चीनी डालूं?",
        "I bought mandarinas today",
        "Я поел с мандарином",
        "my chinos are torn",
        "meus chinelos sumiram",
        "we use the fine china plates on Sundays",
        "the characters in a story I'm writing",
        "good characters for my novel",
    ],
)
def test_an_everyday_word_names_no_language(line: str) -> None:
    assert not names_script_language(line, "han")
