"""A chat that is only maths is named by what is asked, never by a copy of the maths."""

import re
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.validation import (
    LOCALE_NAMES,
    normalize_chat_title,
    normalize_stored_chat_title,
)
from app.modules.attachments.markers import image_marker
from app.modules.chat import title_maths, titles

PHOTO = image_marker("11111111-1111-1111-1111-111111111111")


@pytest.mark.parametrize(
    ("message", "title"),
    [
        ("3x=3", "Solving 3x = 3"),
        ("$3x^{2}-2x=8$", "Solving 3x² - 2x = 8"),
        ("x²-4>0", "Solving x² - 4 > 0"),
        ("y=2x+1", "Equation y = 2x + 1"),
        ("y+y", "Simplifying y + y"),
        ("2+2=4", "Checking 2 + 2 = 4"),
        ("3+4=", "Calculating 3 + 4"),
        ("5!", "Calculating 5!"),
        ("sin(30)", "Calculating sin(30)"),
        ("2x+3y=7, x-y=1", "System of equations"),
        ("x+y=10\nx-y=2", "System of equations"),
        ("2x=4\n3x=9", "System of equations"),
        ("1 < x < 3", "Solving 1 < x < 3"),
        ("$\\begin{cases}{x+y=2}\\\\{x+t=3}\\end{cases}$", "System of equations"),
        ("$\\frac{d}{dx}x^{3}$", "Finding a derivative"),
        ("$\\int_{0}^{2}x\\,dx$", "Finding an integral"),
        ("$\\lim_{x\\to 0}x+2$", "Finding a limit"),
        ("$\\sum_{n=1}^{3}n$", "Maths calculation"),
        ("$\\sqrt{x+1}=3$", "Solving √(x + 1) = 3"),
        ("$\\frac{d}{2}=3$", "Solving d/2 = 3"),
        ("$\\theta +1=2$", "Solving θ + 1 = 2"),
        ("θ + 1 = 2", "Solving θ + 1 = 2"),
        ("$\\frac{d^{2}}{dx^{2}}x^{3}$", "Finding a derivative"),
        ("$x^{2}y+xy^{2}$", "Simplifying x²y + xy²"),
        ("E=mc^2", "Equation E = mc²"),
        ("F = ma", "Equation F = ma"),
        ("xy + xy", "Simplifying xy + xy"),
        ("x!=2", "Solving x ≠ 2"),
        ("x^{10}", "Simplifying x¹⁰"),
        ("0 < sin x < 1", "Solving 0 < sin x < 1"),
        ("n!", "Simplifying n!"),
        ("2±1", "Calculating 2 ± 1"),
        ("2x+3=7, x=?", "Solving 2x + 3 = 7"),
        ("f(x)=2x+1, f(3)=?", "Equation f(x) = 2x + 1"),
        ("a=3, b=4, a+b=?", "Calculating a + b"),
        ("x+y=10, x-y=2, x=?", "System of equations"),
        ("sinh(1)", "Calculating sinh(1)"),
        ("1e-3+2", "Calculating 1e-3 + 2"),
    ],
)
async def test_a_copied_or_missing_title_becomes_what_is_asked(message: str, title: str) -> None:
    words = titles._own_words(message)
    assert titles.fallback_title(message) == titles.ChatTitle(title)
    copied = titles.finalize_generated_title(words, message)
    assert copied is None or copied.text == title
    mocked = Settings(mock_llm_enabled=True, openrouter_api_key="")
    named = await titles.generate_title(mocked, message, "A reply.")
    assert named is not None and named.text == title
    # Saved and shown as made: "Calculating 5!" lost its sign on the way.
    assert normalize_chat_title(title) == normalize_stored_chat_title(title) == title


def test_the_answer_the_model_adds_is_left_out() -> None:
    named = titles.finalize_generated_title("√16 = 4", "$\\sqrt{16}$")
    assert named == titles.ChatTitle("Calculating √16")
    kept = titles.finalize_generated_title("√x = 4", "$\\sqrt{x}=4$")
    assert kept == titles.ChatTitle("Solving √x = 4")


