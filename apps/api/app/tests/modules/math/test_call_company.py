"""A counting or list key inside a larger sum is never answered alone (2026-12-27: Send
answered the calculator's ``mean(1,3)+5`` with a checked 3, and ``2\\binom{4}{2}`` with 6)."""

from __future__ import annotations

import math
from collections.abc import Callable

import pytest

from app.core.config import Settings
from app.modules.math.calculator.call_company import call_has_company
from app.modules.math.schemas import is_declined
from app.modules.math.tools.block import _build_verified_block
from app.modules.math.tools.extract import extract_math_intent
from app.tests.behavior.test_live_answer_fixture import _turn_value

_SETTINGS = Settings(math_tools_enabled=True)
_CALLS: dict[str, float] = {
    r"\binom{4}{2}": 6, "P(4,2)": 12, "C(4,2)": 6, "4C2": 6, "{}^{4}C_{2}": 6,
    "mean(1,3)": 2, "median(1,3,8)": 3, "sum(1,3)": 4, "min(2,3)": 2, "max(2,3)": 3,
    "count(1,3)": 2, "stdev(1,3)": 1, "variance(1,3)": 1, "gcd(4,6)": 2, "lcm(4,6)": 12,
    "mode(2,2,3)": 2, "range(1,5)": 4,
    # Not calls of their own reader, and held to the same.
    r"\sqrt[3]{27}": 3, r"\sqrt{9}": 3, "|-3|": 3, r"\log_{2}(8)": 3, r"\sin(90^{\circ})": 1,
    r"\lfloor 2.5\rfloor": 2, "(2^{3})": 8,
}  # fmt: skip
_COMPANY: dict[str, Callable[[float], float]] = {
    "%s": lambda v: v,
    "%s+5": lambda v: v + 5,
    "5+%s": lambda v: v + 5,
    "%s-1": lambda v: v - 1,
    "-%s": lambda v: -v,
    r"2\times %s": lambda v: 2 * v,
    r"%s\div 2": lambda v: v / 2,
    "%s^{2}": lambda v: v * v,
    r"\frac{%s}{2}": lambda v: v / 2,
    r"\sqrt{%s}": math.sqrt,
    "%s!": lambda v: math.factorial(int(v)),
    "(%s)!": lambda v: math.factorial(int(v)),
    "%s+%s": lambda v: 2 * v,
}


def _checked(message: str) -> str | None:
    intent = extract_math_intent(message)
    block = _build_verified_block(intent, _SETTINGS) if intent is not None else None
    return block.canonical_answer if block is not None else None


@pytest.mark.parametrize("message", ["$%s$", "What is %s?"])
@pytest.mark.parametrize("call", _CALLS)
def test_the_whole_sum_is_answered_or_nothing_is(call: str, message: str) -> None:
    wrong = {}
    for company, value in _COMPANY.items():
        if message != "$%s$" and company == "%s!" and call == "4C2":
            continue  # "What is 4C2!" is said with feeling
        written = message % company.replace("%s", call)
        answer = _checked(written)
        if answer is not None:
            got, want = _turn_value(answer), value(_CALLS[call])
            if got is None or abs(got - want) > 1e-3 * max(1, abs(want)):
                wrong[written] = answer
    assert wrong == {}


