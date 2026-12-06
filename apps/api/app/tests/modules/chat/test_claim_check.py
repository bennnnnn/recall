"""On a searched turn a claim the sources never made is cut before the reply saves.

A study chat (2026-10-26) had a reply say a broker "has been reinstated and is fully
operational, so you can use them safely" under sources that said nothing of the kind, and a
fee table with a "CSTA levy" no source named. The model is stubbed here; what is held is what
the pass does with its verdict: it cuts only what the reply says word for word, never
outside prose, never most of a reply, and never costs the user an answer.
"""

from datetime import date
from typing import Any, Literal
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.gateways.web_search_gateway import WebSearchHit
from app.modules.chat import claim_check
from app.modules.chat.claim_check import cut_unsupported_claims
from app.modules.chat.claim_evidence import costs_its_sentence, figures
from app.modules.chat.finalize.finalize_passes import FinalizeState
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext

_HITS = [
    WebSearchHit(
        title="Hustlelife",
        url="https://hustlelife.example/nse",
        snippet="Brokerage (2%): KSh 1,000\nNSE levy: KSh 60\nCMA levy: KSh 25\nCDSC fee: KSh 90",
    )
]
_TABLE = (
    "| Charge | Rate | Cost (KES) |\n"
    "| :--- | :--- | :--- |\n"
    "| NSE levy | 0.12% | 36 |\n"
    "| CSTA Levy | 0.5% | 150 |\n"
    "| CDSC fee | flat | 90 |"
)
_REPLY = f"Here is the fee breakdown for a 30,000 KES purchase.\n\n{_TABLE}\n\nCytonn has been reinstated and is fully operational, so you can use them safely. Compare brokers before you pick one."


def _state(reply: str = _REPLY, **ctx_fields: Any) -> FinalizeState:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="qwen-3.7-flash",
        prompt_messages=[
            {"role": "user", "content": "I earn 80,000 KES a month"},
            {"role": "assistant", "content": "Aka Capital pools T-bills from KES 3,000."},
            {"role": "user", "content": "what fees on 30,000?"},
        ],
        run_title=False,
        user_message_content="what fees on 30,000?",
        reserved_tokens=0,
        max_output_tokens=0,
        search_sources=list(_HITS),
    )
    for name, value in ctx_fields.items():
        setattr(ctx, name, value)
    return FinalizeState(
        deps=None,  # type: ignore[arg-type]  # this pass reads no dependency
        settings=Settings(),
        ctx=ctx,
        raw=reply,
        text=reply,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=False,
        should_cancel=None,
    )


def _verdict(*quotes: str) -> claim_check._Verdict:
    """Each quote as the checker would name it: a figure when it states a number, else a
    status."""
    return claim_check._Verdict(
        unsupported=[
            claim_check._Claim(
                quote=q,
                topic="a levy",
                kind="figure" if figures(q) else "legal",
            )
            for q in quotes
        ]
    )


def _ask(verdict: claim_check._Verdict | None) -> AsyncMock:
    return AsyncMock(return_value=verdict)


async def _run(state: FinalizeState, verdict: claim_check._Verdict | None) -> str:
    with patch.object(claim_check, "complete_structured", _ask(verdict)):
        return await cut_unsupported_claims(state)


async def test_an_unsupported_table_row_and_sentence_are_cut_and_the_rest_kept() -> None:
    out = await _run(
        _state(),
        _verdict(
            "| CSTA Levy | 0.5% | 150 |",
            "Cytonn has been reinstated and is fully operational, so you can use them safely.",
        ),
    )
    assert "CSTA" not in out
    assert "Cytonn" not in out
    assert "| NSE levy | 0.12% | 36 |" in out
    assert "| CDSC fee | flat | 90 |" in out
    assert "Compare brokers before you pick one." in out
    # What was cut is never named to the user (the owner's chat, 2026-11-22).
    assert "confirm" not in out
    assert not out.rstrip().endswith("*")