def test_a_worded_sum_keeps_its_question_and_not_the_answer() -> None:
    named = titles.finalize_generated_title("2+2=4", "what is 2+2?")
    assert named == titles.ChatTitle("What is 2+2")


def test_a_long_ask_keeps_its_own_words() -> None:
    ask = "Please graph y=2x+1 and explain how the slope affects the straight line"
    named = titles.finalize_generated_title("y=2x+1", ask)
    assert named == titles.ChatTitle("Please graph y=2x+1 and explain how the")


def test_a_worded_ask_is_named_in_its_own_language() -> None:
    ask = "¿puedes resolver x^2+5x+6=0 y explicarme cada paso por favor, no entiendo nada?"
    named = titles.finalize_generated_title("x² + 5x + 6 = 0", ask, locale="en")
    assert named is not None and named.text.startswith("¿puedes resolver x²+5x+6=0 y")


def test_a_caption_names_the_chat_before_the_file_s_maths() -> None:
    file = PHOTO.replace("[Image", "[File")
    message = f"Summarize this worksheet\n\n{file}\n$\\frac{{x}}{{2}}=3$"
    assert titles.fallback_title(message).text == "Summarize this worksheet"


@pytest.mark.parametrize(
    ("message", "model", "title"),
    [
        ("find the derivative of x^3 + 2x", "x³ + 2x", "Find the derivative of x³ + 2x"),
        ("find the derivative of $x^{3}+2x$", "x³ + 2x", "Find the derivative of x³+2x"),
        ("factor x^2 - 5x + 6 for me please", "x² - 5x + 6", "Factor x² - 5x + 6 for me please"),
        ("Explain why $\\sqrt{2}$ is irrational", None, "Explain why √2 is irrational"),
        ("I got $3\\times 4=12$ is that right", "3 × 4 = 12", "I got 3×4=12 is that right"),
        ("expand $\\frac{x+1}{2}$ for me", "(x+1)/2", "Expand (x+1)/2 for me"),
        ("what is $2\\frac{1}{2}$ as a decimal", None, "What is 2 1/2 as a decimal"),
        ("Explain why $\\pi$ is irrational", None, "Explain why π is irrational"),
        ("what is $\\sqrt{16x}$", None, "What is √(16x)"),
        ("simplify $\\frac{1}{2x}$", None, "Simplify 1/(2x)"),
        ("explain $\\sinh(1)$", None, "Explain sinh(1)"),
        ("solve $2x+3=7$", "2x + 3 = 7", "Solve 2x+3=7"),
        ("what is $12+7$", "12 + 7", "What is 12+7"),
        ("it costs $5 and $10 more", None, "It costs $5 and $10 more"),
        ("is $\\sin\\left(30\\right)$ a half", None, "Is sin(30) a half"),
        ("what is $\\sum_{n=1}^{3}n$ here", None, "Maths calculation"),
    ],
)
def test_the_user_s_own_ask_is_kept(message: str, model: str | None, title: str) -> None:
    assert title_maths.superscript_powers(titles.fallback_title(message).text) == title
    if model is not None:
        assert titles.finalize_generated_title(model, message) == titles.ChatTitle(title)


@pytest.mark.parametrize(
    ("message", "model", "title"),
    [
        (
            "please can you help me and find the derivative of x^3+2x because I am stuck on it",
            "x³ + 2x",
            "Find the derivative of x³+2x",
        ),
        (
            "hey can you help me with this one problem my teacher gave, x+3=5",
            "x + 3 = 5",
            "Solving x + 3 = 5",
        ),
        (
            "Please help me understand how to solve this one: sin x + cos x + tan x = 0",
            "sin x + cos x + tan x = 0",
            "Solving sin x + cos x + tan x = 0",
        ),
    ],
)
def test_a_long_ask_with_its_maths_last_keeps_it(message: str, model: str, title: str) -> None:
    assert titles.finalize_generated_title(model, message) == titles.ChatTitle(title)


