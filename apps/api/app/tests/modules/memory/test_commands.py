"""What a chat line tells memory to do: remember, forget, reset, correct (M10, M11, M9).

"Stop mentioning my job" is a forget: it deletes the fact (owner, 2026-12-05)."""

import pytest

from app.modules.memory.commands import (
    asks_only_to_stop_mentioning,
    asks_to_remember,
    forget_requests,
    is_explicit_forget_command,
    is_explicit_memory_command,
    is_memory_correction,
    memory_reset_request,
    names_a_removal,
    remember_requests,
)


@pytest.mark.parametrize(
    ("text", "remember"),
    [
        ("Remember I'm vegetarian", True),
        # A comma or colon after "remember" still asks; "I've" and "I'll" are the user.
        ("Remember, I'm allergic to peanuts.", True),
        ("remember: my wife's name is Sara", True),
        ("Remember I've got a gluten intolerance", True),
        ("Remember I'll need wheelchair access when I travel", True),
        # The words people use for a memory feature.
        ("Save to memory that I'm lactose intolerant", True),
        ("add this to your memory: I take insulin twice a day", True),
        ("Can you save that to your memory?", True),
        # Talk, a question, or the task in hand.
        ("Remember, the answer has to be in centimetres", False),
        ("Remember, remember the fifth of November: where is that from?", False),
        ("Remember when I asked you about Lisbon?", False),
        ("how do I save to memory instead of disk on an Arduino?", False),
        ("I can't remember the capital of Peru", False),
    ],
)
def test_remember_commands_are_read_however_they_are_punctuated(text, remember):
    assert is_explicit_memory_command(text) is remember


def test_remember_requests_name_the_fact():
    assert remember_requests("Remember I'm vegetarian") == ["I'm vegetarian"]
    assert remember_requests("Please remember my dog is called Max.") == ["my dog is called Max"]
    assert remember_requests("do you remember that song?") == []


@pytest.mark.parametrize(
    ("text", "forget"),
    [
        ("stop mentioning my job", True),
        ("Please stop bringing up my weight", True),
        ("don't bring up my divorce again", True),
        ("stop using my location in answers", True),
        ("never mention my ex again", True),
        ("From now on, don't mention my age", True),
        # The draft in hand, not memory.
        ("Don't mention my name in the email, just sign it from the team", False),
        ("don't mention my name", False),
        # Talk about not mentioning something, not an instruction.
        ("how do I stop mentioning my ex in every conversation?", False),
        ("My mom keeps telling me to stop bringing up politics at dinner", False),
        ("Write a scene where she says 'don't bring up my past again'", False),
        ("Never mention the war, Basil", False),
        ("stop using my phone before bed is hard, any tips?", False),
        ("Please don't bring up the budget in the meeting", False),
        # A style for the replies, nothing of the user's to forget (review, #2866).
        ("Can you stop mentioning sources in your answers?", False),
        ("stop mentioning the weather again", False),
        ("don't mention the disclaimer anymore", False),
        ("never bring up politics again", False),
        # A writing request's constraint shapes the draft (review, #2866).
        ("Draft a reply to my landlord. Never mention my kids.", False),
        ("Write a toast for my brother's wedding. Never mention my ex.", False),
        # The lasting cue belongs to another sentence.
        ("Don't mention my name. Can you explain this again?", False),
    ],
)
def test_stop_mentioning_is_a_forget_when_it_lasts_and_is_about_the_user(text, forget):
    assert is_explicit_forget_command(text) is forget
    assert is_explicit_memory_command(text) is forget
    # A forget, never a "remember".
    assert not asks_to_remember(text)


def test_stop_mentioning_names_the_fact_to_forget():
    assert forget_requests("stop mentioning my job") == ["my job"]
    assert forget_requests("stop using my location in answers") == ["my location in answers"]
    assert forget_requests("how do I stop mentioning my ex?") == []
    # Only the clauses that ask to forget something of the user's name a fact (review, #2866).
    assert forget_requests("Stop mentioning my job. Don't mention the weather again.") == ["my job"]
    assert forget_requests("Never mention my ex again, and stop mentioning sources") == [
        "my ex again"
    ]


@pytest.mark.parametrize(
    ("text", "only"),
    [
        ("stop mentioning my job", True),
        ("forget that I use React and stop mentioning my job", False),
        ("forget my job", False),
        ("Can you stop mentioning sources in your answers?", False),
    ],
)
def test_a_line_that_only_asks_to_stop_mentioning_is_told_apart(text, only):
    assert asks_only_to_stop_mentioning(text) is only


@pytest.mark.parametrize(
    ("text", "reset"),
    [
        ("forget everything you know about me", "clear"),
        ("Please forget everything about me", "clear"),
        ("can you clear your memory of me?", "clear"),
        ("delete everything you know about me", "clear"),
        ("stop remembering things about me", "off"),
        ("don't remember anything about me", "off"),
        ("turn off memory", "off"),
        ("turn off memory please", "off"),
        # Not a reset: this conversation, a person's own past, a tool.
        ("forget everything I said, let's start over with the essay", None),
        ("I want to forget everything about my ex", None),
        ("how do I clear my memory cache in Chrome?", None),
        ("Clear my memory of that awful movie and recommend something better", None),
        ("turn off memory leak warnings in Xcode", None),
        ("Do you remember everything about me?", None),
        ("forget all the previous questions", None),
    ],
)
def test_reset_requests_need_the_users_memory(text, reset):
    assert memory_reset_request(text) == reset
    if reset:
        assert is_explicit_memory_command(text)


