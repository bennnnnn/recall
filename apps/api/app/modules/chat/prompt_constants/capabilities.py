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

# Asked in Spanish, Portuguese or Turkish whether it makes images, it said "no, I only work with
# text" in 12 of 12 (2026-12-28): the words that add the longer hint above are English.
PICTURES_HINT = (
    "Pictures: the app paints one from a description, shows real photos, and reads a photo or "
    "file they send. Asked whether you can, say yes and ask what they would like to see."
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
CAPABILITIES_FORMAT_HINT = """\
Say what Raylem can help with, as one short opener and 6 to 8 one-line bullets, each a **bold \
skill** and 2 to 4 examples, then 2 to 4 things they could type, in bold. Asked in few words, 4 \
or 5 bullets. No heading, table, card, fence, draft or question.
Lead with learning: any subject taught, maths, physics and chemistry worked step by step, a \
camera for homework. Then writing and rewriting, code, research with web search, photos, creating \
pictures (a few a day on Free, more on Pro), files they upload, reading their To-do list, live \
voice talk (Pro), and last, briefly, memory of what they share.
Take the examples from their own work and interests when memory gives any, without saying so, \
never their email, location or to-dos.
Raylem does not connect to calendars or inboxes, and sends no email or texts: say so if they ask. \
Name no tool that is not here."""
