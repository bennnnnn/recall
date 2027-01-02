import { fireEvent, render, within } from "@testing-library/react-native";

import { FunctionGraphBlock } from "@/components/rich/FunctionGraphBlock";

jest.mock("@/lib/skiaAvailability", () => ({ isSkiaAvailable: () => true }));

jest.mock("@shopify/react-native-skia", () => {
  const { createElement } = jest.requireActual("react");
  const { View } = jest.requireActual("react-native");
  const actual = jest.requireActual("@shopify/react-native-skia");
  const Make = () => {
    const builder = actual.Skia.PathBuilder.Make();
    let lines = 0;
    builder.lineTo = () => { lines++; return builder; };
    builder.detach = () => ({ lines });
    return builder;
  };
  return {
    ...actual,
    Skia: { ...actual.Skia, PathBuilder: { ...actual.Skia.PathBuilder, Make } },
    Path: (props: { style?: string; strokeWidth?: number; path?: { value?: { lines: number } } }) =>
      props.style === "stroke" && props.strokeWidth === 2.5 && props.path?.value?.lines
        ? createElement(View, { testID: "native-series" })
        : null,
  };
});

describe("native math graphs", () => {
  it("draws all five supplied curves on the card and in the explorer", async () => {
    const content = JSON.stringify({
      type: "plot", x_min: -1, x_max: 1, y_min: -1, y_max: 5,
      curves: Array.from({ length: 5 }, (_, y) => ({
        label: `y = ${y}`, color: y, segments: [[[-1, y], [1, y]]],
      })),
      points: [], lines: [], regions: [],
    });
    const { getByTestId } = await render(<FunctionGraphBlock content={content} />);
    const card = within(getByTestId("plot-graph-skia"));
    expect(card.getAllByTestId("native-series")).toHaveLength(5);
    await fireEvent.press(getByTestId("graph-expand"));
    const modal = within(getByTestId("full-screen-modal-page"));
    const plot = within(modal.getByTestId("plot-graph-skia"));
    expect(plot.getAllByTestId("native-series")).toHaveLength(5);
  });

  it("uses Skia for the inline function card", async () => {
    const content = JSON.stringify({
      type: "function",
      expr: "x**2",
      points: [
        [-2, 4],
        [0, 0],
        [2, 4],
      ],
    });
    const { getByTestId } = await render(<FunctionGraphBlock content={content} />);

    expect(getByTestId("skia-graph-card")).toBeOnTheScreen();
  });

  it("lets the expanded Skia canvas receive pinch and pan touches", async () => {
    const content = JSON.stringify({
      type: "function",
      expr: "x**2",
      points: [
        [-2, 4],
        [0, 0],
        [2, 4],
      ],
    });
    const { getByTestId } = await render(<FunctionGraphBlock content={content} />);

    await fireEvent.press(getByTestId("graph-expand"));

    expect(getByTestId("graph-interaction-surface").props.pointerEvents).toBe("box-only");
    expect(getByTestId("skia-graph-canvas")).toBeOnTheScreen();
  });

  it("uses Skia for a number-line solution", async () => {
    const content = JSON.stringify({
      type: "number_line",
      expr: "x > 3",
      title: "x > 3",
      intervals: [{ start: 3, end: null, start_inclusive: false, end_inclusive: false }],
    });
    const { getByTestId } = await render(<FunctionGraphBlock content={content} />);

    expect(getByTestId("skia-number-line-canvas")).toBeOnTheScreen();
  });

  it("uses Skia for a two-dimensional inequality", async () => {
    const content = JSON.stringify({
      type: "inequality",
      expr: "x + y <= 2",
      title: "x + y <= 2",
      comparator: "<=",
      a: 1,
      b: 1,
      c: 2,
      x_min: -5,
      x_max: 5,
      y_min: -5,
      y_max: 5,
      points: [],
    });
    const { getByTestId } = await render(<FunctionGraphBlock content={content} />);

    expect(getByTestId("skia-inequality-canvas")).toBeOnTheScreen();
  });
});
