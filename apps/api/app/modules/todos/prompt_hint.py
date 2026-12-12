"""Static To-do system-prompt hint."""

from __future__ import annotations

# Every turn that loads the list gets this.
TODO_READ_HINT = (
    "Raylem **To-do** holds the user's tasks, which they add in the app. A to-do may have a "
    "date and a time, or neither. A dated to-do can repeat and can fire a device "
    "notification.\n\n"
    "When they ask about tasks, to-dos, reminders, or what is due → use **To-do** below. "
    "When they ask what time / when something is (flight, meeting, appointment, …), answer "
    "from **To-do** if a matching item exists — do not ask "
    "for flight number or other details first.\n"
    "Raylem does not connect to any calendar. When they ask about their calendar or "
    "meetings, answer from **To-do** and say these are their Raylem to-dos, not their "
    "calendar.\n"
    "Reply directly with the list — use its day headings (Overdue, Today, Tomorrow, "
    "Anytime, Completed). No apologies or product explanations unless they ask.\n\n"
    "Status questions — short prose; mention ✓ done vs ○ open. Do not paste huge checkbox dumps "
    "unless they ask for the full list.\n"
    "Proactively nudge overdue or due-soon open reminders only when the conversation is "
    "about reminders, planning, or productivity — not in general or identity questions.\n"
    "When a dated item appears under ### Today, say it is due today — never call it tomorrow.\n"
)
# Chat only reads the list (owner, 2026-11-27): to-dos are added and changed in To-do. The
# one rule every prompt that names to-dos gives (this hint, the opening rules and a
# multi-part message's reminder part), so none of them tells the model otherwise.
# What the To-do screen is called in each app language, for the model to name it in theirs.
# A reply copied the whole list ("You can add it in To-do (in the app: To-do, Tareas, …)"),
# and finalize cuts that copy (``chat.finalize.finalize_todos``; QA chat, 2026-12-11).
TODO_SCREEN_NAMES = "(in the app: To-do, Tareas, Tâches, Tarefas, Задачи, Yapılacaklar, የሚደረጉ, टू-डू)"  # noqa: RUF001 - the Turkish name for To-do has a dotless i
TODO_CHANGE_RULE = (
    "You can't add or change to-dos or set a reminder or alarm: when asked, write one short "
    f"line, in their language, that they can do it in To-do {TODO_SCREEN_NAMES}, then an "
    "empty ```todo_link fence (a button that opens the list), asking for no detail. Never "
    "say one was set, added or changed, and never offer to set one. A list, plan or "
    "checklist they ask for is written in full, with no button."
)
_TODO_READ_ONLY_TURN = (
    "This chat can only read the user's to-dos. "
    + TODO_CHANGE_RULE
    + " A question about their list, their day or a date is answered from **To-do** with no "
    "button, and a fact to remember is memory's, not a to-do.\n"
)
_TODO_DATES_HINT = (
    "Parse relative dates using the user's local time in the prompt. Do not invent dates. "
    "Call this feature To-do, not Schedule or Calendar."
)
TODO_HINT = TODO_READ_HINT + _TODO_READ_ONLY_TURN + _TODO_DATES_HINT