@pytest.mark.parametrize("subject", ["Wi-Fi", "to-do"])
def test_a_hyphenated_subject_is_no_difference(subject: str) -> None:
    named = titles.finalize_generated_title(subject, subject)
    assert named is None or named.text == subject
    assert titles.fallback_title(subject).text.casefold() == subject.casefold()


@pytest.mark.parametrize(
    ("message", "model", "name"),
    [
        ("what is 12*7", "12 × 7", "What is 12 × 7"),
        ("the square root of 16", "√16", "The square root of 16"),
    ],
)
def test_an_ask_in_other_signs_still_names_a_greeting_chat(
    message: str, model: str, name: str
) -> None:
    assert titles.finalize_generated_title(model, message) == titles.ChatTitle(name)


@pytest.mark.parametrize(
    ("message", "title"),
    [
        (r"what is $\log_{2}(8)$", "What is log₂(8)"),
        (r"what is $\sin 30^{\circ}$", "What is sin 30°"),
        (r"simplify $\sqrt{x}y$", "Simplify √(x)y"),
        (r"why is $\sqrt{2}$ irrational", "Why is √2 irrational"),
        (r"find $a_{n}$ for this sequence", "Find aₙ for this sequence"),
        (r"what is $\log_{b}(8)$", "What is log_b(8)"),
        (r"what is $\frac{x}{2}^{2}$", "What is (x/2)²"),
        (r"simplify $\frac{1}{2}\frac{3}{4}$", "Simplify 1/2·3/4"),
        (r"what is $2/\frac{1}{2}$", "What is 2/(1/2)"),
        (r"what is $\frac{6}{2}!$", "What is (6/2)!"),
        ("what is 2 * -3 * -4", "What is 2 × -3 × -4"),
        ("what is 2 * .5 * .3", "What is 2 × .5 × .3"),
        ("what is 2 * -x * -y", "What is 2 × -x × -y"),
        (r"what is $\frac{6}{2}\%$", "What is (6/2)%"),
        (r"what is $\sqrt{4}!$", "What is √(4)!"),
        ("AI/ML", "AI/ML"),
        (r"convert $2\pi \mathrm{rad}$ to degrees", "Convert 2π rad to degrees"),
    ],
)
def test_no_layout_is_left_once_its_signs_are_characters(message: str, title: str) -> None:
    assert titles.fallback_title(message).text == title


@pytest.mark.parametrize("message", ["7x8", "7x8=", "7 x 8 = ?"])
def test_an_x_between_two_numbers_is_times(message: str) -> None:
    named = titles.finalize_generated_title("7 × 8", message)
    assert named is not None and named.text == "Calculating 7 × 8"


def test_a_typed_product_keeps_its_signs_when_saved() -> None:
    named = titles.finalize_generated_title("2*3*4", "2*3*4")
    assert named is not None and normalize_chat_title(named.text) == "Calculating 2 × 3 × 4"


def test_a_worded_product_keeps_its_signs_when_saved() -> None:
    named = titles.finalize_generated_title("2 × 3 × 4", "what is 2 * 3 * 4")
    assert named is not None and normalize_chat_title(named.text) == "What is 2 × 3 × 4"


def test_a_worded_model_title_shows_no_dollar_signs() -> None:
    named = titles.finalize_generated_title("Derivative of $x^{3}$", "find the derivative of x^3")
    assert named is not None and named.text == "Derivative of x³"
    priced = titles.finalize_generated_title("Splitting $5 and $6", "how do we split $5 and $6")
    assert priced is not None and priced.text == "Splitting $5 and $6"


@pytest.mark.parametrize("sent", ["sin 30", "cos 60°", "log 100", "log₂8"])
def test_a_function_of_a_number_is_calculated(sent: str) -> None:
    named = titles.finalize_generated_title(sent, sent)
    assert named is not None and named.text == f"Calculating {sent}"


