"""The opening of a reply in plain words, as the answer-ready push shows it."""

from __future__ import annotations

import pytest

from app.modules.notifications.reply_opening import reply_opening


@pytest.mark.parametrize(
    "reply, opening",
    [
        ("## Lisbon\n\n**Yes**, the night train runs daily.", "Yes, the night train runs daily."),
        (
            "Use `sorted()`:\n\n```python\nsorted(xs)\n```\n\nIt returns a list.",
            "Use sorted(): It returns a list.",
        ),
        ("| a | b |\n|---|---|\n| 1 | 2 |\n\nThe table shows it.", "The table shows it."),
        ("See [the docs](https://example.com) 🎉.", "See the docs."),
        ("The answer is $x^2 + 1$.", "The answer is x^2 + 1."),
        ("", ""),
        ("```python\nprint(1)\n```", ""),
        # A bold span the cut splits in two is still one pair (review of #3145).
        (
            "**Yes, you can bring a laptop on the plane, but it must be in your carry-on bag.**"
            " Here is why.",
            "Yes, you can bring a laptop on the plane, but it must be in your carry-on bag."
            " Here is why.",
        ),
        # A list or a quote after the first line shows no marks (review of #3145).
        (
            "Here are three tips:\n\n- **Pack light**: only a carry-on.\n- Bring water.",
            "Here are three tips: Pack light: only a carry-on. Bring water.",
        ),
        ("Two ways:\n\n* Walk.\n* Take the bus.", "Two ways: Walk. Take the bus."),
        ("He said:\n\n> Be early.\n> Bring ID.", "He said: Be early. Bring ID."),
        # A picture's marker is no words; a reply of pictures alone has no opening.
        (
            "[Image: /attachments/6f1c2d3e-0000-4000-8000-000000000000/file]\n\n"
            "The Eiffel Tower is 330 m tall.",
            "The Eiffel Tower is 330 m tall.",
        ),
        ("[Image: /attachments/6f1c2d3e-0000-4000-8000-000000000000/file]", ""),
        # A rule between a reply's parts, and a setext heading, are no words.
        (
            "It is sunny and 20 degrees today.\n\n---\n\nIt is 3 pm in Tokyo now.",
            "It is sunny and 20 degrees today. It is 3 pm in Tokyo now.",
        ),
        ("Overview\n========\n\nThe train runs daily.", "The train runs daily."),
        # LaTeX as a student types it; a lone letter loses its dollars, money keeps its own.
        (
            "Let $x$ be the number of apples, and $y$ the pears.",
            "Let x be the number of apples, and y the pears.",
        ),
        (
            "**Answer:** $\\alpha = 30^\\circ$ is the angle at the base.",
            "Answer: α = 30° is the angle at the base.",
        ),
        ("It costs $5 and $10 here.", "It costs $5 and $10 here."),
        # Written as a student types it (``latex_markup.without_markup``).
        ("It is $\\frac{1}{2}$ of the cake.", "It is (1/2) of the cake."),
        ("The angle is $30^\\circ$ here.", "The angle is 30° here."),
        ("The side is $\\sqrt{2}$ metres.", "The side is sqrt(2) metres."),
        # A fence's own lines are code, never a heading or a rule; the words after it stay.
        (
            "Here's the config:\n\n```yaml\n---\nname: app\nsecret: abc\n```\n\nSave it as app.yml.",
            "Here's the config: Save it as app.yml.",
        ),
        (
            "Run this:\n\n```python\nprint(1)\n```\n---\n\nThat prints one.",
            "Run this: That prints one.",
        ),
        ("Title\n=\n\nThe train runs daily.", "The train runs daily."),
        # Marks inside a word are code or a name, never a bold left open.
        ("In Python, `2**3` is 8.", "In Python, 2**3 is 8."),
        ("Open my__notes.txt first.", "Open my__notes.txt first."),
        # The whole heading line is left out, a numbered one too.
        (
            "## 1. Overview\n\nThe answer is that trains run daily.",
            "The answer is that trains run daily.",
        ),
        # A dollar that is no maths stays a dollar: escaped, a price range, plain money.
        (
            r"The payment is about \$773, and you pay \$278,280 in all.",
            "The payment is about $773, and you pay $278,280 in all.",
        ),
        (r"It costs \$12.50 a month.", "It costs $12.50 a month."),
        ("Try Cafe Rio ($$) or Bistro Lux ($$$).", "Try Cafe Rio ($$) or Bistro Lux ($$$)."),
        ("It costs $5 and $10 more.", "It costs $5 and $10 more."),
        ("The answer is $$\\frac{1}{2}$$ of it.", "The answer is (1/2) of it."),
        # A code span's words as written, its marks never read as bold.
        ("Define `__init__` on the class.", "Define __init__ on the class."),
        ("Use `**kwargs` for named ones.", "Use **kwargs for named ones."),
        ("Set `$HOME` first.", "Set $HOME first."),
        # A bare link keeps its site; a markdown link its words.
        (
            "Yes. You can visit https://example.com/page for details.",
            "Yes. You can visit example.com for details.",
        ),
        ("See the docs (https://www.python.org/3/library).", "See the docs (python.org)."),
        ("Read [the guide](https://x.com/a) first.", "Read the guide first."),
        # An address with brackets in pairs, bare or in a markdown link.
        (
            "See https://en.wikipedia.org/wiki/Mercury_(planet) and it is small.",
            "See en.wikipedia.org and it is small.",
        ),
        (
            "Read [Mercury](https://en.wikipedia.org/wiki/Mercury_(planet)) for more.",
            "Read Mercury for more.",
        ),
        # Maths in dollars with no LaTeX mark, by pandoc's rule; money stays money.
        (
            "First isolate $x$. The expression $2x + 3$ is equal to $7$, so x is 2.",
            "First isolate x. The expression 2x + 3 is equal to 7, so x is 2.",
        ),
        (
            "The vertex is at $(2, -3)$ and $f(x)$ falls to $-5$ there.",
            "The vertex is at (2, -3) and f(x) falls to -5 there.",
        ),
        ("Prices run $5-$10 a night.", "Prices run $5-$10 a night."),
    ],
)
def test_the_opening_is_plain_words(reply, opening):
    assert reply_opening(reply, min_chars=120) == opening


