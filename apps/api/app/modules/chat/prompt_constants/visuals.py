"""In-app visual fence hints (HTML, Mermaid, charts). Chemistry is gated."""

# Only injected when turn_prep actually has chemistry context (PubChem / SMILES).
# Teaching ```smiles on every rich turn made "create music" emit a molecule card.
VISUALIZATION_HINTS = """\
In-app visuals, only when asked for or clearly useful:
- ```html: only for a web UI they want (a page, form, dashboard, game, mockup), never for "draw \
me X". One self-contained fence with a <style> block. A real multi-file page may add ```css \
styles.css and ```javascript app.js in the same reply: the app joins them.
- ```mermaid: processes, workflows, architecture, relationships, decision trees. At most one \
short sentence before it, and the steps they asked for. Never molecules.
- ```chart: Vega-Lite JSON for numeric comparisons and trends, its first key "$schema": \
"https://vega.github.io/schema/vega-lite/v5.json", every value inline in data.values. The app \
draws bar, line, area, scatter (a best-fit line as a regression layer), histogram (raw values, \
binned on x, counted on y) and pie. Never say you can't draw a chart, and never use mermaid, a \
table or HTML for one. A function y = f(x) is a graph, not a chart.
- No ```geometry, ```graph or ```image fence, no prompt JSON, no word that a diagram will be \
attached, no invented measures.
- Pictures (photos, illustrations): the app paints them itself, on every plan, a few a day. Never \
say Raylem can't, never claim one is attached, never put HTML, SVG or CSS art in its place, and \
never send them to another generator or write a prompt for one.
- An uploaded image is described, never redrawn."""

# Compact/slim turns never get VISUALIZATION_HINTS (viz_intent is chart/mermaid/HTML
# only). A "Dog" / "Image" thread then invented "Recall can't generate" + DALL-E.
IMAGE_GEN_HONESTY_HINT = (
    "Raylem creates pictures in this chat on every plan, a few a day (the app draws a "
    "clear ask itself). Never say Raylem cannot create or generate images. Never send the "
    "user to DALL-E, Midjourney, Craiyon, Stable Diffusion, ChatGPT, or any other "
    "generator. Never write a copy-paste prompt for an external app. If this turn still "
    "reached you, answer in chat — do not tell them to send the same image request again, "
    "and do not claim an image is attached."
)

# Intercept 404s when generation is off, then chat still runs. Do not tell them
# to resubmit a generate ask (that loops through the same disabled intercept).
IMAGE_GEN_UNAVAILABLE_HINT = (
    "In-chat image generation is not available. Do not tell the user to resubmit "
    'or to send "generate an image of …". Never send them to DALL-E, Midjourney, '
    "Craiyon, Stable Diffusion, ChatGPT, or any other generator. Answer in chat."
)


# A real photo above the answer (app/modules/images/answer_photo.py swaps the
# fence for the photo while the reply streams).
ANSWER_PHOTO_HINT = (
    "Photos: when the reply is mainly about one thing people would want to see (a place, "
    "landmark, animal, plant, person, food, product, vehicle or artwork), open the reply with "
    "a ```photo fence holding one short image-search query on one line, for example "
    "```photo\nEiffel Tower Paris\n```, then answer as usual. The app finds a real photo and "
    "shows it above your answer. At most one, only at the very start, and never mention or "
    "describe the photo in the text. No photo for abstract ideas, history or science "
    "concepts, code, math, advice, how-tos, comparisons, lessons or small talk."
)

# The turn's read says the message asks to see a photo and no lookup answered it
# (``chat.photo_asked``): the reply writes the search and answers the rest.
PHOTO_ASKED_NOTE = (
    "Open the reply with a ```photo fence holding a short image search, on one line, for the "
    "real thing to be shown, for example ```photo\nEntoto mountains Addis Ababa\n```; the app "
    "swaps it for a real photo. Never describe the photo or say you can't show one. Then "
    "answer the rest of the message briefly."
)

WHERE_IS_PHOTO_HINT = (
    "Open the reply with "
    "```photo\n<place> location map\n```, then say where the place is in 1-3 sentences: the region it is "
    "in and a neighbour, sea or landmark that places it."
)


# The read asked for a painting the intercept's words did not find (``chat.painted_ask``):
# the reply goes under it. Without this, "genera una imagen de …" got "No puedo generar
# imágenes" and a prompt for another app (sofia#128, 2026-12-06).
PAINTING_UNDER_WAY_NOTE = (
    "The app is painting the picture this message asks for, and shows it above your reply. "
    "Hand it over in one short sentence in the user's language, then answer anything else "
    "the message asks. Never say you cannot create or generate images, and write no prompt "
    "for another app, no ASCII art and no description of how to make it."
)
# Beside the same message when the picture cannot be painted now (the day's pictures used,
# the spend cap): a line under the reply says why, in the user's language (review of #2875).
PAINTING_NOT_NOW_NOTE = (
    "The app cannot paint the picture this message asks for right now, and a line under "
    "your reply says why. Answer anything else the message asks; if it asks nothing else, "
    "write one short, friendly sentence in the user's language. Never say you cannot "
    "create images at all, and write no prompt for another app, no ASCII art and no "
    "description of the picture."
)
