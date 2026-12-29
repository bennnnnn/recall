"""The calculator page's answers: the whole draft worked, or nothing shown."""

import json
from pathlib import Path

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
        # SymPy's root says sin 1 in radians, never sin 1°.
        (r"x^{2}=\sin(1+2\pi)", r"x = \pm \sqrt{\sin{\left(1 \right)}} \approx \pm 0.917317276"),
        (r"(3+4\mathrm{i})^{2}", "= -7 + 24 i"),
        (r"e^{\mathrm{i}\pi }", "= -1"),
        (r"\sqrt[3]{-8}", "= -2"),
        ("P(5,2)", "= 20"),
        # A number after a fraction multiplies it.
        (r"\frac{4}{4}5", "= 5"),
        (r"2+\frac{1}{2}5", r"= \frac{9}{2} = 4.5"),
        (r"\frac{4}{4}5x", "= 5 x"),
        (r"\frac{x}{2}4", "= 2 x"),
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
        # Split where the absolute value turns, one inside another too.
        (r"\int_{0}^{6}|x-1|\,dx", "= 13"),
        (r"\int_{0}^{5}|x^{2}-4|\,dx", r"= \frac{97}{3} \approx 32.33333333"),
        (r"\int_{0}^{4}||x-2|-1|\,dx", "= 2"),
        # SymPy wrote out all 32 fifths of the angle, for seconds.
        (r"(\sinh(6\frac{2}{5}))^{3}", r"= \sinh^{3}(\frac{32}{5}) \approx 27249621.14"),
        (r"(\cosh(1.3))^{2}-(\sinh(1.3))^{2}", "= 1"),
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
        # An integral's variable is its own, whatever a sum around it calls its index.
        (r"\sum_{n=1}^{3}\int_{0}^{1}n\,dn", r"= \frac{3}{2} = 1.5"),
        (r"\sum_{n=1}^{2}\int_{0}^{n}n\,dn", r"= \frac{5}{2} = 2.5"),
        (r"\sum_{n=1}^{3}\int_{0}^{1}nx\,dx", "= 3"),
        # A bare number is an angle in degrees, however the call is written.
        (r"(\sin(30))^{2}", r"= \frac{1}{4} = 0.25"),
        (r"\sin^{2}(30)", r"= \frac{1}{4} = 0.25"),
        (r"\cos^{2}(-60)", r"= \frac{1}{4} = 0.25"),
        (r"\sin^{2}(\frac{\pi }{6})", r"= \frac{1}{4} = 0.25"),
        (r"\sin^{2}(\arcsin(\frac{1}{2}))", r"= \frac{1}{4} = 0.25"),
        (r"\tan^{2}(\tan^{-1}(2))", "= 4"),
        (r"\sin^{2}(2\mathrm{rad})", r"= \sin^{2}(2 \mathrm{rad}) \approx 0.8268218104"),
        (r"2\frac{1}{2}^{\circ }", r"= \frac{\pi}{72} \approx 0.0436332313"),
        # Typed bare, a power groups to the right and takes no fraction beside it.
        ("x^2^3", "= x^{8}"),
        ("(x^2)^3", "= x^{6}"),
        ("x^-2", r"= \frac{1}{x^{2}}"),
        (r"x\cdot 2^3\frac{1}{2}", "= 4 x"),
        # A fraction typed beside a division sign is one number.
        (r"x+2\div1/4", "= x + 8"),
        (r"\frac{3!}{1}", "= 6"),
        # Names typed without their backslash.
        ("ln(2)+ln(2)", r"= \ln 4 \approx 1.386294361"),
        ("x+xy+x", r"= x \left(y + 2\right)"),
        ("sin^{2}(30)", r"= \frac{1}{4} = 0.25"),
        ("pi+pi", r"= 2 \pi \approx 6.283185307"),
        # The real cube root, where SymPy's own is complex.
        (r"\lim_{x\to -8}\sqrt[3]{x}", "= -2"),
        (r"\int_{0}^{8}\sqrt[3]{x}\,dx", "= 12"),
        # Two roots fit the page's one line.
        ("x^{2}-2x-2=0", r"x = 1 \pm \sqrt{3} \approx 2.73,\; -0.73"),
        ("2x^{2}+3x-4=0", r"x = \frac{-3 \pm \sqrt{41}}{4} \approx 0.85,\; -2.35"),
        ("x^{2}=10", r"x = \pm \sqrt{10} \approx \pm 3.16227766"),
        # A bare i is a letter, and so is a d over no dx.
        (r"i^{2}+i^{2}", "= 2 i^{2}"),
        (r"\frac{d+d}{2}", "= d"),
        (r"\frac{d}{2}+\frac{d}{2}", "= d"),
        (r"7\frac{1}{3}x=22", "x = 3"),
        (r"1\frac{1}{2}x=3", "x = 2"),
        (r"7 \frac{1}{3}x=22", "x = 3"),
        (r"7\,\frac{1}{3}x=22", "x = 3"),
        (r"x^{2}\frac{1}{2}=8", r"x = \pm 4"),
        (r"\frac{d}{2}=3", "d = 6"),
        (r"\frac{d+d}{2}=6", "d = 6"),
        (r"\frac{d}{dx}(x^{2})", "= 2 x"),
        # The d/d□ key's letter is in a box of its own.
        (r"\frac{d}{d{t}}t^{2}", "= 2 t"),
        (r"2+\frac{d}{d{t}}t^{2}", "= 2 t + 2"),
        (r"\frac{d}{d{\theta }}\theta ^{2}", r"= 2 \theta"),
        (r"\frac{d^{2}}{d{x}^{2}}x^{3}", "= 6 x"),
        (r"\frac{\partial}{\partial {x}}x^{2}", "= 2 x"),
        (r"\sum_{n=1}^{3}\frac{n}{n}", "= 3"),
        (r"\sum_{n=0}^{1}(\sum_{n=1}^{2}\frac{1}{n})", "= 3"),
        (r"\sum_{n=1}^{2}\frac{x-n}{x-n}", "= 2"),
        (r"\sum_{n=0}^{2}\frac{2^{n}}{n!}", "= 5"),
        (r"\sum_{i=1}^{2}\sum_{j=1}^{2}\frac{1}{i+j}", r"= \frac{17}{12} \approx 1.416666667"),
        (r"\sum_{n=1}^{\infty}\frac{1}{n(n+2)}", r"= \frac{3}{4} = 0.75"),
        (r"\sum_{n=0}^{\infty}\frac{x^{n}}{n!}", "= e^{x}"),
        (r"\sum_{n=-2}^{2}\frac{1}{n^{2}+1}", r"= \frac{12}{5} = 2.4"),
        (r"\sum_{n=-1}^{1}n", "= 0"),
        (r"2^-3\frac{1}{2}x=1", "x = 16"),
        (r"2^--3\frac{1}{2}x=4", "x = 1"),
        (r"-7\bmod 3+x", "= x + 2"),
        (r"x+7\bmod -3", "= x - 2"),
        (r"x\quad+x", "= 2 x"),
        ("x+0^{0}", "= x + 1"),
        ("(-4)^{0.5}", "= 2 i"),
        ("x\u2212x", "= 0"),
        ("x²+x²", "= 2 x^{2}"),
        ("x⁻¹+x⁻¹", r"= \frac{2}{x}"),
        ("x²⋅x", "= x^{3}"),
        ("πx+πx", r"= 2 \pi x"),
        ("x²=4", r"x = \pm 2"),
        ("x+1≤4", r"x \le 3"),
        ("x₁+x₁", "= 2 x_{1}"),
        (r"\sum_{n=0}^{1}\int_{1}^{2}\frac{1}{n}\,dn", r"= \ln 4 \approx 1.386294361"),
        (r"\sum_{n=0}^{2}C(4,n)", "= 11"),
        (r"\sum_{n=0}^{2}C(n,2)", "= 1"),
        (r"\sum_{n=1}^{2}(2n)!", "= 26"),
        (r"\sum_{n=2}^{4}(\frac{n(n-1)}{2})!", "= 727"),
        (r"\sum_{n=1}^{2}(\arctan(n+\mathrm{i})-\arctan(n+\mathrm{i}))", "= 0"),
        (r"\sum_{k=0}^{3}\binom{3}{k}", "= 8"),
        (r"\sum_{k=0}^{2}P(4,k)", "= 17"),
        (r"x\qquad+~x", "= 2 x"),
        (r"\sum_{n=1}^{2}(n\bmod n)", "= 0"),
        (r"\sum_{n=2}^{3}(\ln^{-2}(n)-\ln^{-2}(n))", "= 0"),
        (r"\sum_{n=1}^{2}\sin^{2}(n\pi)", "= 0"),
        (r"\lim_{x\to 2}(x+1)(x+2)", "= 12"),
        (r"\prod_{n=1}^{3}(n)", "= 6"),
        (r"\sum_{n=1}^{2}(n)(n+1)", "= 8"),
        (r"\sum_{n=1}^{2}n^{n-1}", "= 3"),
        (r"\sum_{n=1}^{\infty}\frac{1}{2^{n-3}}", "= 8"),
        (r"\sum_{n=0}^{2}x^{n}", "= x^{2} + x + 1"),
        (r"x+5-7\bmod 3", "= x + 4"),
        (r"x-2^{2}", "= x - 4"),
        (r"\sum_{n=\frac{2}{2}}^{3}n", "= 6"),
        (r"\prod_{n=\sqrt{4}}^{3}n", "= 6"),
        (r"\sum_{n=2}^{3}\log_{n}(n)", "= 2"),
        (r"\sum_{n=1}^{2}(\sqrt[n]{4})", "= 6"),
        (r"\sum_{n=1}^{2}(\ln(n)-\ln(n))", "= 0"),
        (r"\sum_{n=1}^{3}n!", "= 9"),
        (r"\sum_{n=0}^{\infty}\frac{1}{n!}", r"= e \approx 2.718281828"),
        (r"\sum_{n=1}^{2}\log_{2}(n)", "= 1"),
        (r"\sum_{n=0}^{3}\binom{3}{n}", "= 8"),
        (r"\sum_{n=0}^{2}\sin(\frac{n\pi}{2})", "= 1"),
        (r"x+x=\quad", "= 2 x"),
        (r"x+x\,=\,", "= 2 x"),
        ("2x<=6", r"x \le 3"),
        ("2x>=6", r"x \ge 3"),
        ("x^{2}>3", r"x < - \sqrt{3},\quad x > \sqrt{3}"),
        (r"\lim_{x\to +1}x^{2}", "= 1"),
        (r"\lim_{x\to -1}x^{3}", "= -1"),
        (r"(\sum_{n=1}^{2}\frac{2}{n})+(\sum_{n=0}^{3}n)", "= 9"),
        (r"\sum_{n=1}^{3}[n]+1", "= 7"),
        (r"\sin(2\mathrm{rad})+\mathrm{i}", r"= \sin(2 \mathrm{rad}) + i"),
        # Calculus is worked in radians, and says so beside a bare number.
        (r"\lim_{x\to 30}\sin(x)", r"= \sin(30 \mathrm{rad}) \approx -0.9880316241"),
        (r"\sum_{n=1}^{3}n^{2}+n+n", "= 26"),
        (r"\lim_{x\to 2}x^{2}+3", "= 7"),
        (r"\frac{x}{3}+0.5", r"= \frac{x}{3} + \frac{1}{2}"),
        # Past a float's range.
        (r"\exp(1000)", r"= e^{1000} \approx 1.970071114 \times 10^{434}"),
        (r"\exp(-1000)", r"= e^{-1000} \approx 5.075958898 \times 10^{-435}"),
        # A typed fraction with a percent is a ÷ like any other, before one too.
        (r"2/7\%\div 2", r"= \frac{100}{7} \approx 14.28571429"),
        (r"2/7 \%\div 2", r"= \frac{100}{7} \approx 14.28571429"),
        (r"2/7\,\%\div 2", r"= \frac{100}{7} \approx 14.28571429"),
        (
            r"\int_{0}^{\pi}\left|x-\frac{\pi}{2}\right|\,dx",
            r"= \frac{\pi^{2}}{4} \approx 2.4674011",
        ),
        (r"e^{x}=2", r"x = \ln 2 \approx 0.6931471806"),
        # Logs beside large numbers, and a power SymPy never returns from.
        (r"\ln(4)\div 10^{-5}", r"= 100000 \ln 4 \approx 138629.4361"),
        (r"\frac{\ln(1000)}{\ln(10)}+500", "= 503"),
        (r"\cosh(1)^{10.91}", r"= \cosh^{\frac{1091}{100}}(1) \approx 113.5847053"),
        (r"\cos(1\mathrm{rad})", r"= \cos(1 \mathrm{rad}) \approx 0.5403023059"),
        ("200!", r"\approx 7.886578674 \times 10^{374}"),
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
        "x+",
        r"\frac{}{}",
        r"\frac{0}{0}",
        # Two readers would take these differently.
        r"1\div 2x",
        r"\sum_{n=1}^{5}n+2",
        r"\frac{d}{dx}x^{2}+3",
        r"7\frac{4}{3}",
        r"\frac{1}{2}^{2}5",
        r"(\frac{1}{2})5",
        r"7\frac{1}{3}5",
        r"5\div\frac{1}{2}5",
        r"2\frac{1}{2}^{2}",
        r"\frac{3!!}{1}",
        r"3!!+\pi",
        r"\sum_{n=1}^{3}n^{2}+n+1",
        r"7\bmod 3x",
        r"\frac{d}{dx}(x^{2})\cdot x",
        r"\frac{d}{dx}y=3",
        r"\frac{d^{2}y}{dx^{2}}=3",
        r"\frac{d}{dx}[x^{2}]\cdot x",
        r"\frac{d}{dx}(x^{2})\div x",
        # Its first term is 0/0.
        r"\sum_{n=0}^{1}\frac{n}{n}",
        r"\prod_{n=0}^{1}\frac{n}{n}",
        r"\sum_{n=0}^{2}n\cdot n^{-1}",
        r"\sum_{n=0}^{1}(\ln(n)-\ln(n))",
        r"\sum_{n=1}^{2}\log_{n}(n)",
        r"\sum_{n=1}^{2}\log_{n-3}(n-3)",
        "x+1E-3",
        "x+0^{-1}",
        r"\sum_{n=0}^{1}(n^{n-1}-n^{n-1})",
        r"\prod_{n=1}^{3}(n)\cdot 2",
        r"\sum_{n=0}^{1}(n\bmod n)",
        r"\prod_{n=0}^{1}(1+n\bmod n)",
        r"\sum_{n=1}^{2}(\ln^{-2}(n)-\ln^{-2}(n))",
        r"\sum_{n=1}^{2}(\ln^{n-2}(n)-\ln^{n-2}(n))",
        r"\sum_{n=0}^{1}(\sqrt[-2]{n}-\sqrt[-2]{n})",
        r"\sum_{n=1}^{3}(C(3,n-2)-C(3,n-2))",
        r"\sum_{n=1}^{3}0\cdot\binom{n}{n-2}",
        r"\sum_{n=-1}^{1}C(n,0)",
        r"\sum_{n=1}^{2}((\frac{n}{2})!-(\frac{n}{2})!)",
        r"\prod_{n=1}^{2}\frac{(\frac{n}{2})!}{(\frac{n}{2})!}",
        r"\sum_{n=0}^{1}(\arctan(n+\mathrm{i})-\arctan(n+\mathrm{i}))",
        r"x\bmod 0",
        r"x+1e-3",
        r"x+2e+3",
        r"\prod_{n=1}^{2}\log_{n}(n)",
        r"\sum_{n=0}^{1}(\sqrt[n]{2}-\sqrt[n]{2})",
        r"\prod_{n=0}^{1}\frac{\sqrt[n]{2}}{\sqrt[n]{2}}",
        r"\sum_{n=0}^{1}\sum_{m=0}^{1}(\ln(n+m)-\ln(n+m))",
        r"\prod_{n=0}^{1}\frac{\ln(n+2)+\ln(n)}{\ln(n+2)+\ln(n)}",
        r"\sum_{n=0}^{1}(\tan(\frac{n\pi}{2})-\tan(\frac{n\pi}{2}))",
        r"\sum_{n=-1}^{1}(n!-n!)",
        r"\sum_{n=0}^{30}\frac{2^{n}-2^{30}}{2^{n}-2^{30}}",
        r"\prod_{n=0}^{30}\frac{2^{n}-2^{30}}{2^{n}-2^{30}}",
        r"\sum_{n=1}^{2}(\sum_{m=1}^{2}\frac{n-m}{n-m})",
        r"\sum_{n=0}^{1}(\sum_{m=1}^{2}\frac{n}{n})",
        r"\sum_{n=0}^{2}\frac{2^{n}-1}{2^{n}-1}",
        r"\int x\,dx^{2}",
        r"\int x\,dx!",
        r"\frac{dy}{dx}",
        r"\int_{-8}^{0}\sqrt[3]{x}\,dx",
        r"x+((3^{400})^{400})^{400}",
        # No number, nor is anything worked from it.
        r"1\div\tan(90^{\circ})",
        r"\left|1\div 0\right|",
        r"\tanh^{-1}(1)",
        r"\ln(0)",
        "P(10,000)",
        r"\frac{1}{\lim_{x\to 0^{+}}\frac{1}{x}}",
        r"\frac{2^{3}!}{1}",
        "x^{2}^{3}",
        "asin(x)+asin(x)",
        "sqrt(x)+sqrt(x)",
        # An angle in no unit, or in two.
        r"\sin^{2}(1+1)",
        r"\sin^{2}(30^{\circ }+15)",
        r"2x=\sin(30)",
        r"\exp(\exp(20))",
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
        r"\sinh(652)\bmod 23",  # no digit of it is left
        r"200+10\%",
    ],
)
def test_a_draft_shows_nothing(draft: str) -> None:
    assert calculate(f"${draft}$") is None