@pytest.mark.parametrize(
    "message, value",
    [
        # The list reader now evaluates each complete calculator entry before combining it.
        ("mean(2,4!)", 13),
        (r"$\operatorname{mean}(\frac{1}{2},3)$", 1.75),
        (r"$\operatorname{mean}(\sqrt{9},5)$", 4),
        (r"$\operatorname{median}(\sqrt{9},5,1)$", 3),
        (r"$\operatorname{mean}(2^{2},8)$", 6),
        ("$mean(1,3)$", 2),
        ("Find the gcd(4,6).", 2),
        ("What is 4C2!", 6),
        ("$P(4,2)=$", 12),
        ("Question 2 gcd(4,6)", 2),
        ("- lcm(4,6)", 12),
        ("How many ways can 3 people be chosen from 5?", 10),
        ("Find the mean of 2, 4 and 9.", 5),
        ("What is the mean of 2, 4 and 6?", 4),
        ("Find the highest common factor of 12 and 18", 6),
        ("Question 3: the lcm of 4 and 6", 12),
        ("5 choose 2", 10),
        ("mean of 1/2,3/2", 1),
        ("What is the mean of +2, +4?", 3),
        ("What is the sample variance of 2, 4?", 2),
        ("Find the mean of the lap times 61, 63, 59 and 62", 61.25),
        ("Find the median of these times: 12, 15, 18, 20", 16.5),
        ("These are my lap times. Find the mean of 61, 63, 59 and 62.", 61.25),
        ("What is 5 permutations 2?", 20),
        ("For these 3 scores, find the mean of 70, 80 and 90.", 80),
        ("Find the mean of 2, 4 and 6. State your final answer.", 4),
        ("Find the mean of 2, 4 and 6. Use two decimal places for the final answer.", 4),
        ("Find the inverse of 3 mod 7", 5),
        ("What is 17 mod 5?", 2),
        ("Find 2^10 mod 7", 2),
        ("Find the totient of 10", 4),
        ("Please find the gcd of 12 and 18!!", 6),
        ("What is 12 x 4!!", 48),
        ("What is 10!/8!", 90),
        ("Hi! What is 10!/8!", 90),
        ("Find the standard  deviation of 2, 4.", 1),
        ("Find the standard \n deviation of 2, 4.", 1),
        ("Find 5C2 (2 marks)", 10),
        ("Find C(10,3) [4 marks]", 120),
        ("Find 5C2 [2]", 10),
        ("Exercise 5.2 #4 Find lcm(4,6)", 12),
        ("Find 5C2 and explain in 3 steps", 10),
        ("Evaluate 8C3 from page 45", 56),
        ("Grade 10 homework: find the gcd of 12 and 18", 6),
        ("Evaluate 10C4 using factorials", 210),
        ("Find 8P3. Use factorials.", 336),
        ("What is 7 choose 3? Write the formula with factorials.", 35),
        ("How many ways can 6 people sit in a row? Use factorial notation.", 720),
        ("Find the mean of 2, 4, 6. Show the division step.", 4),
        ("Find 5C2. Leave your answer in exponent form.", 10),
        ("What is the remainder of 17 mod 5?", 2),
        ("Find **5C2**", 10),
        ("Find the correlation of [1,2,3] and [2,4,6] to 3 decimal places", 1),
        ("Find gcd(12, 18)", 6),
        ("What is 2^10 mod 7", 2),
        ("Find the mean of 1 / 2, 3 / 2.", 1),
        ("How many ways can 3 people be chosen from 5!!", 10),
        ("Find the mean of the geometric series 2, 4, 6", 4),
        ("What is 6!/3!? Show steps!", 120),
        ("Find the mean of the percentage scores 70, 80, 90.", 80),
        ("Find the mean of 2, 4 and 6 please", 4),
        ("What is the gcd of 12 and 18 please?", 6),
        ("What is the median of 3, 9, 4, 1 please", 3.5),
        ("What is the totient of 10?", 4),
        ("Q3 gcd(4,6)", 2),
        ("3. gcd(4,6)", 2),
        ("Question 3 find gcd(4,6)", 2),
        ("Find the mean of the negative numbers -2, -4.", -3),
        ("Find the mean of the areas in square metres 20, 30", 25),
        ("Find the mean of the square footages 1200, 1500, 1800.", 1500),
        ("Find the mean of the floor areas 20, 30", 25),
        ("Find the mean of 2, 4 and 6. Explain your answer.", 4),
        ("Task 2: find the mean of 2, 4 and 6", 4),
        ("3b) find the mean of 2, 4 and 6", 4),
        ("Page 12: find the lcm of 4 and 6", 12),
        ("Page 12, #4: find the lcm of 4 and 6", 12),
        ("Lesson 5: find 5C2", 10),
        ("Section 2.1 Q3: find the mean of 2, 4 and 6", 4),
        ("Year 9: find the mean of 2, 4 and 6", 4),
        ("Find the mean of 2, 4 and 6. Show the working and write the answer.", 4),
        (r"Using $\bar{x}=\frac{\sum x}{n}$, find the mean of 2, 4 and 6.", 4),
        ("Find the correlation of [1,2,3] and [2,4,6]", 1),
        ("Find the correlation of [1/2,1,3/2] and [1,2,3]", 1),
        ("Given x = [1,2,3] and y = [2,4,6], find the correlation coefficient.", 1),
        (r"Find 5C2 using $\frac{n!}{r!(n-r)!}$", 10),
        (r"Using $nPr = \frac{n!}{(n-r)!}$, find 6P2", 30),
        (r"Find P(6,2) using $\frac{n!}{(n-r)!}$", 30),
        (r"Find 5C2 using the formula $nCr = \frac{n!}{r!(n-r)!}$", 10),
        ("Find the mean of 2, 4 and 6. Explain why we divide by the number of values.", 4),
        ("Find the GCD (greatest common divisor) of 12 and 18", 6),
        ("Find the mean (average) of 2, 4 and 6", 4),
        ("Find the median (middle value) of 1, 3, 8", 3),
        ("What is the 75th percentile of 2, 4, 6?", 5),
        ("What is the mean of 1, 2, 3e2?", 101),
        ("What is 5 factorial?", 120),
        ("$(gcd(4,6))$", 2),
        (r"$\left(\binom{4}{2}\right)$", 6),
    ],
)
def test_a_call_alone_keeps_its_answer(message: str, value: float) -> None:
    answer = _checked(message)
    assert answer is not None
    assert _turn_value(answer) == value


