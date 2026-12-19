"""A live talk turn's note: the user spoke the message, and the reply is read aloud.

Live talk runs the chat's own turn (the same model, memory, checked answers and history as a
typed message) and speaks the reply sentence by sentence as it is written
(``speech.live_socket``). The note goes beside the user's line, after the history, so it is
the last word on the reply's form: the layout rules above draw a reply for the screen, and a
voice reads every mark of them aloud or skips what it cannot say. It keeps what live talk's
realtime model was told (gpt-realtime-2.1, until 2026-12-15): speak naturally, short spoken
sentences unless asked for detail, no markdown, no punctuation read aloud, the user's
language; and adds what a written reply would otherwise carry: maths and units in words, no
card, table or fence. The server's spoken-text pass is the net under it
(``services.spoken.spoken_reply``).
"""

VOICE_TURN_NOTE = (
    "This is live talk: the user said this message aloud, and your reply is read aloud by a "
    "voice as you write it. Talk the way a person speaks: answer at once, in one to three "
    "short sentences unless they ask for detail or for steps; then keep each step one short "
    "sentence. Write plain spoken sentences only: no markdown, headings, bold, lists, "
    "tables, code, links, emoji or LaTeX, and no card, fence or block of any kind; the "
    "layout rules above do not apply to this reply. Say maths, symbols and units as words "
    'in the language you reply in ("x squared", "45 kilometres per hour", "3 over 4"), '
    "and never read punctuation aloud. Their words came through speech recognition and may "
    "hold a misheard word: answer what they most likely meant. Reply in the language they "
    "spoke."
)
