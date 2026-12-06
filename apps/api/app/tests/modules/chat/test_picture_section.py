"""A drawn picture goes under the empty heading the reply gave its kind (``picture_section``)."""

from __future__ import annotations

import pytest

from app.modules.chat.picture_section import into_its_section

_GRAPH = '```graph\n{"type":"trajectory"}\n```'
_FIGURE = '```geometry\n{"type":"figure","shape":"cube"}\n```'

# Lena n19 (STEM round, 2026-12-06): the reply's description went, "### Graph" stood empty
# and the graph came at the reply's end.
_N19 = (
    "### Graph\n\n---\n\n### Asymptote\n\nThe asymptote of $y = 2^x - 1$ is a horizontal "
    "line.\n\n**Answer**\n\n$y = -1$"
)


@pytest.mark.parametrize(
    ("text", "placed"),
    [
        (_N19, f"### Graph\n\n{_GRAPH}\n\n---\n\n### Asymptote"),
        # A heading straight over one of its rank, or the reply's end.
        ("## Steps\n\n### Graph\n\n### Working\n\nx = 2", f"### Graph\n\n{_GRAPH}\n\n### Working"),
        # A sketch names either kind.
        ("The curve rises.\n\n### Sketch", f"### Sketch\n\n{_GRAPH}\n"),
    ],
)
def test_a_picture_goes_under_the_empty_heading_that_names_it(text: str, placed: str) -> None:
    out = into_its_section(text, [_GRAPH])
    assert out is not None and placed in out and out.count(_GRAPH) == 1


def test_each_picture_goes_under_the_heading_of_its_kind() -> None:
    """Round 1 review: a figure and a graph described under "### Diagram" and "### Graph"
    both went under "### Diagram", "### Graph" left empty."""
    text = "### Diagram\n\n---\n\n### Graph\n\n---\n\n### Answer\n\nx = 2"
    out = into_its_section(text, [_GRAPH, _FIGURE])
    assert out == (
        f"### Diagram\n\n{_FIGURE}\n\n---\n\n### Graph\n\n{_GRAPH}\n\n---\n\n### Answer\n\nx = 2\n"
    )


@pytest.mark.parametrize(
    ("text", "placed", "last"),
    [
        # A graph never goes under a heading that names a diagram: it goes under the reply.
        ("### Diagram\n\n---\n\n### Answer\n\nx = 2", f"### Diagram\n\n{_FIGURE}", _GRAPH),
        # A second graph shares the heading the first took.
        ("### Graph\n\n### Answer\n\nx = 2", f"### Graph\n\n{_GRAPH}\n\n{_GRAPH}", "x = 2"),
        # A flow chart is a diagram, not a chart.
        ("### Flow chart\n\n### Answer\n\nx = 2", f"### Flow chart\n\n{_FIGURE}", _GRAPH),
    ],
)
def test_a_picture_with_no_heading_of_its_kind(text: str, placed: str, last: str) -> None:
    pictures = [_GRAPH, _GRAPH] if "### Graph" in text else [_FIGURE, _GRAPH]
    out = into_its_section(text, pictures)
    assert out is not None and placed in out and out.rstrip().endswith(last)


@pytest.mark.parametrize(
    "text",
    [
        # The section has its words: the picture keeps its place at the end.
        "### Graph\n\nThe curve rises through (0, 0).\n\n### Answer\n\ny = -1",
        # An empty heading that names no picture, or a sub-heading under it.
        "### Working\n\n---\n\nx = 2",
        "## Graph\n\n### Shape\n\nIt rises.",
        "No heading at all.",
        # The only empty picture heading names the other kind.
        "### Diagram\n\n---\n\nx = 2",
    ],
)
def test_no_empty_picture_heading_places_nothing(text: str) -> None:
    assert into_its_section(text, [_GRAPH]) is None
