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
        # Live chat, 2026-12-09: "move the cleats one to saturday 7am", the to-do unchanged.
        ("Your cleats reminder is now set for **Saturday, December 12, at 7:00 AM**.", ""),
        ("Done. The lab report to-do has been moved to Friday.", "Done."),
        ("Your gym reminder is moved to 6 PM. Have a good session!", "Have a good session!"),
        ("The reminder for your dentist appointment has been moved to 9 AM.", ""),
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
        # What the list holds, read: no change claimed.
        "Your cleats reminder is set for Friday, Dec 11, at 7:00 PM.",
        "Your dentist reminder is scheduled for Tuesday at 9 AM.",
        "The reminder banner has been added to the page.",
        # Review of #2966: a change, but to no to-do.
        "Just a friendly reminder that tomorrow's standup has been moved to 10:00 AM.",
        "In iOS 17, the default alarm sound has been changed to Radial.",
        "The Reminders app has been updated in iOS 18 with a calendar view.",
    ],
)
def test_anything_else_stays(reply: str) -> None:
    assert without_false_claims(reply) == (reply, False)