@pytest.mark.parametrize("sent", ["what is 2**3", "what is 2 ** 3"])
def test_a_double_star_is_named_as_the_power_it_is(sent: str) -> None:
    named = titles.finalize_generated_title("2^3", sent)
    assert named is not None and named.text == "What is 2³"
    assert titles.fallback_title(sent) == titles.fallback_title("what is 2^3")


@pytest.mark.parametrize(
    "sent, model_title, named",
    [
        ("$n!=120$", "n! = 120", "Solving n! = 120"),
        ("n != 120", None, "Solving n ≠ 120"),
        ("$\\cos(\\pi )$", "cos(π)", "Calculating cos(π)"),
        ("$\\sin(\\theta )=0.5$", "sin(θ) = 0.5", "Solving sin(θ) = 0.5"),
        ("$\\sin(\\pi /2)$", None, "Calculating sin(π/2)"),
        ("2x+3=7\nx=?", "2x + 3 = 7", "Solving 2x + 3 = 7"),
        ("2x+3=7. x=?", None, "Solving 2x + 3 = 7"),
        ("x=2, x^2+1=?", "x² + 1", "Calculating x² + 1"),
        ("x=2\nx^2+1=?", "x² + 1", "Calculating x² + 1"),
        ("a=3\nb=4\na+b=?", None, "Calculating a + b"),
        ("x+y=10, x-y=2, x*y=?", None, "Calculating x × y"),
        ("x=2\ny=?", None, "Solving x = 2"),
        ("$\\frac{1}{2}+\\frac{1}{3}$", None, "Calculating 1/2 + 1/3"),
        ("$3\\times 4$", None, "Calculating 3 × 4"),
        ("$n^{2}+n!=120$", "n² + n! = 120", "Solving n² + n! = 120"),
        ("$2\\pi =6.28$", "2π = 6.28", "Checking 2π = 6.28"),
        ("$2^{x}=8$", "2ˣ = 8", "Solving 2ˣ = 8"),
        ("$e^{x}=5$", "eˣ = 5", "Solving eˣ = 5"),
        ("$x^{2}y^{2}-1$", "x^2y^2 - 1", "Simplifying x²y² - 1"),
        ("factor x^2y^2-1", "Factoring x^2y^2 - 1", "Factoring x²y² - 1"),
        ("3x2+5x-2=0", "3x² + 5x - 2 = 0", "Solving 3x2 + 5x - 2 = 0"),
        ("2x2-8=0", None, "Solving 2x2 - 8 = 0"),
        ("7x8=56", None, "Checking 7 × 8 = 56"),
        ("5x0=0", None, "Checking 5 × 0 = 0"),
        ("2^3^2", "2^(3^2)", "Calculating 2^3^2"),
        ("x^2 + 3^2", None, "Simplifying x² + 3²"),
    ],
)
def test_a_title_keeps_the_maths_that_was_sent(
    sent: str, model_title: str | None, named: str
) -> None:
    title = titles.finalize_generated_title(model_title, sent) or titles.fallback_title(sent)
    assert title.text == named


@pytest.mark.parametrize("asked", ["", "what is "])
@pytest.mark.parametrize(
    "sent, shown",
    [
        ("2**3+4", "2³ + 4"),
        ("x**2+1", "x² + 1"),
        ("2*(3+4)*5", "2 × (3 + 4) × 5"),
        ("-2*-3*-4", "-2 × -3 × -4"),
        ("2*pi*r", "2 × pi × r"),
        ("5!+3!", "5! + 3!"),
        ("6/(2*3)", "6/(2 × 3)"),
        ("5-(-3)", "5 - (-3)"),
        (".5*.5", ".5 × .5"),
        ("2**(-3)", "2^(-3)"),
        ("x**(-2)+1", "x^(-2) + 1"),
        ("2*x^5!", "2 × x^5!"),
        ("(x+1)*-x*(x-1)", "(x + 1) × -x × (x - 1)"),
    ],
)
def test_a_saved_title_shows_the_maths_that_was_sent(sent: str, shown: str, asked: str) -> None:
    for model_title in (None, sent):
        message = asked + sent
        title = titles.finalize_generated_title(model_title, message)
        saved = normalize_chat_title((title or titles.fallback_title(message)).text)
        assert saved is not None
        assert _plain(shown) in _plain(saved)