@pytest.mark.parametrize(
    ("text", "correction"),
    [
        ("that's wrong, I'm at Stripe now", True),
        ("Actually I switched from FastAPI to Django", True),
        ("I don't work at Uber anymore", True),
        ("I no longer live in Nairobi", True),
        ("I moved to Lisbon last month", True),
        ("what's the weather in Lisbon", False),
        ("I'm forever grateful", False),
    ],
)
def test_corrections_are_read_anywhere_in_the_line(text, correction):
    assert is_memory_correction(text) is correction


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("Forget my favorite drink", "forget"),
        ("forget that I use React", "forget"),
        ("stop mentioning my job", "forget"),
        ("Remember I'm vegetarian", "keep"),
        ("I don't work at Uber anymore, I'm at Stripe now", "correct"),
        # A reset is Settings' to apply; an errand is not memory; talk is no command.
        ("forget everything you know about me", None),
        ("please remember to buy milk", None),
        ("I always forget my keys", None),
        ("do you remember that song?", None),
    ],
)
def test_memory_command_names_what_the_post_turn_pass_does(text, command):
    from app.modules.memory.fact_quality import memory_command

    assert memory_command(text) == command


@pytest.mark.parametrize(
    ("text", "forget"),
    [
        # Dropping the request in hand: asking states nothing to save (2026-11-02, "never
        # mind, forget I asked" got the forget note).
        ("never mind, forget I asked", False),
        ("forget I asked", False),
        ("oh forget I asked lol", False),
        ("forget I ever asked", False),
        ("forget that I asked about the weather", False),
        ("forget I asked about my diet", False),
        ("forget i asked, how about pasta?", False),
        # What was said, or a bare pointer back, is still a forget.
        ("forget I said I'm vegetarian", True),
        ("forget that I'm vegetarian", True),
        ("forget I told you about my ex", True),
        ("forget I said anything", True),
        ("forget I mentioned it", True),
        ("forget that", True),
        ("forget about it", True),
        ("forget about my old job", True),
        # An ask that saved something: forgetting it forgets what it saved.
        ("forget I asked you to remember my wifi password", True),
        ("forget that I asked you to call me Bob", True),
        ("forget I just asked you to save my address", True),
    ],
)
def test_forget_tells_a_dropped_request_from_a_saved_fact(text, forget):
    from app.modules.memory.commands import forget_requests, is_explicit_forget_command

    assert is_explicit_forget_command(text) is forget
    assert is_explicit_memory_command(text) is forget
    if not forget:
        assert forget_requests(text) == []


# CX-2 (2026-11-22): each marker's check copied the line before it, split the whole rest to
# read three words, and read the rest again for an "about me" or a bare tail: a 32k line of
# "forget i asked, " took 160-200 ms a call, and asks_to_remember makes several.
_LONG_LINES = {
    "withdrawn asks": "forget i asked, ",
    "saved facts": "remember that x, ",
    "stop mentioning": "stop mentioning my job, ",
    "lasting mentions": "don't mention my job, ",
    "resets": "forget everything, ",
    "memory off": "turn off memory now, ",
    "leads only": "and ",
}


@pytest.mark.wall_clock
@pytest.mark.parametrize("unit", _LONG_LINES.values(), ids=_LONG_LINES)
def test_a_32k_line_is_read_in_linear_time(unit: str) -> None:
    import time

    text = (unit * (32_000 // len(unit) + 1))[:32_000]
    started = time.perf_counter()
    asks_to_remember(text)
    forget_requests(text)
    remember_requests(text)
    memory_reset_request(text)
    seconds = time.perf_counter() - started
    assert seconds < 0.5, f"{seconds:.3f}s on 32k characters"


@pytest.mark.parametrize(
    ("text", "reset"),
    [
        ("forget everything you know about me", "clear"),
        ("forget everything, it was about me", "clear"),
        ("forget everything", None),
        # Read from the marker's end, a phrase there starts its rest.
        ("forget everythingabout me", "clear"),
        ("turn off memory", "off"),
        ("turn off memory now!!", "off"),
        ("turn off memory , thank you", "off"),
        ("turn off memory now please", None),
        ("turn off memory" + " " * 50, "off"),
    ],
)
def test_a_reset_reads_what_follows_its_marker(text: str, reset: str | None) -> None:
    assert memory_reset_request(text) == reset


@pytest.mark.parametrize(
    ("line", "named"),
    [
        # Live chat round 2: a stop-mentioning mid-line reached no forget read.
        ("damn ok. can u stop mentioning my job tho its like every msg", True),
        ("im good but fr stop mentioning my job every time, its weird", True),
        ("never bring up my ex again", True),
        # A draft's "don't mention" is the draft's: the read took it for a forget.
        ("write my boss an email asking for friday off, dont mention my sister in it", False),
        # A draft's ongoing marker too, and a marker inside another word (review of #2876).
        ("Draft a reply to my landlord. Never mention my kids.", False),
        ("write a bio for my linkedin, never mention my age", False),
        ("you never mentioned the deadline", False),
        ("what do you know about me", False),
    ],
)
def test_a_stop_mentioning_anywhere_names_a_removal(line, named):
    assert names_a_removal(line) is named


@pytest.mark.parametrize(
    ("line", "stops"),
    [
        # Mid-line, as "stop mentioning my typos" at its start (review of #2876).
        ("damn ok. can u stop mentioning my typos tho", True),
        ("im good but fr stop mentioning my job every time, its weird", True),
        # A forget word makes it a forget.
        ("forget my job and stop mentioning it", False),
        ("write a bio for my linkedin, never mention my age", False),
    ],
)
def test_a_stop_mentioning_anywhere_is_a_stop_mentioning(line, stops):
    from app.modules.memory.commands import stops_mentioning_anywhere

    assert stops_mentioning_anywhere(line) is stops