@pytest.mark.parametrize(
    "reply, opening",
    [
        # A command no reader writes as a sign ends the opening before its sentence (review
        # of #3145): the push never shows LaTeX source.
        ("The integral is $\\int_0^1 x^2\\,dx = \\frac{1}{3}$, by the power rule.", ""),
        ("Good question. The sum is $\\sum_{k=1}^n k$.", "Good question."),
        ("Take $\\vec{v}$ along the slope.", ""),
        # A card's line, which the splitter wraps in "\(…\)" and ``spoken`` empties of its
        # commands ("x^2 dx = x^3/3 + C" is false maths), ends the opening too.
        (
            "Good question.\n\n```answer\n\\int x^2\\,dx = \\frac{x^3}{3} + C\n```\n\nThat is it.",
            "Good question.",
        ),
        ("$$\\int x^2\\,dx = \\frac{x^3}{3} + C$$\n\nThat is the answer.", ""),
        # An escaped brace or a script left in braces is LaTeX source too.
        ("Good question. So $x = \\{1, 2\\}$ holds.", "Good question."),
        ("Good question. Then $e^{x^{2}}$ grows fast.", "Good question."),
        # A sentence cut at a clause before the LaTeX is no opening (review of #3145).
        (
            "To find the area under this curve, we evaluate $\\int_0^1 x^2\\,dx$ and get one third.",
            "",
        ),
        ("Integrate:\n\n\\[\\int x^2\\,dx = \\frac{x^3}{3} + C\\]\n\nDone.", ""),
        # A braced script is written as typed (review of #3145).
        (
            "The answer is $x^{2} + 1$, which you get by squaring.",
            "The answer is x^2 + 1, which you get by squaring.",
        ),
        ("We need $x_{1}$ and $x_{n+1}$ here.", "We need x_1 and x_(n+1) here."),
        # Prose between two dollars is text on the phone, and in the push
        # (``inline_maths.maths_spans``, the phone's pairing).
        ("The price is $5 per kg$ today.", "The price is $5 per kg$ today."),
        ("Type $hello world$ to start the game now.", "Type $hello world$ to start the game now."),
        ("Paths like `C:\\Users\\me` are code.", "Paths like C:\\Users\\me are code."),
    ],
)
def test_the_opening_never_shows_latex_source(reply, opening):
    assert reply_opening(reply, min_chars=60) == opening