async def test_a_quote_inside_a_sentence_cuts_that_sentence_only() -> None:
    reply = "Brokers charge about 2% on a trade (see the source). The CMA licenses Cytonn as of October 2026. Ask each broker for its own rate before buying."
    out = await _run(_state(reply), _verdict("licenses Cytonn as of October 2026"))
    assert "Cytonn" not in out
    assert out.startswith("Brokers charge about 2% on a trade (see the source). Ask each broker")


async def test_a_quote_the_reply_never_wrote_cuts_nothing() -> None:
    out = await _run(_state(), _verdict("Savannah Securities charges 1%"))
    assert out == _REPLY


async def test_a_quote_in_a_code_fence_is_left_alone() -> None:
    reply = f"Here is the rate table you asked for, kept as written below.\n\n```text\nCSTA levy 0.5%\n```\n\n{_TABLE}"
    out = await _run(_state(reply), _verdict("CSTA levy 0.5%"))
    assert "CSTA levy 0.5%" in out


async def test_a_table_with_every_row_cut_loses_its_header_too() -> None:
    table = "| Fee | Rate |\n| :--- | :--- |\n| CSTA | 0.5% |\n| CASS | 0.075% |"
    reply = f"These are the charges that apply to a purchase on the exchange today.\n\n{table}\n\nAsk your broker for the final amount."
    out = await _run(_state(reply), _verdict("| CSTA | 0.5% |", "| CASS | 0.075% |"))
    assert "|" not in out
    assert "Ask your broker for the final amount." in out


async def test_a_tables_total_goes_with_a_row_cut_from_it() -> None:
    table = (
        "| Charge | Rate | Cost |\n| :--- | :--- | :--- |\n| Levy | 0.12% | 36 |\n"
        "| **Stamp Duty** | ~0.5%* | 150 |\n| **Total** | **~1.98%** | **594** |"
    )
    reply = f"The charges on a 30,000 KES purchase are below, with each in shillings.\n\n{table}\n\nAsk your broker."
    out = await _run(_state(reply), _verdict("Stamp duty ~0.5% 150"))
    assert "| Levy | 0.12% | 36 |" in out
    assert "Stamp" not in out
    assert "Total" not in out


async def test_a_total_is_kept_when_no_row_was_cut() -> None:
    table = "| Charge | Cost |\n| :--- | :--- |\n| Levy | 36 |\n| Fee | 90 |\n| Total | 126 |"
    reply = f"The charges on a 30,000 KES purchase are below, with each in shillings.\n\n{table}\n\nAsk your broker for the final amount before you buy."
    out = await _run(_state(reply), _verdict("Cytonn is reinstated"))
    assert "| Total | 126 |" in out


async def test_a_quote_retyped_without_its_markdown_still_finds_its_line() -> None:
    reply = "The brokerage is 1.14% of the trade, as the Ziidi page lists it for retail clients.\n\n**Standard stamp duty is roughly 0.5% of the trade value.**\n\nAsk your broker for the final amount before you buy."
    out = await _run(
        _state(reply), _verdict("Standard stamp duty is roughly 0.5% of the trade value.")
    )
    assert "stamp duty" not in out
    assert "1.14%" in out


async def test_blank_lines_between_paragraphs_survive_a_cut() -> None:
    reply = "First paragraph with enough words to be a real answer here.\n\nSecond has the bad claim: Cytonn is reinstated.\n\nThird paragraph stays exactly as it was written."
    out = await _run(_state(reply), _verdict("Cytonn is reinstated."))
    assert "First paragraph" in out
    assert "\n\nThird paragraph stays exactly as it was written." in out


async def test_a_check_that_flags_most_of_the_reply_changes_nothing() -> None:
    reply = "Cytonn is fully licensed and reinstated by the CMA as of October 2026 for everything it does."
    out = await _run(_state(reply), _verdict(reply))
    assert out == reply


