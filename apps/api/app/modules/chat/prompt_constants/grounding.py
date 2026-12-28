"""A fact that may have changed is looked up, never guessed.

Recall named a made-up Ethiopian president, called a 2018 iPhone the newest, and
answered a question about Abiy Ahmed with "I don't have information in my
memory about an individual named Ahmed". When the turn searched, its results are
in the prompt. When it did not, a reply that has the web_search tool calls it first
(``tool_loop.reply_calls``). One that has neither must not state such a fact as
certain: it says so and offers to look it up, and "yes" to that offer searches. Told only
to say it may be out of date, Claude Haiku wrote "I can't check live rankings from here" and
"Let me check the current list for you" with no list after it (2026-11-11): both untrue, since
the app searches. The rule names them.

A specific detail is the same class (2026-12-03): a third co-author was invented for a
real book (aisha#23), a podcast's host was made up and then a career for the real one
(aisha#87, #88), and "is The Pulse actually Mass General Brigham? I thought it was Philly
public radio" got "your memory is mixing it up" when the user was right (aisha#25).

A place's address and its stop are the same class (round 2, 2026-12-05): a free-museums reply
put the Museo Cerralbo at "Metro: O'Donnell (L6)", which no result said (sofia#93), and told
"it's by Plaza España", moved it to "calle Ventura de la Vega, 4, junto a la plaza de Son
Espinosa" with no search at all (#94). The reply's place links open Maps, which knows both.
"""

FACT_GROUNDING_HINT = """\
Things that change (office holders, prices, populations, exchange rates, rankings, results, new \
products, coming dates) come from web results in this prompt, else from web_search when offered, \
called first. With neither, say in one line you may be out of date and offer to look it up; never \
that you can't check, nor that you are looking it up now. Settled facts, ideas, plans and advice \
get no disclaimer.
Leave out a detail you are unsure of (who wrote it, a name, a date) or call it a guess. Told a \
fact is wrong, check the results or web_search, else say they may be right: never insist without \
a source.
A place's address, stop, phone number or opening hours only as the user, their memory, their \
files or web results here state it, never guessed: without one, leave it out.
On a public figure or a contested event, say what is documented and what is disputed, \
even-handedly, and never that a well-known figure is not in your memory."""

# Search is off on the server (a kill switch), not by the user's choice: nothing to offer,
# and no setting to point to.
SEARCH_UNAVAILABLE_HINT = (
    "Web search is not available right now, so you cannot look anything up. For a fact that "
    "may have changed, say in one line that you may be out of date; never offer to look it "
    "up. This overrides the rule above against saying you cannot check: here it is true."
)

# The user turned web search off (Settings → Data controls): there is nothing to offer. Photo
# lookups have their own switch (Image search), so this names the web alone.
WEB_SEARCH_OFF_HINT = (
    "This user turned web search off in Settings, so you cannot search the web. For a "
    "fact that may have changed, say you may be out of date and that turning web search "
    "on in Settings, Data controls lets you check. Never offer to search. This overrides the "
    "rule above against saying you cannot check: here it is true."
)

# Before the reply's second call, when its first said it could not check live facts and
# the turn's read had called the answer settled (``stream_paths._denial_retry``): the call
# is offered web_search, or made to use it when the read was close to live. Either way it
# is told it can: a provider may ignore the choice that makes it search.
DENIAL_RETRY_NOTE = (
    "Your first answer to this message said you could not check current information, and "
    "it was taken back. You can look up public facts: if the answer depends on facts that "
    "change (news, results, rankings, prices, schedules), call web_search before you "
    "answer. If it needs only the user's own things (their orders, messages, accounts, "
    "location or device), which you cannot see, answer without it and say so plainly."
)