@pytest.mark.parametrize(
    "draft, kind",
    [
        (r"\sqrt{x}=-1", "no_solution"),
        ("2x+1=2x+1", "all_real"),
        # The unknown cancels on its own side.
        ("x-x=0", "all_real"),
        ("x-x=1", "no_solution"),
        (r"\sin(x)=2", "no_real_solution"),
    ],
)
def test_an_equation_with_no_one_solution_names_its_kind(draft: str, kind: str) -> None:
    answer = calculate(draft)
    assert answer is not None and (answer.kind, answer.latex) == (kind, "")


@pytest.mark.parametrize(
    "draft, kind",
    [
        ("2<3", "true"),
        ("3<2", "false"),
        ("3>2", "true"),
        (r"4\ne 4", "false"),
        (r"4\neq 5", "true"),
        ("4≠4", "false"),
        (r"2\leq 2", "true"),
        ("2<=1", "false"),
        ("3≥4", "false"),
        ("2+2=4", "true"),
        ("2+2=5", "false"),
        ("-5<-3", "true"),
        ("1<2<3", "true"),
        ("1<3<2", "false"),
        (r"\frac{1}{2}=0.5", "true"),
        (r"\frac{1}{3}=0.333", "false"),
        ("0.1+0.2=0.3", "true"),
        (r"\sqrt{2}<1.5", "true"),
        (r"\pi =3.14", "false"),
        (r"\sqrt{2}\sqrt{3}=\sqrt{6}", "true"),
        (r"\sqrt{3+2\sqrt{2}}=1+\sqrt{2}", "true"),
        ("3!=6", "true"),
        (r"\sin(30)=0.5", "true"),
        (r"\left|-3\right|>2", "true"),
        ("2^{100}>10^{30}", "true"),
        (r"\sum_{n=1}^{3}n=6", "true"),
        ("P(5,2)=20", "true"),
        (r"\mathrm{i}^{2}=-1", "true"),
        (r"\mathrm{i}\ne 1", "true"),
        (r"\int_{0}^{1}x\,dx=\frac{1}{2}", "true"),
        (r"\ln(4)\div 10^{-5}>3", "true"),
    ],
)
def test_a_comparison_of_numbers_is_true_or_false(draft: str, kind: str) -> None:
    answer = calculate(f"${draft}$")
    assert answer is not None and (answer.kind, answer.latex) == (kind, "")