@pytest.mark.parametrize(
    "message",
    [
        "Find the prime factorization of 60, writing your answer as a product of primes.",
        "Find the prime factors of 60 as a product of powers",
    ],
)
def test_a_factorization_keeps_its_answer(message: str) -> None:
    answer = _checked(message)
    assert answer is not None and "5" in answer


_WORDED: dict[str, float] = {
    "mean of 2, 4 and 6": 4, "median of 1, 3, 8": 3, "gcd of 12 and 18": 6, "lcm of 4 and 6": 12,
    "average of 2 and 4": 3, "range of 1, 5 and 9": 8, "highest common factor of 12 and 18": 6,
    "mean of (2, 4, 6)": 4, "average of 2; 4; 6": 4, "mean of 2 4 6": 4, "mean of $2, 4, 6$": 4,
    "average of $5, $10 and $15": 10, "mean of 1/2, 3/2": 1, "median of {1, 3, 8}": 3,
    "sample variance of 2, 4": 2, "population variance of 2, 4": 1, "5 factorial": 120,
    "factorial of 3": 6, "mean of the scores 2, 4": 3, "5 choose 2": 10, "gcd(4,6)": 2,
    "mean(1,3)": 2, "4C2": 6, r"$\binom{4}{2}$": 6, r"$\gcd(4,6)$": 2, "$mean(1,3)$": 2,
}  # fmt: skip
_SAID: dict[str, Callable[[float], float]] = {
    "What is the %s?": lambda v: v,
    "-%s": lambda v: -v,
    "What is the %s over 2?": lambda v: v / 2,
    "2 times the %s": lambda v: 2 * v,
    "Find the %s, then double it": lambda v: 2 * v,
    "What is twice the %s?": lambda v: 2 * v,
    "Double the %s": lambda v: 2 * v,
    "What is half the %s?": lambda v: v / 2,
    "What is half of the %s?": lambda v: v / 2,
    "What is the square root of the %s?": math.sqrt,
    "What is the square root of %s?": math.sqrt,
    "What is √%s?": math.sqrt,
    "What is %s to the power of two?": lambda v: v * v,
    "What is a third of the %s?": lambda v: v / 3,
    "What is the log of the %s?": math.log10,
    "What is the sine of %s?": math.sin,
    "What is the absolute value of minus %s?": lambda v: v,
    "What is the factorial of the %s?": lambda v: math.gamma(v + 1),
    "What is the reciprocal of %s?": lambda v: 1 / v,
    "What is ∛%s?": lambda v: v ** (1 / 3),
    "What is ∜(%s)?": lambda v: v ** (1 / 4),
    "What is 3 more than the %s?": lambda v: v + 3,
    "What is 1 less than %s?": lambda v: v - 1,
    "What is 5 plus the %s?": lambda v: v + 5,
    "What is 5 + the %s?": lambda v: v + 5,
    "What is 3 times the %s?": lambda v: 3 * v,
    "What is the %s plus 5?": lambda v: v + 5,
    "What is the %s, plus 5?": lambda v: v + 5,
    "What is the %s times 2?": lambda v: 2 * v,
    "What is the %s squared?": lambda v: v * v,
    "What is the %s divided by 2?": lambda v: v / 2,
    "Add 5 to the %s": lambda v: v + 5,
    "Subtract 1 from the %s": lambda v: v - 1,
    "Square the %s": lambda v: v * v,
    "Divide the %s by 2": lambda v: v / 2,
    "What is 50%% of the %s?": lambda v: v / 2,
    "Find the sum of %s and %s": lambda v: 2 * v,
    "Find the sum of the %s and 3": lambda v: v + 3,
    "What is the mean of %s and 4?": lambda v: (v + 4) / 2,
    "What is the total of %s and %s?": lambda v: 2 * v,
}


