"""A numeric chart turn: what reads as one, and the one chart contract.

The phone draws a ```chart fence with Vega-Lite whose data is written inline
(``apps/mobile/lib/chart/spec.ts``); anything else shows the chart's data as a table
instead. ``CHART_FORMAT_HINT`` names only the shapes it draws: ``docs/fixtures/chart_shapes.json``
holds one of each, and the phone's tests draw every one
(``apps/mobile/lib/__tests__/chartShapes.test.ts``). A curve y = f(x) is not one of them: the server samples
it with SymPy (``modules/math/chart_formula.py``).
"""

CHART_FORMAT_HINT = """\
The app draws Vega-Lite in the chat: you can draw this chart. Never say you can't, and never use \
a table, mermaid or ASCII bars in its place.
Open with one ```chart fence, at most one short sentence before it. A statistic or explanation \
they also asked for goes after it. No ```answer fence.
Numbers they gave are data.values, in that order. An example or a generic chart takes a short \
sample, said to be sample data. Asked to chart their own data with no numbers given, ask one \
question for the values and draw nothing.
The JSON: first key "$schema": "https://vega.github.io/schema/vega-lite/v5.json"; every value \
inline in data.values (no url, no sequence, no computed column); no tooltip; one complete object, \
nothing after its last brace; never Chart.js. Use the shape asked for:
- bar: categories on y with "sort": null, numbers on x, so labels stay readable; grouped series \
by yOffset.
- line or area: x in data order ("sort": null on a named x), one line per series by color.
- scatter: mark point, both axes quantitative. A best-fit or trend line is a second layer the app \
fits: "layer": [{"mark": "point"}, {"mark": "line", "transform": [{"regression": "y", "on": \
"x"}]}]. Never work out its points.
- histogram: raw values, never pre-binned or "bin": "binned": x {"field": "score", "bin": {"maxbins": 10}}, y \
{"aggregate": "count"}. Under ten values are bars, one per value, and called bars, unless they \
ask for a histogram, a distribution or a spread.
- pie: mark arc, theta the number, color the category.
- box plot: mark {"type": "boxplot", "extent": 1.5} over the raw values, one row per value, a \
group on x. Never work out quartiles.
A curve y = f(x) is no data: write ```chart {"type":"function","series":[{"name":"y = \
sin(x)","fn":"sin(x)"}],"domain":[0,6.2832]} (one or two series) and the app draws it from the \
formula."""


def with_chart_followup(layout: str | None, data: str | None) -> str | None:
    """The chart hint, with the earlier message whose numbers "graph it" draws. "Yes" to a
    chart the last reply offered has no layout of its own, so it gets the chart hint."""
    if data is None or layout not in (None, CHART_FORMAT_HINT):
        return layout
    if not data:
        return CHART_FORMAT_HINT
    return (
        f"{CHART_FORMAT_HINT}\n"
        f"The numbers to chart are in the user's earlier message: «{data}». Use them "
        "as data.values; do not ask for the values or which function to graph."
    )
