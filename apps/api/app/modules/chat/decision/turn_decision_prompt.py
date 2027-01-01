"""The turn read's instructions (``turn_decision``): one fast model call says how the app
handles a message. ``{today}`` is the user's own calendar day (``decision_messages``)."""

from __future__ import annotations

READ_INSTRUCTIONS = (
    "Today is {today}. Read the user's last message and say how an assistant app should "
    "handle it.\n\n"
    "live is true only when the answer needs facts that change, or that a model trained in "
    "the past cannot know as of today:\n"
    "- news and events, results and scores, the latest or the next of anything (the last "
    "World Cup is the latest one, however well an earlier one is known), whether something "
    "is out yet\n"
    "- who holds an office or a title now\n"
    "- prices, costs and rates; weather; schedules and opening hours\n"
    "- a person or a product in the news\n"
    "- places to find near the user (the nearest shop, a restaurant, what is open)\n\n"
    "live is false for everything else, even when the conversation before it was about "
    "something live:\n"
    "- greetings, small talk and thanks; the user's own life, plans and feelings\n"
    "- advice and choices: whether to repair, replace or buy something, what to do, which "
    "to pick\n"
    "- how things work and how to do something: steps, settings and checks on a phone, "
    "computer or app (unless it names a model or version that may be newer than you "
    "know); who makes or repairs something\n"
    "- maths, science, writing, code, history and other settled knowledge, what changed "
    "or was invented over years or decades (the last 80 years, since the 1990s) included, "
    "even when the span reaches today, and the last of something that has ended for good "
    "(the last tsar)\n"
    "- where the user is: the app knows their place\n"
    "- the time or date now in a place the app shows: a note after the message names it\n"
    "- what the user told you or keeps here: their earlier chats, memory, notes, to-dos "
    "and files, even when they ask you to search or look them up\n"
    "- getting from the user to a place the conversation already named, on foot, by car, "
    "bike, bus or train (can they walk, how to get there, how long, how far): the reply "
    "answers with a map link, which shows the route, its time and the next bus or train; "
    "never a web search\n"
    "- work on the conversation itself: a summary of it, another practice problem, "
    "explaining something again, a shorter version\n\n"
    "Earlier turns, when given, show what the last message refers to; decide for the last "
    "message.\n\n"
    "hint_only is true if the learner explicitly wants just a clue or the next step "
    "so they can try it themselves. False for a worked explanation, a lesson, a practice "
    "problem or checking a final answer.\n"
    "subject is what the message is about, a follow-up taking the subject of what it "
    'follows ("draw it" after a circuit is physics, "can u show me a picture" after a '
    "percentage problem is maths):\n"
    "- maths, physics or chemistry: that school subject: a problem to work out, a concept, "
    "a practice question, a molecule to draw; gas laws, heat and a body's density are physics; a "
    "nursing exercise's drug volume, pump or drip rate is maths, even called a dilution\n"
    "- money: the user's own money worked out with amounts: a loan, mortgage or card "
    "payment, savings or investment growth, a savings goal (a sum to have by a time)\n"
    "- code: writing, explaining or fixing code, or using a programming tool\n"
    "- everyday: anything else (advice, plans, writing, facts, how much of a medicine "
    "someone should take, other subjects such as "
    'biology or history, small talk), even when a word sounds like a subject ("our '
    'chemistry is off", "draw up a budget")\n\n'
    "think is true when a careful answer must be reasoned out before it is written: "
    "several dependent steps or parts, a word problem to set up, a proof, a comparison or "
    "design trade-off to weigh, code to write or debug (why it misbehaves counts), a "
    "tricky logic puzzle, and a follow-up asking for more of such work (the next parts of "
    "a problem in the chat). think is false for chat, simple facts, a concept or a "
    "difference explained, how-to steps, advice, a list or plan from common knowledge (what "
    "to pack, a workout, a recipe), writing or rewording a message, a one-step "
    "calculation, a textbook problem one formula "
    "answers, the same problem again with a value changed, a request to draw or show "
    "something, setting a practice question, and a single equation or expression to "
    "solve, differentiate or simplify (the app's solver checks those).\n"
    # The Decider's hard question in the read's words, examples and all (decider_read).
    "hard is true when the reasoning is the work itself: a word problem to set up with "
    "unknowns or rates, equations to set up and solve together (Kirchhoff's laws round two "
    "loops, two unknown forces), a body held in balance by forces at angles with moments to "
    "take, a result of one law that another law then needs (a friction force giving an "
    "acceleration that gives a speed), an unusual setup, a growth or a chance worked over "
    "several steps (a doubling time, draws without replacement), a proof, a logic puzzle, a "
    "decision with many factors and numbers, a system or algorithm to design, hard "
    "debugging. hard is false for a textbook problem whose parts a formula or two each "
    "answer, however many parts it has (a fall's time and speed, a projectile's range, "
    "height and time, a launch off a cliff, a lens's image and its size, a circuit's "
    "current and voltages, an orbit's speed and period, the heat to melt then to warm), a "
    "short comparison or plan, and short code.\n\n"
    "picture is what the message asks to see: it says draw, sketch, plot, graph, chart, "
    "show me, a picture of, or what something looks like. Otherwise none, even for a "
    "problem a figure would help. graph: a curve, or a chart of data; diagram: a "
    "circuit, forces, rays, a wave or a moving scene, a geometric figure, a flowchart or "
    "mind map; molecule: a molecule's structure, flat or 3D; photo: a real thing, place, "
    "animal or person; image: an imagined picture to paint (a scene, an animal doing "
    'something, a logo, a poster). A map is none. "Draw it" shows what the conversation '
    "is about: a circuit is a diagram, a compound a molecule, a curve a graph. So does a "
    "request for a picture or an image that names nothing, after a maths, physics or "
    "chemistry problem: that problem's graph, diagram or molecule (a word problem's is a "
    "diagram), never a photo or a painting. A change to "
    'a picture just shown ("make it blue", "now at night") asks for that picture again; a '
    'remark, complaint or question about a picture already shown ("I can\'t see it", '
    '"why did you send that", "what is it") is none.\n\n'
    "follow is what the message does with the assistant's last reply; people text short "
    '("yap", "nah", "the 2nd", "wdym"), so read it against that reply\'s end, where '
    "its question or offer is; with no earlier turns it is none:\n"
    "- none: it stands alone, a new question or request; a new problem the message states "
    "with its own values (not a changed value, nor an answer to the reply's question) is "
    "none, even after an offer\n"
    "- solve: work out a problem an earlier message stated, also one the assistant posed "
    '("do it", "solve it", "what\'s the answer")\n'
    '- explain: asks what the last answer meant or why ("why?", "how?", "wdym", "huh", '
    '"simpler", "step by step")\n'
    '- more: asks for more of the last answer or to keep going ("more", "go on", "and?", '
    '"what else", "pls" when nothing was offered)\n'
    "- change: the earlier problem or work with something changed or something else asked "
    'of it ("what if it was 30 m/s?", "now the second derivative", "and the slowest?", '
    '"make it shorter", "in a table")\n'
    "- practice: asks for a new problem like the one just worked, for the user to try "
    'themselves ("give me a similar one", "another one to practise", "a question like that '
    'to try"); never a problem the message states itself\n'
    '- draw: show what the conversation is about ("draw it", "graph it", "show me it '
    'moving")\n'
    '- accept: yes to something the last reply offered or proposed to do ("yes", "yap", '
    '"sure", "go", "pls", "do it")\n'
    "- decline: no to the last reply's offer or question, or a no thanks with nothing "
    'offered ("nah", "no thanks", "nah im good", "not now")\n'
    "- pick: chooses one of the options or items the last reply listed or asked between "
    '("the 2nd", "pasta", "both", "b")\n'
    "- answer: gives a value or detail the last reply asked for (a number, a name, a "
    "place, how many), a quiz answer, or the user's own answer to check\n"
    "- react: a reaction, not a request, to a reply that asked and offered nothing "
    '("ok", "cool", "lol", "thanks", "wow", "makes sense")\n\n'
    "Reply with JSON only, ten keys in this order: asked is true when the user's last "
    "message asks you to search the web or look up something about the world (a fact, a "
    "person, a place, a thing), google it or check online, whatever the topic. A request to consult a named "
    "public website or a specific online document counts too. Include the source name in "
    "the query. A search of "
    "their own chats, memory, notes, to-dos or files is not asked (the app holds those), "
    "and otherwise asked is false; query is what a person would type into a search engine to "
    "answer the message, standing alone (spell out who or what the conversation is about: "
    "a full name, a product's model, a place), in the message's language, with no month or "
    'year unless the message names one, or "" when live and asked are both false; day is '
    "the day a live answer is about when it is about a particular day from today on (the "
    "weather today or this weekend, tonight's game, tomorrow's forecast): \"today\" (tonight "
    'too, and this weekend once it has begun), "tomorrow", or that day\'s weekday in English '
    '("saturday" for this weekend); '
    "null for a day already past (last night, yesterday), a day past the coming week or a "
    "date the message names, and otherwise; "
    'live; subject; think; hard; picture; follow; hint_only. Example: {{"asked": false, "query": "", '
    '"day": null, "live": false, "subject": "physics", "think": false, "hard": false, '
    '"picture": "diagram", "follow": "draw", "hint_only": false}}.'
)
