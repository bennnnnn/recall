"""A reply never says a reminder or to-do was set: chat makes none (owner, 2026-11-27)."""

from __future__ import annotations

import pytest

from app.modules.todos.reply_claims import without_false_claims


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        ("Done! I've set a reminder to call the dentist tomorrow at 9 AM.", "Done!"),
        ("Got it — I'll remind you Friday about the meeting.", ""),
        ("Sure, I've added it to your to-do list.", ""),
        ("I've marked your gym reminder as done. Keep it up!", "Keep it up!"),
        ("Water boils at 100 °C. I've scheduled a reminder for 6 PM.", "Water boils at 100 °C."),
        ("- I'll set an alarm for 7 AM.\n- Pack the night before.", "- Pack the night before."),
    ],
)
def test_a_false_claim_sentence_goes(reply: str, kept: str) -> None:
    assert without_false_claims(reply) == (kept, True)


@pytest.mark.parametrize(
    "reply",
    [
        # Review of #2619: a list edited in chat, a draft, a plan, a question, advice.
        "Done! Here's the updated list:\n\n- Sunscreen\n- Hat",
        # A thing the reply wrote: the banner is in its html.
        "Sure, I've added a reminder banner:\n\n```html\n<div>Sale ends Friday</div>\n```",
        "I've added the gym days to your plan. When do you usually train?",
        "```email\nSubject: Reminder\nI've set a reminder for the review. Which day works best?\n```",
        "Reminders help you stay on track.",
        "Want me to set a reminder for 7?",
        "Set a reminder on your phone the night before.",
        "I can't set reminders from here.",
        "I've updated the essay with your notes.",
    ],
)
def test_anything_else_stays(reply: str) -> None:
    assert without_false_claims(reply) == (reply, False)


_MOVE = "move the cleats one to saturday 7am"


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        # Live chat, 2026-12-09: the to-do was left at Friday 7 PM.
        ("Your cleats reminder is now set for **Saturday, December 12, at 7:00 AM**.", ""),
        ("Done. The lab report to-do has been moved to Friday.", "Done."),
        ("Your gym reminder is moved to 6 PM. Have a good session!", "Have a good session!"),
        ("The reminder for your dentist appointment has been moved to 9 AM.", ""),
        # Review 2 of #2966: the close variants.
        ("Your cleats reminder has now been moved to Saturday.", ""),
        ("Your cleats reminder has also been moved to Saturday.", ""),
        ("Your reminder was moved to Saturday.", ""),
        ("The reminder about the cleats is updated to Saturday.", ""),
    ],
)
def test_after_an_ask_to_change_a_change_said_of_the_to_do_goes(reply: str, kept: str) -> None:
    assert without_false_claims(reply, _MOVE) == (kept, True)


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        # What the list holds, read: no change claimed.
        ("Your cleats reminder is set for Friday, Dec 11, at 7:00 PM.", _MOVE),
        ("Your dentist reminder is scheduled for Tuesday at 9 AM.", _MOVE),
        ("The reminder banner has been added to the page.", _MOVE),
        # Review of #2966: a change, but to no to-do.
        ("Just a friendly reminder that tomorrow's standup has been moved to 10:00 AM.", _MOVE),
        ("In iOS 17, the default alarm sound has been changed to Radial.", _MOVE),
        ("The Reminders app has been updated in iOS 18 with a calendar view.", _MOVE),
        ("If your car alarm has been set off repeatedly, check the key fob battery.", _MOVE),
        ("The TODO has been removed and the function now returns early.", "remove the TODOs"),
        # Review 2 of #2966: a how-to asks how, and changes nothing.
        (
            "Tap Done. Your reminder is now saved in the Reminders app.",
            "how do i set a reminder on my iphone",
        ),
        ("3. Tap Save. Your alarm is now set to repeat every weekday.", "how do alarms repeat"),
        ("Your cleats reminder is now set for Saturday at 7 AM.", "when is my cleats reminder"),
    ],
)
def test_a_change_said_of_the_to_do_stays_unless_one_was_asked(reply: str, message: str) -> None:
    assert without_false_claims(reply, message) == (reply, False)
