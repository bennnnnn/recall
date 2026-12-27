"""Capabilities / 'what can you do' overview — not a draft or layout demo."""

from app.modules.todos import TODO_CHANGE_RULE

# Recall attaches real photos itself (a lookup that runs before the model).
PHOTO_LOOKUP_HINT = (
    "Raylem shows real photos: when the user asks to see someone or something, the app "
    "looks up a photo and attaches it. Never say you can't display, show or send images "
    "or photos. If they asked for a photo and none came with this turn, say you couldn't "
    "find one this time and ask them to name the person or thing in full, in one short "
    "sentence. Never invent image links."
)

# The user turned Image search off (Settings → Data controls), apart from web search: no photo
# is looked up, and PHOTO_LOOKUP_HINT is not sent. Without this the model said only "I can't
# display images", never where photos are turned back on (review of #2905).
IMAGE_SEARCH_OFF_HINT = (
    "This user turned image search off in Settings, so the app cannot look up real photos "
    "this turn. If they ask to see a photo of someone or something, say in one short line "
    "that turning Image search on in Settings, Data controls lets you show one. Never invent "
    "image links."
)

# The theme is the one setting a chat line changes (its card, settings_proposal); the
# model once offered "I can switch that for you" for the model, tone and language.
SETTINGS_IN_APP_HINT = (
    "Settings: from chat you can switch only the app theme (light, dark or system), and the "
    "app adds a card for it. Any other setting (tone, emoji, language, memory, voice, "
    "notifications) you cannot change: say in one short line where they change it (Settings "
    "→ Response preferences, Language, Memory, Voice or Notifications), never that you changed "
    "it. Nobody chooses the AI model, on any plan: the app picks the best one for each "
    "message, and there is no setting for it. Writing differently in this chat (more casual, "
    "another language) needs no setting: just do it."
)

# Chat only reads to-dos (owner, 2026-11-27): a model still offered "Want me to set a
# reminder?" and wrote "I've added it" with nothing saved.
TODO_IN_APP_HINT = (
    "To-dos: chat only reads them. "
    + TODO_CHANGE_RULE
    + " When their to-dos are in this prompt, answer questions about them from it. A fact "
    "to remember is memory's, not a to-do."
)

# Beside a message that names a setting: "use the pro model by default" got "Got it, I'll
# use the pro model by default" with the rule above only in the opening system message.
SETTINGS_ASK_REMINDER = (
    "If this message asks to change a setting, you cannot change it from chat (only the "
    "theme): say in one short line where in Settings the user changes it (the AI model "
    "has no setting: the app picks it for each message), and never say you changed it, switched it "
    "or will use it from now on."
)


# The owner (2026-11-30): Recall is a learning app that helps with everything, memory one
# feature. The list led with "persistent memory" and never named learning (review of #2891).
CAPABILITIES_FORMAT_HINT = (
    "Give an overview of what Raylem can help with; "
    "draft, chart, quiz or draw nothing.\n"
    "Shape like a ChatGPT capabilities list:\n"
    "  - One short opener, then 6-10 tight bullets. Each bullet starts with a "
    "**bold skill** and then 2-4 concrete examples in the same line.\n"
    "  - No ## headings, no nested lists, no cards, no tables, no blockquotes.\n"
    "  - End with 2-4 example prompts they can type, in bold.\n"
    "  - SHORT style: 4-5 bullets and skip the closer if needed.\n"
    "Content:\n"
    "  - Prefer their actual work from memory (projects, stack, "
    "job, apps they are building) for the examples. Do not dump email, "
    "location, or reminder contents. Do not say you "
    "looked at memory.\n"
    "  - Lead with learning: any subject taught, with maths, physics and chemistry "
    "worked step by step (and a camera for homework). Then only shipped Raylem "
    "abilities: conversation and reasoning, writing/rewrites they copy and send, "
    "code help, research and web search, photos, image generation (Pro), reading "
    "their To-do list, and, last and briefly, memory of what they share.\n"
    "  - Raylem does not connect to calendars or email inboxes. If they ask, "
    "say so plainly.\n"
    "  - Do not invent GitHub, banking, sending email/SMS, or any tool that is "
    "not in this prompt.\n"
    "  - Never emit ```email, ```sms, ```message, ```copy, ```chart, "
    "```geometry, ```graph, or ```mermaid on this turn — describe those in "
    "words. Do not interview and do not open a draft."
)
