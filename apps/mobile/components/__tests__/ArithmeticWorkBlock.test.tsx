import { act, fireEvent, render, within } from "@testing-library/react-native";

import { AccessibilityInfo, View } from "react-native";

import { nestedAccessibleElements } from "@/components/__tests__/a11yTree";
import { ArithmeticWorkBlock } from "@/components/rich/ArithmeticWorkBlock";
import { createListenerSet } from "@/lib/listenerSet";
import { RichViewportContext } from "@/lib/richViewport";
import { parseTeaching } from "@/lib/math/teachingBlock";
import * as motion from "@/lib/theme/reduceMotion";
import { DYNAMIC_TYPE_PICKER_MAX } from "@/lib/theme/type";

const BASE = {
  type: "arithmetic",
  expression: "",
  decimal_places: 0,
  addition_columns: [],
  subtraction_columns: [],
  regrouped_minuend: [],
  partial_products: [],
  quotient: null,
  remainder: null,
  division_steps: [],
  explanations: ["Verified working."],
};

describe("ArithmeticWorkBlock", () => {
  it("renders aligned addition, its carry row, and the verified answer", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "addition",
      operator: "+",
      expression: "478 + 356",
      operands: ["478", "356"],
      working_operands: ["478", "356"],
      answer: "834",
      addition_columns: [
        {
          position: 0,
          place: "ones",
          addends: [8, 6],
          carry_in: 0,
          result_digit: 4,
          carry_out: 1,
        },
      ],
    });
    const { getByTestId, getByText } = await render(
      <ArithmeticWorkBlock content={content} />,
    );

    expect(getByTestId("arithmetic-annotation-row")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-annotation-row").props.accessibilityLabel).toBe("1");
    expect(getByTestId("arithmetic-top-row")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-bottom-row")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-result-row")).toBeOnTheScreen();
    expect(getByText("Verified working.")).toBeOnTheScreen();
  });

  it("renders every row in a multi-addend sum", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "addition",
      operator: "+",
      expression: "478 + 356 + 99",
      operands: ["478", "356", "99"],
      working_operands: ["478", "356", "99"],
      answer: "933",
      addition_columns: [
        {
          position: 0,
          place: "ones",
          addends: [8, 6, 9],
          carry_in: 0,
          result_digit: 3,
          carry_out: 2,
        },
      ],
    });
    const { getByTestId } = await render(<ArithmeticWorkBlock content={content} />);

    expect(getByTestId("arithmetic-top-row")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-operand-row-1")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-bottom-row")).toBeOnTheScreen();
  });

  it("renders long division in a dedicated bracket layout", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "division",
      operator: "÷",
      expression: "437 / 6",
      operands: ["437", "6"],
      working_operands: ["437", "6"],
      answer: "72\\text{ remainder }5",
      quotient: "72",
      remainder: "5",
      division_steps: [
        {
          index: 0,
          column_end: 1,
          partial_dividend: "43",
          quotient_digit: 7,
          product: "42",
          remainder: "1",
          bring_down: 7,
          next_partial: "17",
        },
      ],
    });
    const { getByTestId, queryByText } = await render(
      <ArithmeticWorkBlock content={content} />,
    );

    expect(getByTestId("arithmetic-work-inline")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-division-layout")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-quotient").props.accessibilityLabel).toBe("72");
    expect(getByTestId("arithmetic-dividend").props.accessibilityLabel).toBe("437");
    expect(getByTestId("arithmetic-division-step-0")).toBeOnTheScreen();
    expect(
      getByTestId("arithmetic-division-product-0").props.accessibilityLabel,
    ).toBe("42");
    expect(queryByText("437 ÷ 6")).not.toBeOnTheScreen();
  });

  it("reads each row of digits as one VoiceOver element and caps digits to their cells", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "addition",
      operator: "+",
      expression: "478 + 356",
      operands: ["478", "356"],
      working_operands: ["478", "356"],
      answer: "834",
      addition_columns: [
        { position: 0, place: "ones", addends: [8, 6], carry_in: 0, result_digit: 4, carry_out: 1 },
      ],
    });
    const { getByTestId, toJSON } = await render(<ArithmeticWorkBlock content={content} />);
    // The row is read once: its cells are not a second element inside it.
    expect(nestedAccessibleElements(toJSON())).toEqual([]);
    for (const id of ["arithmetic-annotation-row", "arithmetic-top-row", "arithmetic-result-row"]) {
      expect(getByTestId(id).props.accessible).toBe(true);
      expect(getByTestId(id).props.accessibilityRole).toBe("text");
    }
    expect(getByTestId("arithmetic-result-row").props.accessibilityLabel).toBe("834");
    // Digits, the operator and the carry sit in fixed 25pt cells.
    const cells = [
      within(getByTestId("arithmetic-top-row")).getByText("8"),
      within(getByTestId("arithmetic-bottom-row")).getByText("+"),
      within(getByTestId("arithmetic-annotation-row")).getByText("1"),
    ];
    for (const cell of cells) expect(cell.props.maxFontSizeMultiplier).toBe(DYNAMIC_TYPE_PICKER_MAX);
  });

  it("keeps long division's invisible divisor spacers away from VoiceOver", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "division",
      operator: "÷",
      expression: "437 / 6",
      operands: ["437", "6"],
      working_operands: ["437", "6"],
      answer: "72\\text{ remainder }5",
      quotient: "72",
      remainder: "5",
      division_steps: [
        {
          index: 0,
          column_end: 1,
          partial_dividend: "43",
          quotient_digit: 7,
          product: "42",
          remainder: "1",
          bring_down: 7,
          next_partial: "17",
        },
      ],
    });
    const view = await render(<ArithmeticWorkBlock content={content} />);
    expect(view.getByTestId("arithmetic-quotient").props.accessible).toBe(true);
    expect(nestedAccessibleElements(view.toJSON())).toEqual([]);
    type Node = { type: string; props: Record<string, unknown>; children: (Node | string)[] | null };
    const sixes: Node[] = [];
    const walk = (node: Node | Node[] | string | null) => {
      if (node == null || typeof node === "string") return;
      if (Array.isArray(node)) return node.forEach(walk);
      if (node.type === "Text" && node.children?.join("") === "6") sixes.push(node);
      (node.children ?? []).forEach(walk);
    };
    walk(view.toJSON() as unknown as Node);
    expect(sixes).toHaveLength(3);
    expect(sixes.filter((node) => node.props.accessibilityElementsHidden === true)).toHaveLength(2);
    // The drawn divisor, and the two that only hold its width.
    expect(sixes.filter((node) => node.props.accessibilityElementsHidden)).toHaveLength(2);
  });

  it("renders carries for every multiplication partial product", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "multiplication",
      operator: "×",
      expression: "23 * 94",
      operands: ["23", "94"],
      working_operands: ["23", "94"],
      answer: "2162",
      partial_products: [
        {
          position: 0,
          place: "ones",
          multiplier_digit: 4,
          unshifted_product: "92",
          shifted_product: "92",
          columns: [
            {
              position: 0,
              place: "ones",
              multiplicand_digit: 3,
              carry_in: 0,
              result_digit: 2,
              carry_out: 1,
            },
            {
              position: 1,
              place: "tens",
              multiplicand_digit: 2,
              carry_in: 1,
              result_digit: 9,
              carry_out: 0,
            },
          ],
        },
        {
          position: 1,
          place: "tens",
          multiplier_digit: 9,
          unshifted_product: "207",
          shifted_product: "2070",
          columns: [
            {
              position: 0,
              place: "ones",
              multiplicand_digit: 3,
              carry_in: 0,
              result_digit: 7,
              carry_out: 2,
            },
            {
              position: 1,
              place: "tens",
              multiplicand_digit: 2,
              carry_in: 2,
              result_digit: 0,
              carry_out: 2,
            },
          ],
        },
      ],
    });
    const { getByTestId } = await render(<ArithmeticWorkBlock content={content} />);

    expect(getByTestId("arithmetic-multiplication-carries-0")).toBeOnTheScreen();
    expect(getByTestId("arithmetic-multiplication-carries-1")).toBeOnTheScreen();
    expect(
      getByTestId("arithmetic-multiplication-carries-1").props.accessibilityLabel,
    ).toBe("22");
    expect(getByTestId("arithmetic-result-row")).toBeOnTheScreen();
  });

  it("shows a leading carry when the answer gains a digit", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "addition",
      operator: "+",
      expression: "9 + 1",
      operands: ["9", "1"],
      working_operands: ["9", "1"],
      answer: "10",
      addition_columns: [
        {
          position: 0,
          place: "ones",
          addends: [9, 1],
          carry_in: 0,
          result_digit: 0,
          carry_out: 1,
        },
      ],
    });
    const { getByTestId } = await render(<ArithmeticWorkBlock content={content} />);

    expect(getByTestId("arithmetic-annotation-row").props.accessibilityLabel).toBe("1");
  });

  it("allows very wide written arithmetic to scroll horizontally", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "addition",
      operator: "+",
      expression: "999999999999999999999999 + 1",
      operands: ["999999999999999999999999", "1"],
      working_operands: ["999999999999999999999999", "1"],
      answer: "1000000000000000000000000",
      addition_columns: [
        {
          position: 0,
          place: "ones",
          addends: [9, 1],
          carry_in: 0,
          result_digit: 0,
          carry_out: 1,
        },
      ],
    });
    const { getByTestId } = await render(<ArithmeticWorkBlock content={content} />);

    expect(getByTestId("arithmetic-work-scroll").props.horizontal).toBe(true);
  });

  it("keeps placeholder zeros inside decimal long division", async () => {
    const content = JSON.stringify({
      ...BASE,
      operation: "division",
      operator: "÷",
      expression: "1.0 / 4",
      operands: ["1.0", "4"],
      working_operands: ["1.00", "4"],
      answer: "0.25",
      decimal_places: 2,
      quotient: "0.25",
      remainder: "0",
      division_steps: [
        {
          index: 0,
          column_end: 1,
          partial_dividend: "10",
          quotient_digit: 2,
          product: "8",
          remainder: "2",
          bring_down: 0,
          next_partial: "20",
        },
        {
          index: 1,
          column_end: 2,
          partial_dividend: "20",
          quotient_digit: 5,
          product: "20",
          remainder: "0",
          bring_down: null,
          next_partial: null,
        },
      ],
    });
    const { getByTestId } = await render(<ArithmeticWorkBlock content={content} />);

    expect(getByTestId("arithmetic-dividend").props.accessibilityLabel).toBe("1.00");
    expect(getByTestId("arithmetic-quotient").props.accessibilityLabel).toBe("0.25");
    expect(getByTestId("arithmetic-division-step-1")).toBeOnTheScreen();
  });

  it("renders nothing when the server trace is invalid", async () => {
    const { toJSON } = await render(<ArithmeticWorkBlock content="not json" />);
    expect(toJSON()).toBeNull();
  });

  it("renders typed fraction procedure steps without recalculating them", async () => {
    const content = JSON.stringify({
      type: "fraction",
      operation: "add",
      operands: ["1/2", "1/3"],
      answer: "\\frac{5}{6}",
      exact_numerator: 5,
      exact_denominator: 6,
      steps: [
        {
          kind: "common_denominator",
          explanation: "Use the least common denominator 6.",
          expression: "\\frac{3}{6}+\\frac{2}{6}",
          result: "\\frac{5}{6}",
        },
      ],
    });
    const { getByTestId, getByText } = await render(
      <ArithmeticWorkBlock content={content} />,
    );

    expect(getByTestId("fraction-step-0")).toBeOnTheScreen();
    expect(getByText("1. Use the least common denominator 6.")).toBeOnTheScreen();
  });

  it("renders a unary improper-to-mixed procedure", async () => {
    const content = JSON.stringify({
      type: "fraction",
      operation: "improper_to_mixed",
      operands: ["29/4"],
      answer: "7\\frac{1}{4}",
      exact_numerator: 29,
      exact_denominator: 4,
      steps: [
        {
          kind: "convert",
          explanation: "4 goes into 29 exactly 7 whole times, with 1 left over.",
          expression: "29",
          result: "4\\times 7+1",
        },
        {
          kind: "convert",
          explanation:
            "Keep the quotient as the whole number and put the remainder over the original denominator.",
          expression: "\\frac{29}{4}",
          result: "7+\\frac{1}{4}",
        },
      ],
    });
    const { getByTestId, getByText, queryByText } = await render(
      <ArithmeticWorkBlock content={content} />,
    );

    expect(getByTestId("fraction-work-inline")).toBeOnTheScreen();
    expect(getByTestId("fraction-step-0")).toBeOnTheScreen();
    expect(getByTestId("fraction-step-1")).toBeOnTheScreen();
    expect(
      getByText("1. 4 goes into 29 exactly 7 whole times, with 1 left over."),
    ).toBeOnTheScreen();
    expect(queryByText("29/4")).not.toBeOnTheScreen();
  });

  it("does not draw a dot array or a ten frame under the answer", async () => {
    const array = JSON.stringify({
      type: "array",
      rows: 4,
      columns: 4,
      product: 16,
      answer: "16",
      speech: "4 rows of 4 makes 16.",
    });
    const frame = JSON.stringify({
      type: "ten_frame",
      first: 7,
      second: 5,
      make_ten: true,
      fill: 3,
      leftover: 2,
      total: 12,
      answer: "12",
      speech: "7 plus 3 makes 10, and 2 remain, so 10 plus 2 is 12.",
    });
    const dots = await render(<ArithmeticWorkBlock content={array} />);
    expect(dots.queryByTestId("equal-groups")).toBeNull();
    expect(dots.queryByTestId("teaching-array")).toBeNull();
    const cells = await render(<ArithmeticWorkBlock content={frame} />);
    expect(cells.queryByTestId("teaching-ten_frame")).toBeNull();
  });

  it("does not draw a number bond under the answer", async () => {
    const content = JSON.stringify({
      type: "number_bond",
      whole: 2,
      left: 1,
      right: 1,
      answer: "2",
      speech: "2 is 1 plus 1.",
    });
    const { queryByTestId, queryByText } = await render(
      <ArithmeticWorkBlock content={content} />,
    );

    expect(queryByTestId("teaching-number_bond")).toBeNull();
    expect(queryByText("=")).toBeNull();
  });

  it("draws unequal partitions within the same width and rejects overflowing bars", async () => {
    const makeBars = (filled: number, slots: number) => JSON.stringify({
      type: "fraction_bar", answer: "1/3 > 1/4", speech: "Same whole.",
      rows: [{ label: "1/3", filled: 1, slots: 3 }, { label: "1/4", filled, slots }],
    });
    const board = await render(<ArithmeticWorkBlock content={makeBars(1, 4)} />);
    const bars = board.getAllByTestId("fraction-bar");
    for (const [index, bar] of bars.entries()) {
      expect(bar).toHaveStyle({ flexDirection: "row" });
      expect(within(bar).getByTestId("fraction-filled")).toHaveStyle({ flex: 1 });
      expect(within(bar).getAllByTestId("fraction-empty")).toHaveLength(2 + index);
    }
    expect(parseTeaching(makeBars(5, 4))).toBeNull();
    expect(parseTeaching(makeBars(1, 1e8))).toBeNull();
  });

  const counting = (operation: string, first: number, second: number, result: number) =>
    JSON.stringify({
      type: "counting",
      operation,
      first,
      second,
      result,
      object: "🍎",
      answer: String(result),
      speech: "Objects to count.",
    });

  describe("counting together", () => {
    beforeEach(() => { jest.useFakeTimers(); });
    afterEach(() => {
      jest.restoreAllMocks();
      jest.useRealTimers();
    });

    it("shows the completed fact with Reduce Motion and allows a manual restart", async () => {
      jest.spyOn(motion, "useReduceMotionSetting").mockReturnValue(true);
      const board = await render(<ArithmeticWorkBlock content={counting("add", 2, 3, 5)} />);
      expect(board.getAllByTestId("counting-object")).toHaveLength(5);
      await fireEvent.press(board.getByTestId("counting-step"));
      await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(1);
    });

    it("rejects unsafe counts and unknown board layouts before allocating cells", () => {
      expect(parseTeaching(counting("divide", 8, 0, 0))).toBeNull();
      expect(parseTeaching(counting("add", 1e8, 1, 1))).toBeNull();
      expect(parseTeaching(counting("multiply", 3, 1.5, 4))).toBeNull();
      expect(parseTeaching(counting("unknown", 2, 3, 5))).toBeNull();
    });

    async function tick() {
      await act(async () => { jest.advanceTimersByTime(600); });
    }

    it("holds the count off screen and resumes at the next object", async () => {
      jest.spyOn(motion, "useReduceMotionSetting").mockReturnValue(false);
      let top = 100;
      const moves = createListenerSet();
      const viewport = {
        subscribe: moves.subscribe,
        seen: () => ({ top: 70, bottom: 700 }),
        active: true,
        shown: true,
      };
      jest.spyOn(View.prototype as unknown as {
        measureInWindow: (done: (...values: number[]) => void) => void;
      }, "measureInWindow").mockImplementation((done) => done(0, top, 300, 180));
      const board = await render(
        <RichViewportContext.Provider value={viewport}>
          <ArithmeticWorkBlock content={counting("divide", 6, 2, 3)} />
        </RichViewportContext.Provider>,
      );
      const move = async (y: number) => act(async () => { top = y; moves.emit(); });
      await move(100);
      await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(1);
      await move(701);
      await tick();
      await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(1);
      await move(100);
      await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(2);
    });

    it("counts one set of objects, stops on the answer and can replay", async () => {
      const board = await render(<ArithmeticWorkBlock content={counting("add", 1, 5, 6)} />);
      expect(board.getAllByTestId("counting-slot")).toHaveLength(6);
      for (let n = 1; n <= 6; n++) {
        await tick();
        expect(board.getAllByTestId("counting-object")).toHaveLength(n);
        expect(board.getByTestId("counting-progress")).toHaveTextContent(String(n));
      }
      await tick();
      expect(board.getByText("1 + 5 = 6")).toBeOnTheScreen();
      await fireEvent.press(board.getByTestId("counting-replay"));
      expect(board.queryAllByTestId("counting-object")).toHaveLength(0);
      await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(1);
      await fireEvent.press(board.getByTestId("counting-step"));
      await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(2);
    });

    it("waits for each tap in practice and crosses out only the objects taken away", async () => {
      const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility");
      const content = JSON.stringify({ ...JSON.parse(counting("subtract", 3, 3, 0)), manual: true });
      const board = await render(<ArithmeticWorkBlock content={content} />);
      await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(3);
      for (let n = 1; n <= 3; n++) {
        await fireEvent.press(board.getByTestId("counting-step"));
        expect(board.getAllByTestId("counting-crossed")).toHaveLength(n);
        expect(board.queryAllByTestId("counting-object")).toHaveLength(3 - n);
      }
      expect(announce).toHaveBeenCalledWith("2");
      expect(announce).toHaveBeenLastCalledWith(JSON.parse(content).speech);
      announce.mockRestore();
      expect(board.getByText("3 − 3 = 0")).toBeOnTheScreen();
      await fireEvent.press(board.getByTestId("counting-step"));
      expect(board.getAllByTestId("counting-crossed")).toHaveLength(1);
    });

    it("fills multiplication by row and deals division in rounds", async () => {
      const board = await render(<ArithmeticWorkBlock content={counting("multiply", 3, 4, 12)} />);
      for (let i = 0; i < 4; i++) await tick();
      const rows = board.getAllByTestId("counting-row");
      expect(rows).toHaveLength(3);
      expect(within(rows[0]).getAllByTestId("counting-object")).toHaveLength(4);
      await board.rerender(<ArithmeticWorkBlock content={counting("divide", 12, 3, 4)} />);
      expect(board.getAllByTestId("counting-slot")).toHaveLength(12);
      for (let i = 0; i < 3; i++) await tick();
      for (const group of board.getAllByTestId("counting-group")) {
        expect(within(group).getAllByTestId("counting-object")).toHaveLength(1);
      }
      for (let i = 0; i < 9; i++) await tick();
      expect(board.getAllByTestId("counting-object")).toHaveLength(12);
      expect(board.getByText("12 ÷ 3 = 4")).toBeOnTheScreen();
    });

    it("needs no timer or button to count zero", async () => {
      const board = await render(<ArithmeticWorkBlock content={counting("add", 0, 0, 0)} />);
      expect(board.getByText("0 + 0 = 0")).toBeOnTheScreen();
      expect(board.queryByTestId("counting-step")).toBeNull();
    });
  });
});
