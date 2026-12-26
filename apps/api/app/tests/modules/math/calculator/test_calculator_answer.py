"""The calculator page's answers: the whole draft worked, or nothing shown."""

import pytest

from app.modules.math.calculator.answer import calculate


@pytest.mark.parametrize(
    "draft, shown",
    [
        ("x+x", "= 2 x"),
        ("(x+1)^{2}", "= x^{2} + 2 x + 1"),
        ("x^{2}-9", r"= \left(x - 3\right) \left(x + 3\right)"),
        (r"\frac{x^{2}-1}{x-1}", "= x + 1"),
        (r"\sin^{2}(x)+\cos^{2}(x)", "= 1"),
        ("0.5x+0.25x", "= 0.75 x"),
        (r"7\frac{1}{3}", r"= \frac{22}{3} \approx 7.333333333"),
        (r"\sin^{2}(30^{\circ })", r"= \frac{1}{4} = 0.25"),
        (r"\sqrt{50}", r"= 5 \sqrt{2} \approx 7.071067812"),
        (r"(3+4\mathrm{i})^{2}", "= -7 + 24 i"),
        (r"e^{\mathrm{i}\pi }", "= -1"),
        (r"\sqrt[3]{-8}", "= -2"),
        ("P(5,2)", "= 20"),
        # What stands beside an integral, a sum or a limit is part of the answer.
        (r"3+\int_{0}^{1}x\,dx", r"= \frac{7}{2} = 3.5"),
        (r"2\int_{0}^{1}x\,dx", "= 1"),
        (r"2\sum_{n=1}^{5}n", "= 30"),
        (r"2\lim_{x\to 0}\frac{\sin(x)}{x}", "= 2"),
        (r"\frac{d}{dx}(x^{2})+3", "= 2 x + 3"),
        (r"\int x^{2}\,dx", r"= \frac{x^{3}}{3} + C"),
        (r"\int \frac{1}{x}\,dx", r"= \ln\left|x\right| + C"),
        (r"\int_{0}^{2}\int_{0}^{x}y\,dy\,dx", r"= \frac{4}{3} \approx 1.333333333"),
        (r"\int_{1}^{\infty }\frac{1}{x^{2}}\,dx", "= 1"),
        (r"\sum_{n=0}^{\infty }\frac{1}{2^{n}}", "= 2"),
        (r"\sum_{i=1}^{n}i", r"= \frac{n \left(n + 1\right)}{2}"),
        (r"\sum_{n=1}^{3}n^{2}+n", "= 20"),
        (r"\frac{\partial}{\partial x}(x^{2}y)", "= 2 x y"),
        (r"\frac{d^{2}}{dx^{2}}x^{3}", "= 6 x"),
        (r"\lim_{x\to 0^{+}}\frac{1}{x}", r"= \infty"),
        (r"\lim_{x\to -1}x^{2}", "= 1"),
        ("2x+1=7", "x = 3"),
        ("x^{2}=4", r"x = \pm 2"),
        ("(x+2)(x-3)=0", r"x = -2,\quad x = 3"),
        ("x^{2}<9", "-3 < x < 3"),
        ("x+x=", "= 2 x"),
    ],
)
def test_a_draft_comes_to(draft: str, shown: str) -> None:
    answer = calculate(f"${draft}$")
    assert answer is not None and (answer.kind, answer.latex) == ("value", shown)


@pytest.mark.parametrize(
    "draft",
    [
        "",
        "x",
        "2x",
        "x=5",
        "y=x^{2}",
        "2+2=5",
        "x+",
        r"\frac{}{}",
        r"\frac{0}{0}",
        # Two readers would take these differently.
        r"1\div 2x",
        r"\sum_{n=1}^{5}n+2",
        r"\frac{d}{dx}x^{2}+3",
        r"7\frac{4}{3}",
        "f(x)+f(x)",
        # No value, or none a page can show.
        r"\lim_{x\to 0}\frac{1}{x}",
        r"\int_{-1}^{1}\frac{1}{x}\,dx",
        r"\int e^{x^{2}}\,dx",
        r"\int x\,dx+3",
        r"\iint xy\,dx\,dy",
        r"\int x^{2}",
        r"\{1,2\}",
        r"A\cup B",
        "10^{9999}",
        "9999!",
        "(" * 60 + "x" + ")" * 60,
        "__import__(x)",
    ],
)
def test_a_draft_shows_nothing(draft: str) -> None:
    assert calculate(f"${draft}$") is None


@pytest.mark.parametrize(
    "draft, kind", [(r"\sqrt{x}=-1", "no_solution"), ("2x+1=2x+1", "all_real")]
)
def test_an_equation_with_no_one_solution_names_its_kind(draft: str, kind: str) -> None:
    answer = calculate(draft)
    assert answer is not None and (answer.kind, answer.latex) == (kind, "")


def test_a_call_inside_a_call_keeps_its_brackets() -> None:
    answer = calculate(r"\sin(\cos(x))+\sin(\cos(x))")
    assert answer is not None and answer.latex == r"= 2 \sin(\cos(x))"