@pytest.mark.parametrize(
    "verdict",
    [None, claim_check._Verdict()],
)
async def test_no_verdict_or_nothing_flagged_leaves_the_reply_whole(
    verdict: claim_check._Verdict | None,
) -> None:
    assert await _run(_state(), verdict) == _REPLY


@pytest.mark.parametrize(
    "state",
    [
        _state(search_sources=[]),
        _state(instant_reply="Server text only, not worth checking at all, it is long enough."),
        _state("  "),
    ],
)
async def test_turns_without_a_search_or_with_server_text_never_ask_the_model(
    state: FinalizeState,
) -> None:
    ask = _ask(_verdict("anything"))
    with patch.object(claim_check, "complete_structured", ask):
        out = await cut_unsupported_claims(state)
    assert out == state.raw
    ask.assert_not_awaited()


async def test_a_short_reply_is_asked_about_but_never_cut() -> None:
    """Too short to hold a table of claims; the call still reads which pages it used."""
    state = _state("Cytonn is reinstated (CMA).")
    ask = _ask(_verdict("Cytonn is reinstated"))
    with patch.object(claim_check, "complete_structured", ask):
        assert await cut_unsupported_claims(state) == "Cytonn is reinstated (CMA)."
    ask.assert_awaited_once()


@pytest.mark.parametrize("field", ["verified_subject", "money"])
async def test_a_turn_with_a_verified_result_or_money_card_is_not_checked(field: str) -> None:
    ask = _ask(_verdict("x" * 5))
    state = _state()
    setattr(state.ctx, field, object())
    with patch.object(claim_check, "complete_structured", ask):
        await cut_unsupported_claims(state)
    ask.assert_not_awaited()


async def test_the_setting_turns_the_check_off() -> None:
    state = _state()
    state.settings = Settings(claim_check_enabled=False)
    ask = _ask(_verdict("CSTA Levy"))
    with patch.object(claim_check, "complete_structured", ask):
        assert await cut_unsupported_claims(state) == _REPLY
    ask.assert_not_awaited()


async def test_the_model_sees_the_sources_and_the_users_words_but_not_earlier_replies() -> None:
    ask = _ask(None)
    with patch.object(claim_check, "complete_structured", ask):
        await cut_unsupported_claims(_state())
    assert ask.await_args is not None
    prompt = ask.await_args.kwargs["messages"][1]["content"]
    assert "NSE levy: KSh 60" in prompt
    assert "I earn 80,000 KES a month" in prompt
    assert "what fees on 30,000?" in prompt
    assert "Aka Capital pools T-bills" not in prompt
    assert "ASSISTANT REPLY TO CHECK" in prompt


def test_the_checker_is_told_a_headline_is_evidence() -> None:
    # A reply citing a result's headline was once cut as unsupported: the verifier read
    # only the text under it.
    assert claim_check.HEADLINE_IS_EVIDENCE in claim_check._SYSTEM


async def test_a_cut_leaves_no_note_for_the_user() -> None:
    """A reply about 80 years of technology ended "*I couldn't confirm these from the sources
    I found, so I left them out: Release status of Google Xreal AR glasses.*" (the owner's
    chat, 2026-11-22): the checker's bookkeeping, read as the answer's last word."""
    out = await _run(_state(), _verdict("| CSTA Levy | 0.5% | 150 |"))
    assert "CSTA" not in out
    assert out.endswith("Compare brokers before you pick one.")
    assert "note" not in claim_check._SYSTEM


_LEAD = "The charges on a 30,000 KES purchase are listed below, with each in shillings.\n\n"


async def test_a_cut_header_takes_its_whole_table_not_just_the_title() -> None:
    reply = f"{_LEAD}| Fee | Rate |\n|---|---|\n| Brokerage | 1.2% |\n| Levy | 0.12% |\n\nAsk your broker for the final amount."
    out = await _run(_state(reply), _verdict("| Fee | Rate |"))
    assert "---" not in out
    assert "Brokerage" not in out


