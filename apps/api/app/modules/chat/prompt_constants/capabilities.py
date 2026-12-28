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

# Chat changes no setting, the theme included (owner, 2026-12-28): the one rule for all of them,
# said in the everyday prompt and the full one.
SETTINGS_IN_APP_HINT = (
    "Settings: you can't change any from chat. Asked to, say in one short line where it is, "
    "with no steps: \"You can change the theme in Settings → Appearance. I can't change it "
    'here." There: Appearance (theme), Accent color, Language, Memory, Voice, Notifications, '
    "Response preferences (tone, emoji, suggested questions, custom instructions), Data "
    "controls (web search, photos, location, exporting or deleting chats). Text size follows "
    "the phone; the app picks the AI model. A style asked for here (casual, no emoji, another "
    "language) is no setting: just write that way."
)

# Chat only reads to-dos (owner, 2026-11-27): a model still offered "Want me to set a
# reminder?" and wrote "I've added it" with nothing saved.
TODO_IN_APP_HINT = (
    TODO_CHANGE_RULE + " Answer questions about their to-dos from the ones in this prompt."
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