def _plain(maths: str) -> str:
    """One spelling for signs a title may write either way."""
    for one, other in (("**", "^"), ("*", "×"), ("^2", "²"), ("^3", "³"), (" ", "")):
        maths = maths.replace(one, other)
    return maths


@pytest.mark.parametrize("caption", ["can you solve this", "why", "yo"])
def test_a_photo_s_equation_names_it_whatever_the_caption_s_letters(caption: str) -> None:
    named = titles.finalize_generated_title("y = 2x + 1", f"{caption}\n\n{PHOTO}")
    assert named is not None and named.text.endswith("y = 2x + 1")


@pytest.mark.parametrize(
    "sent, model_title, named",
    [
        (
            "so basically my homework says x = 2 and y = 3, what is x^2 + y^2",
            "x² + y²",
            "What is x² + y²",
        ),
        (
            "hey can you please help me with question 4 - find the derivative of x^3+2x please help",
            "x³ + 2x",
            "Find the derivative of x³+2x",
        ),
        (
            "Hi, I'm in grade 9 and my teacher gave us homework that I can't do. 2x+3=7",
            "2x + 3 = 7",
            "Solving 2x + 3 = 7",
        ),
        ("why use SELECT * in SQL", "Using SELECT * in SQL", "Using SELECT * in SQL"),
    ],
)
def test_the_ask_is_named_and_a_star_among_words_kept(
    sent: str, model_title: str, named: str
) -> None:
    title = titles.finalize_generated_title(model_title, sent)
    assert title is not None and title.text == named


def test_two_numbered_unknowns_are_two() -> None:
    named = titles.finalize_generated_title("x₁ + x₂ = 5", "x₁ + x₂ = 5")
    assert named is not None and not named.text.startswith("Solving")


def test_a_model_s_own_product_keeps_its_signs() -> None:
    named = titles.finalize_generated_title("Calculating 2 * 3 * 4", "what is 2*3*4")
    assert named is not None and named.text.count("*") + named.text.count("×") == 2


def test_a_subject_with_a_slash_is_no_algebra() -> None:
    named = titles.finalize_generated_title("AI/ML", "AI/ML")
    assert named is not None and named.text == "AI/ML"


def test_a_copied_limit_becomes_what_is_asked() -> None:
    named = titles.finalize_generated_title("lim x→0 (x + 2)", r"$\lim_{x\to 0}x+2$")
    assert named is not None and named.text == "Finding a limit"


def test_a_file_s_maths_gets_a_verb_under_a_vague_caption() -> None:
    file = PHOTO.replace("[Image", "[File")
    named = titles.finalize_generated_title("x² - 4 = 0", f"Solve this\n\n{file}\nx^2-4=0")
    assert named == titles.ChatTitle("Solving x² - 4 = 0")


def test_no_command_the_keypad_types_reaches_a_title() -> None:
    keys = Path(__file__).parents[5] / "mobile/lib/math/keyboard"
    source = "".join((keys / name).read_text() for name in ("catalog.ts", "symbols.ts"))
    commands = {
        c for c in re.findall(r"\\\\([A-Za-z]+)", source) if c not in {"begin", "end", "mathrm"}
    }
    assert len(commands) > 80
    for command in commands:
        shown = titles.fallback_title(f"tell me about $\\{command} x$ now").text
        assert "\\" not in shown, command


def test_a_bounded_sum_is_no_equation() -> None:
    named = titles.finalize_generated_title("1+2+3=6", "$\\sum_{n=1}^{3}n$")
    assert named == titles.ChatTitle("Calculating 1 + 2 + 3")


