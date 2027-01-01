/**
 * A server-drawn plot in the chat: a ```graph fence of type `plot` renders with the function
 * graph's own canvas (SVG where Skia is not linked, as in Expo Go), with every region, line
 * and point the server sent and a legend of the server's equations. The bodies are the server's
 * own (docs/fixtures/plot_fences.json).
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react-native";
import { Gesture } from "react-native-gesture-handler";

import { FunctionGraphBlock } from "@/components/rich/FunctionGraphBlock";
import { plotDrawing } from "@/components/rich/plotDrawing";
import { PLOT_NEUTRAL, plotColor, plotStroke } from "@/components/rich/plotPaint";
import { parsePlotGraph } from "@/lib/math/plotGraph";
import { lightTheme } from "@/lib/theme/colors";

jest.mock("@/lib/skiaAvailability", () => ({ isSkiaAvailable: () => false }));

declare const __dirname: string;
const { readFileSync } = jest.requireActual<{
  readFileSync(path: string, encoding: "utf8"): string;
}>("node:fs");
const { join } = jest.requireActual<{ join(...parts: string[]): string }>("node:path");

type Case = { id: string; body: Record<string, unknown> };
const CASES: Case[] = JSON.parse(
  readFileSync(join(__dirname, "../../../../docs/fixtures/plot_fences.json"), "utf8"),
).cases;
const body = (id: string) => CASES.find((c) => c.id === id)!.body;
const content = (id: string) => JSON.stringify(CASES.find((c) => c.id === id)!.body);

describe("a plot fence", () => {
  it("opens the same sampled layers and legend, closes and reopens", async () => {
    await render(<FunctionGraphBlock content={content("c029")} />);
    for (let i = 0; i < 2; i++) {
      await fireEvent.press(screen.getByTestId("graph-expand"));
      const viewer = within(screen.getByTestId("full-screen-modal-page"));
      expect(viewer.getAllByTestId("plot-line-asymptote")).toHaveLength(2);
      expect(viewer.getByText("x = 2")).toBeTruthy();
      await fireEvent.press(screen.getByTestId("graph-close"));
      expect(screen.queryByTestId("graph-close")).toBeNull();
    }
  });

  it("draws editable functions on a supplied plot inside and outside the explorer", async () => {
    await render(<FunctionGraphBlock content={content("c029")} />);
    await fireEvent.press(screen.getByTestId("graph-add-function"));
    await fireEvent.changeText(screen.getByTestId("graph-expr-input-0"), "y < 2x");
    expect(screen.getByTestId("graph-shade-0")).toBeTruthy();
    await fireEvent.press(screen.getByTestId("graph-expand"));
    const viewer = within(screen.getByTestId("full-screen-modal-page"));
    expect(viewer.getByTestId("graph-shade-0")).toBeTruthy();
    await fireEvent.press(viewer.getByTestId("graph-hide-0"));
    expect(viewer.queryByTestId("graph-shade-0")).toBeNull();
    await fireEvent.press(viewer.getByTestId("graph-hide-0"));
    await fireEvent.press(viewer.getByTestId("graph-expr-input-0-math"));
    await fireEvent.changeText(viewer.getByTestId("graph-expr-input-0"), "x^2");
    expect(viewer.queryByTestId("graph-shade-0")).toBeNull();
    await fireEvent.press(screen.getByTestId("graph-close"));
    await fireEvent.press(screen.getByTestId("graph-remove-0"));
    expect(screen.queryByTestId("graph-hide-0")).toBeNull();
    expect(screen.getAllByTestId("plot-line-asymptote")).toHaveLength(2);
  });

  it.each([
    { type: "points", points: [{ x: 1, y: 2, label: "A" }, { x: 3, y: 1, label: "B" }],
      x_min: -1, x_max: 5, y_min: -1, y_max: 5 },
    { type: "vertical", expr: "x = 2", points: [], x: 2 },
    { type: "inequality", expr: "y < 2*x", a: -2, b: 1, c: 0, comparator: "<",
      x_min: -10, x_max: 10, y_min: -10, y_max: 10, points: [] },
  ])("accepts another relation on a $type graph", async (graph) => {
    await render(<FunctionGraphBlock content={JSON.stringify(graph)} />);
    await fireEvent.press(screen.getByTestId("graph-add-function"));
    await fireEvent.changeText(screen.getByTestId("graph-expr-input-0"), "y > x");
    expect(screen.getByTestId("graph-shade-0")).toBeTruthy();
    await fireEvent.press(screen.getByTestId("graph-expand"));
    const viewer = within(screen.getByTestId("full-screen-modal-page"));
    expect(viewer.getByTestId("graph-shade-0")).toBeTruthy();
  });

  it.each([
    { type: "points", points: [{ x: -3, y: -3, label: "A" }] },
    { ...body("c029"), type: "plot", equal: false },
  ])("docks both scales in a fractional $type window away from zero", async (source) => {
    const fence = {
      ...source,
      x_min: -4, x_max: -2, y_min: -4, y_max: -2,
    };
    await render(<FunctionGraphBlock content={JSON.stringify(fence)} />);
    if (source.type === "plot") await fireEvent.press(screen.getByTestId("graph-expand"));
    const scope = source.type === "plot" ? within(screen.getByTestId("full-screen-modal-page")) : screen;
    const svg = scope.getByTestId("base-graph").queryAll(node => node.type === "RNSVGSvgView")[0];
    const labels = svg.queryAll(node => node.props.content === "-3.5");
    expect(labels).toHaveLength(2);
    for (const label of labels) {
      const { x, y } = label.parent!.props;
      expect(x[0]).toBeGreaterThanOrEqual(0);
      expect(x[0]).toBeLessThanOrEqual(svg.props.width);
      expect(y[0]).toBeGreaterThanOrEqual(0);
      expect(y[0]).toBeLessThanOrEqual(svg.props.height);
    }
  });

  it("keeps a negative y tick entirely visible when the axis docks on the left", async () => {
    const fence = {
      type: "points", points: [{ x: 3, y: -3, label: "A" }],
      x_min: 2, x_max: 4, y_min: -4, y_max: -2,
    };
    await render(<FunctionGraphBlock content={JSON.stringify(fence)} />);
    const svg = screen.getByTestId("base-graph").queryAll(node => node.type === "RNSVGSvgView")[0];
    const [label] = svg.queryAll(node => node.props.content === "-3.5");
    const { x, font } = label.parent!.props;
    const width = label.props.content.length * font.fontSize * 0.65;
    const left = x[0] - (font.textAnchor === "end" ? width : font.textAnchor === "middle" ? width / 2 : 0);
    expect(left).toBeGreaterThanOrEqual(0);
    expect(left + width).toBeLessThanOrEqual(svg.props.width);
  });

  it("keeps every y label on one side of a docked axis", async () => {
    const fence = {
      type: "points", points: [{ x: 3, y: 6, label: "A" }],
      x_min: 0, x_max: 10, y_min: 0, y_max: 12,
    };
    await render(<FunctionGraphBlock content={JSON.stringify(fence)} />);
    const svg = screen.getByTestId("base-graph").queryAll(node => node.type === "RNSVGSvgView")[0];
    const sides = ["8", "10"].map(tick => {
      const labels = svg.queryAll(node => node.props.content === tick);
      // The x axis writes its own 8 and 10, centred under their ticks.
      return labels.map(node => node.parent!.props.font.textAnchor).find(anchor => anchor !== "middle");
    });
    expect(sides).toEqual(["start", "start"]);
  });

  it.each([
    [[1, 60], [2, 120], [3, 180], { x_min: -5, x_max: 5, y_min: -181, y_max: 181 }, false],
    [[1, 1], [2, 3], [3, 2], { x_min: -5, x_max: 5, y_min: -5, y_max: 5 }, true],
  ] as const)("spreads the points %j, %j, %j in full screen", async (a, b, c, window, oneScale) => {
    const points = [a, b, c].map(([x, y], i) => ({ x, y, label: "ABC"[i] }));
    await render(<FunctionGraphBlock content={JSON.stringify({ type: "points", points, ...window })} />);
    await fireEvent.press(screen.getByTestId("graph-expand"));
    const page = within(screen.getByTestId("full-screen-modal-page"));
    const dots = page.getByTestId("base-graph").queryAll(node => node.type === "RNSVGCircle")
      .map(node => ({ x: Number(node.props.cx), y: Number(node.props.cy) }));
    expect(dots).toHaveLength(3);
    expect(dots[1].x - dots[0].x).toBeGreaterThan(15);
    const perX = dots[1].x - dots[0].x;
    const perY = (dots[0].y - dots[1].y) / (b[1] - a[1]);
    if (oneScale) expect(perY).toBeCloseTo(perX, 1);
  });

  it("uses a free series colour before reusing any of the supplied plot colours", async () => {
    const fence = {
      ...body("c029"),
      curves: [{ color: 0, label: "y = x²", segments: [[[-1, 1], [0, 0], [1, 1]]] }],
      lines: [{ start: [0, -1], end: [0, 1], role: "line", color: 1, label: "x = 0" }],
      regions: [], points: [],
    };
    await render(<FunctionGraphBlock content={JSON.stringify(fence)} />);
    await fireEvent.press(screen.getByTestId("graph-add-function"));
    const input = screen.getByTestId("graph-expr-input-0");
    expect(JSON.stringify(input.parent!.parent!.toJSON())).toContain(lightTheme.graphSeries[2]);
  });

  it("preserves equal units on the measured canvas after a layout change", async () => {
    const fence = { ...body("c029"), equal: true, x_min: -2, x_max: 2, y_min: -2, y_max: 2 };
    await render(<FunctionGraphBlock content={JSON.stringify(fence)} />);
    for (const width of [304, 336]) {
      await fireEvent(screen.getByTestId("graph-card"), "layout", { nativeEvent: { layout: { width } } });
      const { width: w, height: h } = screen.getByTestId("base-graph").props.style;
      expect(w).toBeGreaterThan(0);
      expect(h).toBe(w);
    }
  });

  it("accepts the independent variable on a time axis", async () => {
    const fence = { ...body("c029"), x_label: "t", y_label: "v" };
    await render(<FunctionGraphBlock content={JSON.stringify(fence)} />);
    await fireEvent.press(screen.getByTestId("graph-add-function"));
    await fireEvent.changeText(screen.getByTestId("graph-expr-input-0"), "y > t^2");
    expect(screen.getByTestId("graph-shade-0")).toBeTruthy();
  });

  it("draws a function in pieces apart, with its open and filled circles", async () => {
    await render(<FunctionGraphBlock content={content("c008")} />);
    expect(screen.getByTestId("plot-graph")).toBeTruthy();
    expect(screen.getAllByTestId(/^graph-hole-/)).toHaveLength(2);
    expect(screen.getAllByTestId(/^graph-mark-\d+$/)).toHaveLength(2);
  });

  it("draws asymptotes dashed and names them in the legend", async () => {
    await render(<FunctionGraphBlock content={content("c029")} />);
    expect(screen.getAllByTestId("plot-line-asymptote")).toHaveLength(2);
    expect(screen.getByText("x = 2")).toBeTruthy();
    expect(screen.getByText("y = x")).toBeTruthy();
    // The turning points' labels, the server's, set on the canvas; none of the phone's own.
    expect(screen.getAllByTestId(/^graph-mark-label-/)).toHaveLength(2);
  });

  it("strokes an asymptote in its curve's colour, so its legend row names that curve's", () => {
    expect(plotStroke(lightTheme, "asymptote", 1)).toEqual({ color: lightTheme.graphSeries[1], width: 1.5 });
  });

  it("paints the server's neutral colour as no curve's", () => {
    expect(plotColor(lightTheme, PLOT_NEUTRAL)).toBe(lightTheme.textSecondary);
    expect(plotStroke(lightTheme, "asymptote", PLOT_NEUTRAL).color).toBe(lightTheme.textSecondary);
  });

  it("draws a washer's region, its slice, its turn and the axis", async () => {
    await render(<FunctionGraphBlock content={content("washer")} />);
    expect(screen.getAllByTestId("plot-region-shade").length).toBeGreaterThan(0);
    expect(screen.getByTestId("plot-region-strip")).toBeTruthy();
    expect(screen.getByTestId("plot-region-mirror")).toBeTruthy();
    expect(screen.getByTestId("plot-line-axis")).toBeTruthy();
  });

  it("names what it plots when it labels nothing", async () => {
    const curves = [{ label: "", segments: [[[0, 0], [1, 1]]] }];
    const bare = { type: "plot", x_min: -1, x_max: 1, y_min: -1, y_max: 1, x_label: "t", y_label: "v", curves };
    await render(<FunctionGraphBlock content={JSON.stringify(bare)} />);
    // Never an empty label: the card names its graph (the key, where tests load no language).
    expect(screen.getByLabelText(/Graph of v\(t\)|rich\.graph_card_a11y/)).toBeTruthy();
  });

  it("refuses a plot it cannot read, as any graph", async () => {
    await render(<FunctionGraphBlock content={JSON.stringify({ type: "plot", x_min: 1, x_max: 0 })} />);
    expect(screen.queryByTestId("plot-graph")).toBeNull();
    expect(screen.queryByTestId("graph-expand")).toBeNull();
  });
});

describe("plotDrawing", () => {
  const drawing = (id: string) => plotDrawing(parsePlotGraph(JSON.stringify(body(id)))!, lightTheme);

  it("hands a function in pieces to the function graph apart, with its circles (round 3, c008)", () => {
    const { drawn, points } = drawing("c008");
    expect(points.holes).toHaveLength(2);
    expect(points.marks).toHaveLength(2);
    // Three pieces drawn apart: never one line across a jump.
    expect(drawn[0].segments).toHaveLength(3);
  });

  it("draws asymptotes as layers of their own, named in the legend (c029)", () => {
    const { drawn, layers, legend, points } = drawing("c029");
    expect(layers.lines.filter((l) => l.role === "asymptote")).toHaveLength(2);
    expect(legend.map((row) => row.label)).toEqual(expect.arrayContaining(["x = 2", "y = x"]));
    expect(drawn[0].segments).toHaveLength(2);
    expect(points.marks.map((m) => m.label)).toEqual(["(0, \u22122)", "(4, 6)"]);
  });

  it("paints a point in the neutral colour as the lines are, not as a curve's", () => {
    const graph = { ...body("c008"), points: [{ x: 0, y: 0, open: false, label: "", color: PLOT_NEUTRAL }] };
    const { points } = plotDrawing(parsePlotGraph(JSON.stringify(graph))!, lightTheme);
    expect(points.marks[0].color).toBe(lightTheme.textSecondary);
  });

  it("names a nearest point's distance in the legend, and dots no curve sample", () => {
    const line = { start: [0, 2], end: [1.2, 1.5], role: "segment", label: "≈ 1.323", color: 2 };
    const graph = { ...body("c008"), lines: [line] };
    const { legend, drawn } = plotDrawing(parsePlotGraph(JSON.stringify(graph))!, lightTheme);
    expect(legend.map((row) => row.label)).toContain("≈ 1.323");
    expect(drawn.every((series) => series.marked === false)).toBe(true);
  });

  it("draws a washer's region, its slice and the slice turned about the axis", () => {
    const { layers } = drawing("washer");
    expect(layers.regions.map((r) => r.kind).sort()).toEqual(["mirror", "shade", "strip"]);
    expect(layers.lines.filter((l) => l.role === "axis")).toHaveLength(1);
  });
});

it("pans both renderers together and restores the supplied window on reopen", async () => {
  const handlers: { begin?: () => void; move?: (event: { translationX: number; translationY: number }) => void }[] = [];
  const last = () => handlers.at(-1)!;
  const original = Gesture.Pan;
  const pan = jest.spyOn(Gesture, "Pan").mockImplementation(() => {
    const current: (typeof handlers)[number] = {};
    // Capture the JS viewport pan. The Skia pan commits on end instead.
    const chain = new Proxy(original(), {
      get: (_, key) => (callback: unknown) => {
        if (key === "onBegin") current.begin = callback as typeof current.begin;
        if (key === "onUpdate" && current.begin) {
          current.move = callback as typeof current.move;
          handlers.push(current);
        }
        if (key === "onEnd" && last() === current) handlers.pop();
        return chain;
      },
    });
    return chain;
  });
  try {
    const content = JSON.stringify({
      type: "plot", x_min: -4, x_max: 4, y_min: -4, y_max: 4,
      curves: [{ label: "y = 1", segments: [[[-4, 1], [4, 1]]], color: 0 }],
      points: [], lines: [], regions: [],
    });
    await render(<FunctionGraphBlock content={content} />);
    await fireEvent.press(screen.getByTestId("graph-add-function"));
    await fireEvent.changeText(screen.getByTestId("graph-expr-input-0"), "1");
    const open = () => fireEvent.press(screen.getByTestId("graph-expand"));
    const positions = () => {
      const page = within(screen.getByTestId("full-screen-modal-page"));
      const svg = page.getByTestId("base-graph").queryAll(n => n.type === "RNSVGSvgView");
      expect(svg).toHaveLength(2);
      return svg.map(layer => {
        const path = layer.queryAll(n => n.type === "RNSVGPath" && n.props.strokeWidth === 2.5)[0];
        return Number(path.props.d.split(/[ ,]/)[1]);
      });
    };
    await open();
    const initial = positions();
    expect(initial[0]).toBeCloseTo(initial[1], 1);
    await act(async () => { last().begin!(); last().move!({ translationX: 0, translationY: 30 }); });
    const moved = positions();
    expect(moved[0]).toBeCloseTo(initial[0] + 30, 1);
    expect(moved[1]).toBeCloseTo(moved[0], 1);
    await fireEvent.press(screen.getByTestId("graph-close"));
    await open();
    expect(positions()).toEqual(initial);
  } finally {
    pan.mockRestore();
  }
});