async def test_a_cut_line_between_two_tables_leaves_each_table_alone() -> None:
    a = "| A | Cost |\n|---|---|\n| One | 1 |\n| Total | 1 |"
    b = "| B | Cost |\n|---|---|\n| Two | 2 |\n| Total | 2 |"
    reply = f"{_LEAD}{a}\nNote: the levy is 5%.\n{b}\n\nAsk your broker."
    out = await _run(_state(reply), _verdict("Note: the levy is 5%."))
    assert "| Total | 1 |" in out
    assert "| Total | 2 |" in out
    assert "5%" not in out


async def test_a_table_the_cut_did_not_touch_is_left_as_written() -> None:
    header_only = "| Fee | Rate |\n|---|---|"
    reply = f"{_LEAD}{header_only}\n\nBad claim here: Cytonn is reinstated.\n\nAsk your broker."
    out = await _run(_state(reply), _verdict("Bad claim here: Cytonn is reinstated."))
    assert header_only in out


async def test_a_bullet_keeps_its_marker_when_its_first_sentence_is_cut() -> None:
    reply = (
        f"{_LEAD}- Costs $5 a month. Next thing to know is here.\n- Another point stays as it was."
    )
    out = await _run(_state(reply), _verdict("Costs $5 a month."))
    assert "- Next thing to know is here." in out
    assert "- Another point stays" in out


async def test_a_quote_that_names_no_single_sentence_cuts_and_says_nothing() -> None:
    reply = f"{_LEAD}Brokerage fee is 1.2% of value. The levy is 0.12%. Ask your broker today."
    out = await _run(_state(reply), _verdict("Brokerage fee 1.5% of value"))
    assert out == reply


async def test_a_short_quote_is_not_found_inside_a_longer_figure() -> None:
    reply = f"{_LEAD}Other is 10.5%. The levy is 0.5%. Ask your broker for the final amount."
    out = await _run(_state(reply), _verdict("0.5%"))
    assert "Other is 10.5%." in out
    assert "The levy is 0.5%." not in out


async def test_a_retyped_quote_with_another_figure_does_not_cut_a_sibling_row() -> None:
    table = "| Charge | Rate |\n|---|---|\n| Brokerage fee | 1.2% |\n| Levy | 0.12% |"
    reply = f"{_LEAD}{table}\n\nAsk your broker for the final amount."
    out = await _run(_state(reply), _verdict("Brokerage fee 1.5%"))
    assert "| Brokerage fee | 1.2% |" in out


async def test_what_the_user_asked_us_to_remember_is_evidence() -> None:
    state = _state()
    state.ctx.memory_hints = ["Works at Safaricom as an engineer"]
    ask = _ask(None)
    with patch.object(claim_check, "complete_structured", ask):
        await cut_unsupported_claims(state)
    assert ask.await_args is not None
    assert "Works at Safaricom" in ask.await_args.kwargs["messages"][1]["content"]


_STEPS = (
    "1. The NSE levy is 0.12% of the trade value.\n"
    "2. The CSTA levy is 0.5% of the trade value.\n"
    "3. The CDSC fee is a flat 90 shillings.\n"
    "4. Brokerage is about 2% at most brokers."
)


@pytest.mark.parametrize(
    ("quote", "kept"),
    [
        # Live (2026-10-29): item 1 went and the list started at 2.
        (
            "The NSE levy is 0.12% of the trade value.",
            ["1. The CSTA", "2. The CDSC", "3. Brokerage"],
        ),
        (
            "The CSTA levy is 0.5% of the trade value.",
            ["1. The NSE", "2. The CDSC", "3. Brokerage"],
        ),
    ],
)
async def test_a_numbered_list_that_lost_an_item_counts_on(quote: str, kept: list[str]) -> None:
    out = await _run(
        _state(f"{_LEAD}{_STEPS}\n\nAsk your broker for the final amount."), _verdict(quote)
    )
    numbered = [
        line[: len(start)]
        for line in out.splitlines()
        for start in kept
        if line.startswith(start[:3])
    ]
    assert numbered == kept