@pytest.mark.parametrize(
    ("message", "model", "title"),
    [
        ("find $\\frac{d}{dx}x^{3}$", "d/dx x³", "Find d/dx x³"),
        ("integrate $\\int x^{2}dx$", "∫x² dx", "Finding an integral"),
        ("calculate $\\sqrt{16}$", "√16 = 4", "Calculate √16"),
        ("$\\frac{x}{2}=3$", "x/2 = 3", "Solving x/2 = 3"),
        ("$\\operatorname{sum}(1,2,3)$", None, "Maths calculation"),
        ("$\\operatorname{stdev}(1,2,3)$", None, "Maths calculation"),
    ],
)
def test_no_title_shows_latex(message: str, model: str | None, title: str) -> None:
    assert "\\" not in titles.fallback_title(message).text
    assert titles.finalize_generated_title(f"Solving {message}", message) is None
    if model is not None:
        assert titles.finalize_generated_title(model, message) == titles.ChatTitle(title)


@pytest.mark.parametrize("text", ["C:\\Users\\Alice\\Downloads", "\\d+"])
def test_a_path_or_a_pattern_is_no_maths(text: str) -> None:
    assert not title_maths.only_maths(text)


def test_a_title_that_says_what_is_asked_is_kept() -> None:
    kept = titles.finalize_generated_title("Derivative of x³", "$\\frac{d}{dx}x^{3}$")
    assert kept == titles.ChatTitle("Derivative of x³")


@pytest.mark.parametrize(
    ("message", "title"),
    [
        (PHOTO, "Solving x² + x + 2 = 0"),
        # A short line has a verb of its own; it is a name, so it replaces a placeholder.
        ("graph x² + x + 2 = 0", "Graph x² + x + 2 = 0"),
        ("solve x^2+x+2=0", "Solve x²+x+2=0"),
        # A caption beside a photo holds no maths: the photo's names the chat.
        (f"can you solve this\n\n{PHOTO}", "Solving x² + x + 2 = 0"),
        (f"pls\n\n{PHOTO}", "Solving x² + x + 2 = 0"),
        (f"solve this step-by-step\n\n{PHOTO}", "Solving x² + x + 2 = 0"),
        (f"graph x² + x + 2 = 0\n\n{PHOTO}", "Graph x² + x + 2 = 0"),
    ],
)
def test_maths_alone_names_no_photo_and_no_worded_ask(message: str, title: str) -> None:
    named = titles.finalize_generated_title("x² + x + 2 = 0", message)
    assert named == titles.ChatTitle(title)


@pytest.mark.parametrize(
    "text",
    [
        *(
            "",
            "C++",
            "A+",
            "F-16",
            "24/7",
            "555-1234",
            "2024-2025",
            "3:30-4:30",
            "90 km/h",
            "2026-12-28",
            "12/28/2026",
            "H2O",
            "CO2 + H2O",
            "2H2 + O2 = 2H2O",
            "covid-19",
        ),
        *("v = 10 m/s", "15% of 80", "Solve 3x=3", "who won 3-1?", "ok = good", "dx", "hi"),
        *("3x=3 እባክህ", "2+2 क्या है", "x का मान ज्ञात करें 2x+3=7"),
    ],
)
def test_names_words_and_formulas_are_not_only_maths(text: str) -> None:
    assert not title_maths.only_maths(text)


@pytest.mark.parametrize("locale", list(LOCALE_NAMES))
def test_every_app_language_has_every_name(locale: str) -> None:
    names = title_maths._NAMES[locale]
    assert names.keys() == title_maths._NAMES["en"].keys()
    assert all(("{}" in name) == ("{}" in title_maths._NAMES["en"][k]) for k, name in names.items())
    assert "3x = 3" in titles.fallback_title("3x=3", locale).text


def test_keypad_maths_is_named_in_the_app_s_language() -> None:
    """The model read "\\frac" as a word, and an English chat was named "Derivada de x³"."""
    last = titles.title_messages("$\\frac{d}{dx}x^{3}$", "$3x^2$", locale="en")[-1]["content"]
    assert last.endswith("in English.")
