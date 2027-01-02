import { act, cleanup, fireEvent, render } from "@testing-library/react-native";
import { Dimensions } from "react-native";

import { nestedAccessibleElements } from "@/components/__tests__/a11yTree";
import { readLine, type Element } from "@/components/__tests__/support/mathInk";
import { RelatedPromptLines } from "@/features/suggestions/components/RelatedPromptLines";
import { spokenPrompt } from "@/features/suggestions/model/promptMath";
import * as richMathBody from "@/components/rich/RichMathBody";
import * as sentry from "@/lib/sentry";

const PHYSICS =
  "Why is the force the product of mass and acceleration for this object?";
const MATH =
  "Why does the equation X^2 = 9 have two solutions, +3 and -3, instead of just one?";

describe("RelatedPromptLines", () => {
  afterEach(() => {
    cleanup();
  });

  it("keeps lines it cannot draw to themselves: nothing reaches the chat's boundary", async () => {
    // React logs every caught render error; the report below is the point.
    const consoleError = jest.spyOn(console, "error").mockImplementation(() => {});
    const report = jest.spyOn(sentry, "reportBoundaryError").mockImplementation(() => {});
    const draw = jest.spyOn(richMathBody, "RichMathBody").mockImplementation(() => {
      throw new Error("cannot draw this line");
    });
    try {
      const view = await render(<RelatedPromptLines prompts={[MATH]} onSelect={jest.fn()} />);
      expect(view.queryAllByRole("button")).toHaveLength(0);
      expect(report.mock.calls.map(([area, error]) => [area, error.message])).toEqual([
        ["related_prompts", "cannot draw this line"],
      ]);
      // New lines (the next reply's) start clean.
      draw.mockRestore();
      await view.rerender(<RelatedPromptLines prompts={[PHYSICS]} onSelect={jest.fn()} />);
      expect(view.getAllByRole("button")).toHaveLength(1);
    } finally {
      draw.mockRestore();
      report.mockRestore();
      consoleError.mockRestore();
    }
  });

  it("sends the full question when the line is pressed", async () => {
    const onSelect = jest.fn();
    const { getByLabelText, getAllByRole, getAllByTestId, queryByText } =
      await render(<RelatedPromptLines prompts={[MATH, PHYSICS]} onSelect={onSelect} />);

    expect(queryByText("X^2 = 9")).toBeNull();
    expect(getAllByRole("button")).toHaveLength(2);
    // A rule between the two rows, none above the first or below the last.
    expect(getAllByTestId("related-prompt-divider")).toHaveLength(1);

    await act(async () => {
      fireEvent.press(getByLabelText(spokenPrompt(MATH)));
    });
    expect(onSelect).toHaveBeenCalledWith(MATH);
    await act(async () => {
      fireEvent.press(getByLabelText(PHYSICS));
    });
    expect(onSelect).toHaveBeenLastCalledWith(PHYSICS);
  });

  it("draws a text group's command as its character, never its source", async () => {
    // A chip read "What if θ was 45^\textdegree instead?" under the incline problem.
    const { toJSON, queryByText } = await render(
      <RelatedPromptLines
        prompts={[String.raw`What if $\theta$ was $45^\text{\textdegree}$ instead?`]}
        onSelect={jest.fn()}
      />,
    );
    expect(queryByText(/textdegree|\\/)).toBeNull();
    expect(readLine(toJSON() as Element)).toContain("°");
  });

  it("draws a word symbol the server set upright as its words", async () => {
    // Under Free's shirt reply a chip read "What if $discount_{rate} =
    // 30\text{\textbackslash}\text%$?" (2026-12-01); the server now sends it repaired.
    const { toJSON, queryByText } = await render(
      <RelatedPromptLines
        prompts={[String.raw`What if $\text{discount}_{\text{rate}} = 30\%$?`]}
        onSelect={jest.fn()}
      />,
    );
    expect(queryByText(/text|\\/)).toBeNull();
    const line = readLine(toJSON() as Element);
    expect(line).toContain("discount");
    expect(line).toContain("%");
  });

  it("does not offer a fragment or a glued equation", async () => {
    const onSelect = jest.fn();
    const { queryByLabelText, getByLabelText } = await render(
      <RelatedPromptLines
        prompts={["How", "Education level", String.raw`Why does $^5\sqrt{x}=0^5$ equal zero?`, MATH]}
        onSelect={onSelect}
      />,
    );

    expect(queryByLabelText("How")).toBeNull();
    expect(queryByLabelText("Education level")).toBeNull();
    fireEvent.press(getByLabelText(spokenPrompt(MATH)));
    expect(onSelect).toHaveBeenCalledWith(MATH);
  });
});

describe("RelatedPromptLines for a screen reader", () => {
  afterEach(() => {
    cleanup();
  });

  it("labels a maths follow-up with its words, never its LaTeX", async () => {
    const prompt = String.raw`What if $v_f = 36\text{ km/h}$?`;
    const onSelect = jest.fn();
    const { getAllByRole, getByLabelText } = await render(
      <RelatedPromptLines prompts={[prompt]} onSelect={onSelect} />,
    );
    const [button] = getAllByRole("button");
    expect(button!.props.accessibilityLabel).toBe("What if v subscript f = 36 km/h?");
    fireEvent.press(getByLabelText("What if v subscript f = 36 km/h?"));
    expect(onSelect).toHaveBeenCalledWith(prompt);
  });

  it("keeps the line inside the button from being a second TalkBack stop", async () => {
    const prompt = String.raw`Why is $\frac{1}{2} + \frac{1}{4} = \frac{3}{4}$?`;
    const view = await render(<RelatedPromptLines prompts={[prompt, MATH]} onSelect={jest.fn()} />);
    expect(view.getAllByTestId("rich-math-body").length).toBeGreaterThan(0);
    expect(nestedAccessibleElements(view.toJSON())).toEqual([]);
  });
});