@pytest.mark.parametrize(
    "draft",
    [
        "2<",
        "<3",
        "2==3",
        r"4\ne",
        r"\frac{1}{0}<2",
        r"\mathrm{i}<2",
        r"\infty >3",
        "2<3,4<5",
        r"2\approx 3",
        r"x\ne 3",
        "200+10\\%=220",  # 220 on a phone calculator, 200.1 to SymPy
        r"x+\int_{0}^{1}x\,dx=\frac{1}{2}+x",
    ],
)
def test_a_comparison_nobody_can_judge_shows_nothing(draft: str) -> None:
    assert calculate(f"${draft}$") is None


def test_a_call_inside_a_call_keeps_its_brackets() -> None:
    answer = calculate(r"\sin(\cos(x))+\sin(\cos(x))")
    assert answer is not None and answer.latex == r"= 2 \sin(\cos(x))"


_FIXTURE = Path(__file__).resolve().parents[7] / "docs" / "fixtures" / "live_answer_cases.json"
# Right here, and past the phone's own arithmetic: complex numbers, letters, calculus, values
# floating point cannot hold. The page never asks for the ones with no letter in them.
_THE_SERVERS = frozenset(
    "sqrt-negative log-negative complex divide-by-underflow tan-near-pole "
    "tan-nearer-pole difference-near-zero difference-typed-pi equation equals-outside-maths "
    "equals-with-answer inequality number-alone integral sum limit".split()
)


@pytest.mark.parametrize(
    "case",
    [
        case
        for case in json.loads(_FIXTURE.read_text(encoding="utf-8"))["cases"]
        if case["value"] is None or case["value"] == "undefined"
    ],
    ids=lambda case: case["id"],
)
def test_a_draft_the_phone_refuses_is_not_answered_here(case: dict[str, str]) -> None:
    assert (calculate(case["draft"]) is not None) == (case["id"] in _THE_SERVERS)