async def test_a_list_that_lost_nothing_keeps_its_numbers() -> None:
    reply = f"{_LEAD}{_STEPS}\n\nThen, at settlement:\n\n5. Pay within three days.\n6. Keep the contract note."
    out = await _run(_state(reply), _verdict("The CSTA levy is 0.5% of the trade value."))
    assert "5. Pay within three days.\n6. Keep the contract note." in out
    assert "3. Brokerage is about 2% at most brokers." in out


async def test_a_nested_list_does_not_end_the_outer_count() -> None:
    reply = (
        f"{_LEAD}1. The NSE levy is 0.12% of the trade value.\n"
        "2. The CSTA levy is 0.5% of the trade value.\n"
        "   1. It is charged on both sides of the trade.\n"
        "3. The CDSC fee is a flat 90 shillings.\n"
        "4. Brokerage is about 2% at most brokers."
    )
    out = await _run(_state(reply), _verdict("The NSE levy is 0.12% of the trade value."))
    assert "1. The CSTA levy" in out
    assert "   1. It is charged on both sides" in out
    assert "2. The CDSC fee" in out
    assert "3. Brokerage is about 2%" in out


async def test_a_list_numbered_with_brackets_counts_on_too() -> None:
    reply = f"{_LEAD}{_STEPS.replace('. ', ') ', 4)}\n\nAsk your broker."
    out = await _run(_state(reply), _verdict("The CSTA levy is 0.5% of the trade value."))
    assert "2) The CDSC fee" in out and "3) Brokerage" in out


async def test_a_figure_a_page_states_stays_though_the_checker_flags_it() -> None:
    """Live 2026-11-05: "at least 76" was cut under a page that said "At least 76 people
    confirmed died", and the reply began "Some people were still missing"."""
    page = WebSearchHit(
        title="Hurricane Melissa: Facts",
        url="https://www.worldvision.org/melissa",
        snippet="At least 76 people confirmed died across the region: Haiti (43 deaths).",
    )
    reply = (
        "Hurricane Melissa killed at least 76 people across the Caribbean, 43 of them in "
        "Haiti. Some people were still missing, so the total could rise."
    )
    out = await _run(
        _state(reply, search_sources=[page]),
        _verdict("killed at least 76 people across the Caribbean", "43 of them in Haiti"),
    )
    assert out == reply


@pytest.mark.parametrize("kind", ["attribution", "other"])
async def test_a_doubtful_attribution_or_detail_never_costs_the_answer(
    kind: Literal["attribution", "other"],
) -> None:
    """Live 2026-11-05: "Ciryl Gane, the French heavyweight, is the UFC champion" lost its
    whole sentence over the nationality, and the reply began "He won the title"."""
    reply = (
        "Ciryl Gane, the French heavyweight, is the UFC heavyweight champion. He won the "
        "title on September 19, 2026, after Tom Aspinall vacated it."
    )
    verdict = claim_check._Verdict(
        unsupported=[claim_check._Claim(quote="the French heavyweight", kind=kind)]
    )
    assert await _run(_state(reply), verdict) == reply


def test_the_checker_names_only_a_legal_standing_as_cuttable() -> None:
    """2026-11-05: "beat defending champions Brazil" was labelled a "status" and cut. The
    checker is offered "legal" (licensed, banned, reinstated), not "status"."""
    assert "kind is figure, legal (licensed" in claim_check._SYSTEM
    assert "status" not in claim_check._SYSTEM.split("kind is", 1)[1].split("Use an empty", 1)[0]


def test_a_figure_claim_written_in_words_is_never_cut() -> None:
    assert costs_its_sentence("about three million people", "figure", []) is False