@pytest.mark.parametrize("call", _WORDED)
def test_company_in_words_is_company(call: str) -> None:
    wrong = {}
    for said, value in _SAID.items():
        written = said.replace("%%", "%").replace("%s", call)
        answer = _checked(written)
        if answer is not None:
            got, want = _turn_value(answer), value(_WORDED[call])
            if got is None or abs(got - want) > 1e-3 * max(1, abs(want)):
                wrong[written] = answer
    assert wrong == {}


@pytest.mark.parametrize(
    "message",
    [
        "What is the mean of the squares of 2, 4?",
        "What is the mean of the numbers multiplied by ten: 2, 4?",
        "What is the mean of 2, 4 and 6? Then double it.",
        "What is twice 5 permutations 2?",
        "What is twice the 75th percentile of 2, 4, 6?",
        "What is half the 75th percentile of 2, 4, 6?",
        "What is ten times the mean of 2, 4?",
        "What is C(4,2) !?",
        "Find the totient of 10. Use its reciprocal as the final answer.",
        "Find the mean of 2, 4. Show how to add 5 to the result to get the final answer.",
        r"Find the mean of 2, 4. Use $\bar{x}/2$ as the final answer.",
        "Find the totient of 10. Use its reciprocal.",
        "What is 2 times the totient of 10?",
        r"$(17\bmod 5)\cdot 3$",
        "Find the prime factorization of 60+1.",
        "Find the prime factorization of 60-1.",
        "Find the prime factorization of 60\u20131.",
        "Find the prime factorization of 60 divided by 2.",
        "Find the mean of 1 1/2, 2 1/2.",
        "Find the mean of \u00bd, 1, 2.",
        "Find 5C2 and 5C3",
        "Find the prime factorization of 60 and 90.",
        "Find the mean of \u221a9, 5.",
        "Find the covariance of [1 1/2,2 1/2] and [1 1/2,2 1/2].",
        "Find lcm(4,6) and mean(4,6)",
        r"$\binom{5}{2}, \binom{5}{3}$",
        "Find the inverse of 3^2 mod 7",
        "Find the totient of 5**2.",
        "Find the square of the remainder of 17 mod 5",
        "Find the prime factorization of 12 \u00b7 5.",
        "Find the totient of 5\u00b2.",
        r"Find the covariance of [\sqrt{4},3,4] and [1,2,3]",
        "Find the prime factorization of 12 x 5.",
        "Find the totient of $5!$.",
        r"Find the totient of \(5!\).",
        "gcd(4!, 18)",
        "Find 5C2 with the result doubled",
        "Find 5C2 using the formula and double it",
        "Find 5C2, then use its factorial",
        "What is C(4,2)! over 2",
        "Find 5C2 (2)",
        "Find 5C2 [2] + 1",
        "Find the mean of 2, 4. Use the squared values in the formula.",
        "Find the mean of 2, 4. Use their squares in the formula.",
        "Find the mean of 2, 4 using doubled numbers in the formula",
        r"Find the mean of $\frac{1}{2}, 3$.",
        r"$\binom{\binom{4}{2}}{2}$",
        r"$\operatorname{mean}(2,\gcd(4,6))$",
        "What is (2+3)!",
        "What is the geometric mean of 4 and 9?",
        "Find the harmonic mean of 2 and 6",
        "What is the weighted average of 4 and 9?",
        "Find the moving average of 1, 2, 3",
        "Find the relative standard deviation of 2, 4, 6",
        "Find the mean deviation of 2, 4, 6",
        "What is 2(17 mod 5)?",
        "What is 2 times the number of ways to choose 2 people from 5?",
        "How many ways can 2 people be chosen from 5? Double it.",
        "What is the mean of the numbers after adding five to each: 2, 4?",
        "mean(" + ",".join(["100"] * 150) + ")+5",
        "What is the mean of the squares of the scores 2, 4?",
        "What is half the totient of 10?",
        "What is the square of the remainder of 17 mod 5?",
        r"Find the mean of 2, 4. Use $\frac{x}{2}$ for each value first.",
        "2 gcd(4,6)",
        "2 x gcd(4,6)",
        "3 C(4,2)",
        r"2 $\binom{4}{2}$",
        "Q3: 2 lcm(4,6)",
        "What is the mean of the square roots of the numbers 4, 9?",
        "What is the mean of the squared values 2, 4?",
        "2 (gcd(4,6))",
        "Find the mean of 2, 4 and 6. Use the result + 1 as the final answer.",
        "Find the mean of 2, 4 and 6. Use the result plus one as the final answer.",
        "Find the mean of 2, 4 and 6. The final answer is the mean times 3.",
        "What is the mean of the negatives of the numbers 2, 4?",
        "What is the mean of the squares of 2, 4?",
        "What is the sum of the cubes of 1, 2?",
        "Add 3: the mean of 2, 4 and 6",
        "3 + the mean of 2, 4 and 6 (a)",
        "What is the mean of the sines (in degrees) of 0, 90?",
        "What is the mean of the cosines of 0, 90?",
        "What is the sum of the exponentials of 0, 1?",
        "Find the mean of 2, 4 and 6. Use its reciprocal as the final answer.",
        "Find the mean of 2, 4 and 6. Give the square root of the result.",
        "Find the mean of 2, 4 and 6. Reduce it by 1.",
        "Find the lcm of 4 and 6. What is half of it?",
        "What is the mean of the absolute values of -2, 4?",
        "What is the mean of the logarithms of 10, 100?",
        "What is half the correlation of [1,2,3] and [2,4,6]?",
        "What is the correlation of [1/2,1,3/2] and [1,2,3] + 1?",
        "What is the covariance of [1,2,3] and [2,4,6] plus 1?",
        "Given x = [1,2,3] and y = [2,4,6], find twice the covariance",
        "What is C(4,2)π?",
        "What is C(4,2)pi?",
        "What is (sin(90°)+2)!",
        "What is (sqrt(4)+1)!?",
        "What is two thirds of the lcm of 4 and 6?",
        "What is one-third of the mean of 3, 6 and 9?",
        "What is one tenth of the gcd of 20 and 30?",
        "What is a third of 5 choose 2?",
        r"Find $5C2+3$ using $\frac{n!}{r!(n-r)!}$",
        "Find the mean (of the squared values) of 2, 4.",
        "Explain how 3 plus the mean of 2, 4 is found",
        "What is twice the mean (average) of 2, 4 and 6?",
        "Find the mean of twice 2, 4 and 6",
        "What is twice the number of ways to choose 2 people from 5?",
        "What is 3 plus the number of ways 2 people can be chosen from 5?",
    ],
)
def test_changed_data_or_a_changed_count_is_declined(message: str) -> None:
    assert _checked(message) is None