def test_the_opening_stops_once_long_enough():
    reply = " ".join(f"Sentence number {n} is here." for n in range(2_000))
    opening = reply_opening(reply, min_chars=60)
    assert 60 <= len(opening) < 120
    assert opening.startswith("Sentence number 0 is here.")


def test_a_reply_that_opens_on_a_long_code_block_has_no_opening():
    reply = "```\n" + "x = 1\n" * 2_000 + "```\nDone."
    assert reply_opening(reply, min_chars=120) == ""


def test_an_opening_cut_inside_a_bold_span_shows_no_marks():
    reply = "**Yes, you can bring a laptop on the plane, but it must be in your carry-on bag.**"
    opening = reply_opening(reply, min_chars=20)
    assert "*" not in opening
    assert opening.startswith("Yes, you can bring a laptop")


def test_a_reply_cut_at_the_reading_limit_never_ends_on_half_a_sentence():
    reply = (
        "```\n" + "x = 1\n" * 658 + "```\n" + "Here is how it works: the loop adds one each time."
    )
    assert len(reply) > 4_000
    # Only half its sentence is read, so nothing worth showing is left.
    assert reply_opening(reply, min_chars=120) == ""


# Review of #3145: maths is unwrapped only where the phone's reader finds it, and markdown
# escapes read as the phone draws them.
@pytest.mark.parametrize(
    ("reply", "opening"),
    [
        # Price tiers are no maths, with emphasis between them too.
        (
            "- **Cafe Rio** ($$): _cozy_ tacos.\n- **Bistro Lux** ($$$): fine dining.",
            "Cafe Rio ($$): cozy tacos.",
        ),
        (
            "- **Cafe Rio** ($$): *tacos* here.\n- **Bistro Lux** ($$$): fine dining.",
            "Cafe Rio ($$): tacos here.",
        ),
        # A display formula with no LaTeX in it is still maths.
        ("So $$(a+b)(a-b)$$ is the product. Next.", "So (a+b)(a-b) is the product."),
        ("Use my\\_file\\_name here. It is fine.", "Use my_file_name here."),
        ("Press \\* to continue. Then wait.", "Press * to continue."),
        ("Item \\#1 is done. Good.", "Item #1 is done."),
        # Code shows its backslash.
        ("Run `a\\_b` now. Ok then.", "Run a\\_b now."),
        ("Run `echo \\$HOME` now. Ok then.", "Run echo \\$HOME now."),
        ("Go to <https://example.com> now. Ok.", "Go to example.com now."),
    ],
)
def test_the_opening_reads_maths_and_escapes_as_the_phone_draws_them(reply, opening):
    assert reply_opening(reply, min_chars=10) == opening


# Review of #3145: lines that end on no mark are not run into one line.
@pytest.mark.parametrize(
    ("reply", "opening"),
    [
        (
            "Here's a plan for your week:\n- Wake at 7 every day\n- Study maths for two hours\n"
            "- Go for a run in the evening",
            "Here's a plan for your week: Wake at 7 every day; Study maths for two hours",
        ),
        (
            "## Kinetic energy\n\n**Given:** m = 2 kg, v = 3 m/s\n\n**Find:** KE\n\n**Answer:** 9 J",
            "Given: m = 2 kg, v = 3 m/s; Find: KE; Answer: 9 J",
        ),
    ],
)
def test_the_opening_keeps_lines_apart(reply, opening):
    assert reply_opening(reply, min_chars=60) == opening
