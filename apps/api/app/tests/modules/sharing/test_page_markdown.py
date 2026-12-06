"""A shared message's markdown is escaped first: only the renderer's own tags reach the page."""

from __future__ import annotations

import re
import time

import pytest

from app.modules.sharing.page_copy import page_copy
from app.modules.sharing.page_markdown import PageWords, markdown_html

_WORDS = PageWords.of(page_copy("en"))
# Every tag the renderer writes; anything else in its output came from the message.
_ALLOWED_TAGS = {
    "a", "blockquote", "br", "code", "del", "div", "em", "h2", "h3", "h4", "h5", "h6", "hr",
    "li", "ol", "p", "pre", "span", "strong", "table", "tbody", "td", "th", "thead", "tr", "ul",
}  # fmt: skip
_TAG = re.compile(r"<\s*/?\s*([a-zA-Z][a-zA-Z0-9]*)")


def _render(text: str) -> str:
    return markdown_html(text, _WORDS)


def _tags(rendered: str) -> set[str]:
    return {name.lower() for name in _TAG.findall(rendered)}


@pytest.mark.parametrize(
    "attack",
    [
        "<script>alert(1)</script>",
        "<img src=x onerror=alert(1)>",
        '<a href="javascript:alert(1)">x</a>',
        "[click](javascript:alert(1))",
        "[click](data:text/html;base64,PHNjcmlwdD4=)",
        '[x](https://ok.example/" onmouseover="alert(1))',
        "**<svg onload=alert(1)>**",
        "`</code><script>alert(1)</script>`",
        "$</span><script>alert(1)</script>$",
        "| a |\n|---|\n| <iframe src=//evil> |",
        "```html\n<script>alert(1)</script>\n```",
        "```email\n<img src=x onerror=alert(1)>\n```",
        "> <style>body{display:none}</style>",
        "# <h1 onclick=alert(1)>",
        "0 placeholder smuggling",
    ],
)
def test_markdown_html_writes_no_tag_or_handler_from_the_message(attack: str) -> None:
    rendered = _render(attack)

    assert _tags(rendered) <= _ALLOWED_TAGS, rendered
    hrefs = re.findall(r'href="([^"]*)"', rendered)
    assert all(href.startswith(("https://", "http://", "mailto:")) for href in hrefs), hrefs
    assert not re.search(r"<[^>]*\son\w+=", rendered), rendered


def test_links_open_safely_and_only_for_web_and_mail() -> None:
    rendered = _render("[site](https://example.com/a?b=1&c=2) and mailto:x and https://x.org/p.")

    assert (
        '<a href="https://example.com/a?b=1&amp;c=2" rel="nofollow noopener noreferrer" '
        'target="_blank">site</a>'
    ) in rendered
    assert 'href="https://x.org/p"' in rendered
    assert rendered.count("<a ") == 2


@pytest.mark.parametrize(
    "text", ["https://x.com/a$b$c", "[t](https://x.com/\\(y\\))", "https://x.com/`c`"]
)
def test_a_link_address_never_takes_in_maths_or_code(text: str) -> None:
    # Put back inside href, the span's quote closed the attribute and added its own.
    for anchor in re.findall(r"<a [^>]*>", _render(text)):
        assert re.fullmatch(
            r'<a href="[^"<>]*" rel="nofollow noopener noreferrer" target="_blank">', anchor
        ), anchor


def test_blocks_render_as_html() -> None:
    rendered = _render(
        "## Title\n\nSome **bold** and *italic* and ~~gone~~ and `code`.\n\n"
        "1. one\n2. two\n   - nested\n\n"
        "| Name | Value |\n|:--|--:|\n| a | 1 |\n\n"
        "> quoted\n\n---\n"
    )

    for fragment in (
        "<h3>Title</h3>",
        "<strong>bold</strong>",
        "<em>italic</em>",
        "<del>gone</del>",
        "<code>code</code>",
        "<ol><li>one</li><li>two<ul><li>nested</li></ul></li></ol>",
        "<th>Name</th><th>Value</th>",
        "<td>a</td><td>1</td>",
        "<blockquote><p>quoted</p></blockquote>",
        "<hr>",
    ):
        assert fragment in rendered, (fragment, rendered)


def test_maths_goes_to_katex_escaped_and_prices_stay_text() -> None:
    rendered = _render("Inline $x<1$ and \\(y\\), costs $5 and $10.\n\n$$\n\\frac{a}{b}\n$$")

    assert '<span class="math-inline" data-tex data-display="0">x&lt;1</span>' in rendered
    assert '<span class="math-inline" data-tex data-display="0">y</span>' in rendered
    assert "costs $5 and $10." in rendered
    assert '<div class="math-display" data-tex data-display="1">\\frac{a}{b}</div>' in rendered


def test_cards_the_page_cannot_draw_point_to_the_app() -> None:
    for lang in ("chart", "graph", "simulation", "geometry", "molecule3d", "calculator", "quiz"):
        rendered = _render(f'```{lang}\n{{"secret": "value"}}\n```')
        assert rendered == '<div class="in-app">Open in Raylem to see this</div>'


def test_answer_card_shows_its_value_without_headers() -> None:
    rendered = _render("```answer\nverified: true\npart: a\nx = 2\n```")

    assert "verified" not in rendered and "part:" not in rendered
    assert '<div class="answer-label">Answer</div>' in rendered
    assert 'data-tex data-display="1">x = 2</div>' in rendered


def test_code_blocks_are_escaped_and_labelled() -> None:
    rendered = _render('```python\nprint("<hi>")\n```')

    assert '<div class="code-lang">python</div>' in rendered
    assert "print(&quot;&lt;hi&gt;&quot;)" in rendered


def test_attachment_lines_are_named_in_the_page_language() -> None:
    rendered = markdown_html("Look\n[photo]\n[file]", PageWords.of(page_copy("es")))

    assert '<span class="attachment">Foto</span>' in rendered
    assert '<span class="attachment">Archivo</span>' in rendered


@pytest.mark.wall_clock
@pytest.mark.parametrize(
    "worst",
    [
        "*" * 20_000,
        "**a" * 7_000,
        "$" * 20_000,
        "`" * 20_000,
        "[" * 10_000 + "](" * 5_000,
        "https://" + "a" * 20_000,
        "| a " * 5_000 + "\n" + "|---" * 5_000,
        "  - x\n" * 5_000,
        "> " * 5_000 + "x",
        "\\(" * 10_000,
        # Display openers never closed: each one once scanned every line after it.
        "$$a\n" * 8_000,
        "\\[a\n" * 8_000,
    ],
)
def test_markdown_html_stays_fast_on_a_long_worst_case(worst: str) -> None:
    started = time.perf_counter()
    _render(worst)
    assert time.perf_counter() - started < 1.0