@pytest.mark.parametrize(
    "message",
    [
        "$1+(2^{3})!$",
        "$(2^{3})!+1$",
        r"$2\sqrt{9}!$",
        "$3!!$",
        "5!!",
        "What is 5!!",
        "2^3!",
        "Simplify 10!/8!",
        "Simplify n!/(n-1)!",
    ],
)
def test_a_factorial_of_a_value_is_never_dropped(message: str) -> None:
    assert _checked(message) is None


@pytest.mark.parametrize(
    "message",
    [
        "Find the derivative of sin(2x)!",
        "Expand (x+2)(x+3)!",
        "Solve 2(x-3) = 4(x+1)!",
        "Solve 2(x-3) = 4(x+1)! Show steps.",
        "Find the midpoint of (1,1) and (5,7)!",
        "Find the distance between (1,2) and (4,6)!",
        "If f(x) = x^2 + 1, find f(3)!",
        "Plot the point (2,3)!",
        "Find gcd(12,18)!",
        "Find P(5,2)!! Show your steps.",
        "Solve 2(x-3) = 4(x+1)! please",
        "Find the derivative of (x^2+1)! thanks",
        "Find P(5,2)! thank you",
    ],
)
def test_a_sentence_may_end_on_a_bracket_and_a_bang(message: str) -> None:
    assert _checked(message) is not None


