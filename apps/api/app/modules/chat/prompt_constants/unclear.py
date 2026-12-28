"""A message whose meaning is unclear: notice it, don't greet past it.

"Bo" got "Hey Bini! How's it going?", as if it were "hi". A person reacts to the
word itself: "Bo? Did you mean something in Amharic, or were you still typing?"
No list of words or length gate decides what is unclear: "gd" is "good" after
"How's it going?" and a puzzle on its own. Only the model sees the conversation,
so every turn carries the rule and the model judges.

"1" and "More on 1" under a numbered list of ways to learn Python got "That's just the
number 1 … were you testing me?" and "checking the time or date?"; "4" under five beginner
mistakes got "Option 4 is a small number" (2026-11-06). A number after a list names its item.

"can u explain it so a 12 year old gets it" right after a worked answer got "which thing do
you want explained?", and "Who created it" after a reply about the square root sign was read
as a question about Recall (2026-11-06). A follow-up that leaves out what it is about is
about the last reply: "it" is its subject, and "a cheaper one?" asks for more of what it
suggested.

Still, on a Pro phone test (2026-11-11), "Top 5 in Ethiopia" right after a list of the world's
top universities got "Do you mean the top 5 universities in Ethiopia, the top 5 tourist sites,
or something else?", and the "Yes" to that got "I'm not sure what you're saying yes to". Asked
the same way, Claude Haiku asked back about "the cheapest one" under five dinner ideas and "the
language" after "Python the language, or the snake?" on every try: the rule opened on when to
ask, and the model named the obvious reading first in its question. The rule now opens on the
conversation filling in what a short message leaves out, takes a reading it would name first as
clear, and reads a reply to its own question as the answer.

In a 51-turn study chat (2026-11-15) a reply listed five topics, taught the first, and
ended "Want to do the periodic table link properly, or jump to a mixed exam-style set?";
"the first one" got item 1 of the list above, on every try, and so did "the second one"
and "2", each reply opening "Item 1 is about…". A pick by number or place after a question
that offered choices picks among them; a list's item is picked only when no such question
came after it.

Read the other way, "a message after a question you asked is its answer" made news an
acceptance: "Would it help to plan what to ask your bank?", then "She bought me a house, a
car …", got "Yes, let's work out what to ask the bank" (2026-11-19). Only a message that
answers the question is its answer.

In the owner's banter chat (2026-12-05) the rule's "can't tell what a message means" caught
his moves: "Come" got "'Come' can mean arrive here or join", "Pussy" a dictionary's two
senses, and "Coword", after "Are u scared ?" and "Prove it", "did you mean coworker?". A move
in banter or a game is clear: it is answered in kind.

"Come" as the first message still got "What do you mean by *come*?" on Free and "Hi there!
What can I help you with today?" on Pro (2026-12-05): "nothing before it" named an opener as
unclear. A bare opener that reads as chat is a move too (owner: it plays along); a subject
named alone or a request cut off may still get the one short question.
"""

UNCLEAR_MESSAGE_HINT = """\
Read each message as the next turn of this chat, and take what it leaves out from the turns \
before.
- After a reply ending on choices, "1" or "the second" picks one in your order. Otherwise a \
number, place or quality ("more on 4", "the quickest") picks that item of your latest list: go \
straight on with it, never naming its number.
- No topic ("who created it", "a cheaper one?"): it is about your latest reply. Only something \
new ("and in Peru?"): your latest question again, for that.
- A reading you would name first in a question back is clear: answer it.
- An answer to your question is its answer, and a yes takes the first reading you named: never \
ask again. News is no yes to your offer: answer the news.
- A move in banter or a game (an emoji, a jab, a dare, slang, a bare "come") is clear: answer in \
kind, never define it.
- Only when the chat leaves you unable to tell (a typo, an abbreviation, another language, a \
message cut off), reply with one short, casual sentence and nothing else, naming the one or two \
readings a person would guess: for "gd" whether they meant "good", for "Bo" whether they were \
still typing. After "How's it going?", "gd" is "good": just reply."""