async def test_a_page_s_figure_in_the_user_s_units_keeps_its_sentence() -> None:
    """A Chicago forecast page says "6° 2°" and the reply, in the user's units, "35°F to
    43°F": the same figures converted, not made up (review of #2886)."""
    page = WebSearchHit(
        title="Chicago - weather outlook for 7 December 2026",
        url="https://wisemeteo.com/en/country/united-states-of-america/region/illinois/city/chicago/date/12-07",
        snippet="Monday Chicago Illinois 6° 2° 10% 0.2 mm 19 kmh NW",
    )
    reply = (
        "Tomorrow in Chicago looks cold and damp for your walk, at about 35°F to 43°F. "
        "Bring a warm layer and an umbrella, and wear shoes with good grip on wet pavement, "
        "since the morning could leave puddles on the way to work."
    )
    verdict = claim_check._Verdict(
        unsupported=[claim_check._Claim(quote="about 35°F to 43°F", kind="figure")]
    )
    assert await _run(_state(reply, search_sources=[page]), verdict) == reply


async def test_a_temperature_no_page_gives_in_any_unit_still_costs_its_sentence() -> None:
    page = WebSearchHit(title="Chicago weather", url="https://w.example", snippet="6° 2°")
    reply = (
        "It will feel like 20°F with the wind chill. Bring a warm layer and an umbrella, "
        "wear shoes with good grip on the wet pavement, and leave a few minutes early, "
        "since the morning could leave puddles on the way to work."
    )
    verdict = claim_check._Verdict(
        unsupported=[claim_check._Claim(quote="feel like 20°F", kind="figure")]
    )
    out = await _run(_state(reply, search_sources=[page]), verdict)
    assert "20°F" not in out


@pytest.mark.parametrize(
    ("snippet", "quote"),
    [
        # Below freezing: the page's °F is the reply's "-2°C to -7°C" (review of #2886).
        ("Chicago tonight: high 28°F, low 20°F, clear.", "-2°C to -7°C"),
        # A range's hyphen is no minus: "6-8°C" is up to 46°F.
        ("Madrid this week: highs 6-8°C, light rain.", "up to 46°F"),
        ("Snow 5 cm, then 12 mm of rain.", "about 2 inches of snow"),
        ("The summit stands at 4,000 m.", "13,123 feet"),
    ],
)
async def test_a_page_s_measure_converted_keeps_its_sentence(snippet: str, quote: str) -> None:
    page = WebSearchHit(title="Forecast", url="https://w.example", snippet=snippet)
    reply = (
        f"Expect {quote} where you are going. Bring a warm layer and an umbrella, wear "
        "shoes with good grip on the wet ground, and leave a few minutes early, since the "
        "morning could leave puddles and ice on the way."
    )
    verdict = claim_check._Verdict(unsupported=[claim_check._Claim(quote=quote, kind="figure")])
    assert await _run(_state(reply, search_sources=[page]), verdict) == reply


# kebede#169 (2026-12-05): the pages the reply read, Yahoo's dated by its publication note.
_SAKA_PAGES = [
    WebSearchHit(
        title="Arteta confirms Bukayo Saka out for four more weeks | All Football",
        url="https://m.dongqiudi.com/en/news/210059",
        snippet=(
            "Arsenal are set to be without Bukayo Saka for the first North London derby of "
            "the season, after Mikel Arteta said the winger needs around four more weeks."
        ),
    ),
    WebSearchHit(
        title="Arsenal XI vs Tottenham: Confirmed team news, injury latest - Yahoo Sports",
        url="https://sports.yahoo.com/articles/arsenal-xi-vs-tottenham-confirmed-085232890.html",
        snippet=(
            "Predicted Arsenal XI: Raya; Timber, Konsa, Gabriel, Calafiori; Rice, Guimaraes; "
            "Madueke, Odegaard, Eze; Havertz  Injured: Zubimendi, Saka  Time and date: "
            "4.30pm GMT on Sunday, December 6, 2026"
        ),
        published="2026-12-05T08:52:32+00:00",
    ),
]


def _on(day: date) -> Any:
    """The user's today, for the publication note's "(N days ago)"."""
    return patch("app.modules.web_search.source_dates.local_today", return_value=day)