@pytest.mark.parametrize(
    "message, company",
    [
        ("3 + $mean(1,3)$", True),
        ("twice $\\binom{4}{2}$", True),
        ("$gcd(4,6)$ times 3", True),
        ("5C2 x 3C1", True),
        ("$5$ + $mean(1,3)$", True),
        ("$mean(1,3)$ + $5$", True),
        ("$5+$ $mean(1,3)$", True),
        ("$mean(1,3)$ $+5$", True),
        ("$1$ + $2$ + $mean(1,3)$", True),
        (r"\(5\) + \(gcd(4,6)\)", True),
        (r"$$2\binom{4}{2}$$", True),
        ("5\n- $gcd(4,6)$\n- $lcm(4,6)$", False),
        ("$gcd(4,6)$ $lcm(4,6)$", False),
        ("Find GCD(12,18) and LCM(12,18)", False),
        ("Find the hcf of 12 and 18 and the least common multiple of 12 and 18", False),
        ("find the prime factorization of 60, 2nd try", False),
        ("Use $n=5$ and $r=2$ in $P(5,2)$", False),
        ("What is 2 gcd(4,6)?", True),
        ("Find gcd(4,6) and show how you divide", False),
        ("gcd(4,6) - show the working", False),
        ("(a) $gcd(4,6)$ (b) $lcm(4,6)$", False),
        ("If $n=5$, find $\\binom{5}{2}$.", False),
        ("P(A) = 0.3", False),
    ],
)
def test_what_counts_as_company(message: str, company: bool) -> None:
    assert call_has_company(message) is company


@pytest.mark.parametrize(
    ("message", "value"),
    [
        (r"$5(1\bmod 3)$", None),
        (r"$-(48\bmod 9)$", None),
        (r"Find $(41\bmod 6)^{5}$", None),
        (r"$41\bmod 6$", "5"),
        ("Solve 3x = 1 mod 7", None),
        (r"$x+4\equiv 1\bmod 7$", None),
        ("Solve x^2 = 2 mod 7", None),
        ("x = 17 mod 5", "2"),
        ("$.5+1$", "1.5"),
        ("What is .5+1?", "1.5"),
        ("Calculate .5+1 using carrying", "1.5"),
        ("Show your work.2x+3=7", "x = 2"),
        ("Step by step.3+4", "7"),
        ("Show your work .5+1", "1.5"),
        (".5*2 using long multiplication", "1"),
        ("$3^{2}2$", "18"),
        (r"$\sqrt{3}^{2}2$", "6"),
        ("$|-3|^{2}2$", "18"),
        ("$3^{2}.2$", "1.8"),
        (r"$\pi ^{2}2$", r"2 \pi^{2}"),
        ("$3!^{2}2$", "72"),
        (r"$\mathrm{i}^{2}2$", "-2"),
        (r"$\frac{2}{3}^{2}2$", r"\frac{8}{9}"),
        ("$2^{x}3=12$", "x = 2"),
        ("$1/107$", r"\frac{1}{107}\approx 0.00935"),
        ("$2/54$", r"\frac{1}{27}\approx 0.0370"),
        (r"$3<9\pi $", None),
        (r"$5<\sinh(6)$", None),
        (r"$|2\pi |<21$", None),
        (r"$\sum_{n=1}^{4}n!$", "33"),
        (r"$\lim_{x\to 3}x!$", "6"),
        (r"$2^{10}\bmod 7$", "2"),
        (r"$\log(17.91)$", "1.25309558585"),
        (r"$12\div 1-e/1.68$", "10.3819751021"),
    ],
)
def test_a_formula_is_answered_whole(message: str, value: str | None) -> None:
    assert _checked(message) == value


@pytest.mark.parametrize(
    "text",
    [
        "Solve 2x = 3! + 1",
        "solve x + 1 = 4!*2",
        "Find the Spearman rank correlation of [1,2,3] and [2,4,5].",
        "Find Kendall's rank correlation of [1,2,3] and [2,4,5].",
        "Find the prime factorization of 60 over 2.",
    ],
)
def test_what_a_reader_would_leave_out_is_not_answered(text: str) -> None:
    """``2x = 3! + 1`` was solved as ``2x = 3``, Spearman's got Pearson's, and 60 over 2 the
    factors of 60 (review of #3282)."""
    intent = extract_math_intent(text)
    assert intent is None or is_declined(intent)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Solve 2x + 1 = 7", "equation"),
        ("Find the correlation of [1,2,3] and [2,4,5].", "statistics"),
        ("Find the prime factorization of 60.", "number_theory"),
    ],
)
def test_the_plain_question_still_is(text: str, kind: str) -> None:
    intent = extract_math_intent(text)
    assert intent is not None and intent.kind == kind