describe("RelatedPromptLines in other scripts", () => {
  it("offers follow-ups written in Russian, Amharic and French", async () => {
    const prompts = [
      "Какой рис лучше всего подходит для плова?",
      "ዶሮ ወጥ ምን ያህል ጊዜ ይበስላል?",
      "Combien de temps faut-il pétrir la pâte ?",
    ];
    const onSelect = jest.fn();
    const { getAllByRole, getByLabelText } = await render(
      <RelatedPromptLines prompts={prompts} onSelect={onSelect} />,
    );

    expect(getAllByRole("button")).toHaveLength(3);
    fireEvent.press(getByLabelText(prompts[1]!));
    expect(onSelect).toHaveBeenCalledWith(prompts[1]);
  });
});

const hidden = { includeHiddenElements: true };

describe("RelatedPromptLines on one line", () => {
  afterEach(() => {
    cleanup();
  });

  const layOut = (view: Awaited<ReturnType<typeof render>>, lines: number) =>
    fireEvent(view.getByTestId("related-prompt-measure", hidden), "textLayout", {
      nativeEvent: { lines: Array.from({ length: lines }, () => ({})) },
    });

  it("cuts a long question to one line and opens it in full from its chevron", async () => {
    const onSelect = jest.fn();
    const view = await render(<RelatedPromptLines prompts={[PHYSICS]} onSelect={onSelect} />);
    await layOut(view, 2);
    expect(view.getByTestId("related-prompt-words").props.numberOfLines).toBe(1);

    const expand = view.getByLabelText("rich.expand");
    expect(expand.props.accessibilityState.expanded).toBe(false);
    await fireEvent.press(expand);
    expect(view.getByTestId("related-prompt-words").props.numberOfLines).toBeUndefined();
    // Opening a question only shows it; its words still ask it.
    expect(onSelect).not.toHaveBeenCalled();
    await fireEvent.press(view.getByLabelText(PHYSICS));
    expect(onSelect).toHaveBeenCalledWith(PHYSICS);

    await fireEvent.press(view.getByLabelText("rich.collapse"));
    expect(view.getByTestId("related-prompt-words").props.numberOfLines).toBe(1);
  });

  it("gives a question that fits no chevron", async () => {
    const view = await render(<RelatedPromptLines prompts={[PHYSICS]} onSelect={jest.fn()} />);
    await layOut(view, 1);
    expect(view.queryByLabelText("rich.expand")).toBeNull();
    expect(view.getAllByRole("button")).toHaveLength(1);
  });

  it.each([
    [320, true],
    [180, false],
  ])("cuts a question with drawn maths by its width: %i of 200", async (needed, cut) => {
    const view = await render(<RelatedPromptLines prompts={[MATH]} onSelect={jest.fn()} />);
    // One layout pass reports both, the inner line first, with no render between them.
    await act(async () => {
      void fireEvent(view.getByTestId("rich-math-line-end"), "layout", {
        nativeEvent: { layout: { x: needed, y: 0, width: 0, height: 0 } },
      });
      void fireEvent(view.getByTestId("related-prompt-math"), "layout", {
        nativeEvent: { layout: { x: 0, y: 0, width: 200, height: 21 } },
      });
    });
    expect(view.queryByLabelText("rich.expand") !== null).toBe(cut);
    expect(view.queryByText("…") !== null).toBe(cut);
    if (!cut) return;
    await fireEvent.press(view.getByLabelText("rich.expand"));
    // Open, it wraps as any line does, whole.
    expect(view.queryByTestId("rich-math-line-end")).toBeNull();
    expect(view.queryByText("…")).toBeNull();
  });
});

describe("RelatedPromptLines maths before a question mark", () => {
  beforeEach(() => {
    jest.spyOn(Dimensions, "get").mockReturnValue({ width: 440, height: 956, scale: 3, fontScale: 1 });
  });
  afterEach(() => {
    jest.restoreAllMocks();
    cleanup();
  });

  // Drawn "What if v₀ = 15 m/s ?": the formula's box ran on past its glyphs.
  it.each([
    [String.raw`What if $v_0 = 15\text{ m/s}$?`, "What if v₀ = 15 m/s?"],
    [String.raw`How high does it go with $g = 9.81\text{ m/s}^2$?`, "How high does it go with g = 9.81 m/s²?"],
  ])("sets the mark against %s", async (prompt, line) => {
    const { getByTestId } = await render(<RelatedPromptLines prompts={[prompt]} onSelect={jest.fn()} />);
    expect(readLine(getByTestId("rich-math-body") as unknown as Element)).toBe(line);
  });

  it("draws a line's maths the size of its words", async () => {
    // A follow-up's words are 15 pt (Type.secondary); its maths drew at the default 16.
    const { toJSON } = await render(
      <RelatedPromptLines prompts={["What if $v_0 = 15$ m/s instead?"]} onSelect={jest.fn()} />,
    );
    const sizes = new Set<number>();
    const walk = (node: unknown) => {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) return node.forEach(walk);
      const element = node as { props?: { style?: unknown }; children?: unknown };
      const flat = [element.props?.style].flat(Infinity) as ({ fontSize?: number } | null)[];
      for (const style of flat) if (style && typeof style.fontSize === "number") sizes.add(style.fontSize);
      walk(element.children);
    };
    walk(toJSON());
    expect(sizes.has(15)).toBe(true);
    expect(sizes.has(16)).toBe(false);
  });
});