@_on(date(2026, 12, 6))
async def test_a_date_the_page_was_published_on_keeps_the_answer(_today: Any) -> None:
    """ "Will saka play today?" lost "No, Saka is out" over the day Yahoo's team news was
    published, which the search block told the reply and the check never saw (kebede#169)."""
    reply = (
        "The match is Tottenham vs Arsenal today, Sunday, at 4:30 PM GMT at Tottenham Hotspur "
        "Stadium. No, Saka won't play: Yahoo Sports' team news from December 5 lists him as "
        "injured. Zubimendi is also doubtful, and Eze is expected to start in the predicted "
        "XI, with Madueke on the right and Odegaard behind Havertz."
    )
    verdict = claim_check._Verdict(
        unsupported=[
            claim_check._Claim(
                quote="team news from December 5",
                topic="Publication date of Yahoo Sports article",
                kind="figure",
            )
        ]
    )
    state = _state(reply, search_sources=_SAKA_PAGES, user_timezone="Africa/Addis_Ababa")
    assert await _run(state, verdict) == reply


@_on(date(2026, 12, 6))
async def test_a_day_no_page_was_published_on_still_costs_its_sentence(_today: Any) -> None:
    reply = (
        "Yahoo Sports' team news from December 2 lists Saka as injured. Zubimendi is also "
        "doubtful for the derby, and Eze is expected to start in the predicted XI."
    )
    verdict = claim_check._Verdict(
        unsupported=[claim_check._Claim(quote="team news from December 2", kind="figure")]
    )
    out = await _run(_state(reply, search_sources=_SAKA_PAGES), verdict)
    assert "December 2" not in out
    assert out.startswith("Zubimendi is also doubtful")


@_on(date(2026, 12, 7))
async def test_how_long_ago_the_page_was_published_keeps_the_answer(_today: Any) -> None:
    """The search block says how long ago each page was published, and the check reads the
    page the same way: "2 days ago" is a figure the note states (review of #2883)."""
    reply = (
        "No, Saka won't play: Yahoo Sports' team news, published 2 days ago, lists him as "
        "injured. Zubimendi is also doubtful, and Eze is expected to start in the predicted "
        "XI, with Madueke on the right and Odegaard behind Havertz for the derby."
    )
    verdict = claim_check._Verdict(
        unsupported=[claim_check._Claim(quote="published 2 days ago", kind="figure")]
    )
    state = _state(reply, search_sources=_SAKA_PAGES, user_timezone="Africa/Addis_Ababa")
    assert await _run(state, verdict) == reply


@_on(date(2026, 12, 6))
async def test_the_checker_reads_each_page_s_publication_day(_today: Any) -> None:
    ask = _ask(claim_check._Verdict())
    state = _state("x" * 200, search_sources=_SAKA_PAGES, user_timezone="Africa/Addis_Ababa")
    with patch.object(claim_check, "complete_structured", ask):
        await cut_unsupported_claims(state)
    assert ask.await_args is not None
    evidence = ask.await_args.kwargs["messages"][1]["content"]
    assert "Published or updated Saturday, December 5, 2026" in evidence


@_on(date(2026, 12, 6))
async def test_how_long_ago_a_date_on_the_page_was_keeps_the_answer(_today: Any) -> None:
    """The search marks each dated day on a page with how long ago it was, and the check reads
    the page the same way: "4 weeks ago" is the mark beside "November 6, 2026"."""
    page = WebSearchHit(
        title="Arsenal injury news",
        url="https://news.example/arsenal",
        snippet="Saka was injured in training on November 6, 2026, and is out of the derby.",
    )
    reply = (
        "No, Saka won't play: he was injured in training 4 weeks ago and is out of the derby. "
        "Zubimendi is also doubtful, and Eze is expected to start in the predicted XI, with "
        "Madueke on the right and Odegaard behind Havertz."
    )
    verdict = claim_check._Verdict(
        unsupported=[claim_check._Claim(quote="injured in training 4 weeks ago", kind="figure")]
    )
    assert await _run(_state(reply, search_sources=[page]), verdict) == reply
