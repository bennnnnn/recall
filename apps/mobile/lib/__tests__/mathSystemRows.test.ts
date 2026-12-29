import { caretStepLeft, caretStepRight } from "@/lib/math/keyboard/caretStops";
import { findDraftNodes } from "@/lib/math/keyboard/draftNodes";
import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import { spliceMathNewLine, withoutEmptyLastLines } from "@/lib/math/keyboard/newLine";
import { draftShowsMathPreview, spokenDraft } from "@/lib/math/keyboard/draftText";
import { isUnfinished } from "@/lib/math/live/serverDraft";

const rows = (...of: string[]) => `$\\begin{cases}${of.map((row) => `{${row}}`).join("\\\\")}\\end{cases}$`;
/** A draft with `▮` where the caret stands. */
const at = (marked: string) => ({ text: marked.replace("▮", ""), caret: marked.indexOf("▮") });
const shown = (text: string, caret: number) => `${text.slice(0, caret)}▮${text.slice(caret)}`;

describe("equations stacked in rows", () => {
  it.each([
    [rows("x+y=5", "x-y=1", ""), rows("x+y=5", "x-y=1")],
    [`Solve ${rows("x+y=5", "")} now`, "Solve $x+y=5$ now"],
    [`${rows("a=1", "")} and ${rows("b=2", "c=3", "", "")}`, `$a=1$ and ${rows("b=2", "c=3")}`],
    [rows("x=1", "", "y=2"), rows("x=1", "", "y=2")],
    [rows("", ""), rows("", "")],
    ["2+3", "2+3"],
  ])("sends %s without the lines left empty at its end", (draft, sent) => {
    expect(withoutEmptyLastLines(draft)).toBe(sent);
  });

  it("reads each row as a box, templates inside them included", () => {
    const text = rows("\\frac{x}{2}=1", "y=2", "");
    const node = findDraftNodes(text).find((n) => n.kind === "cases");
    expect(node?.kind === "cases" && node.rows.map((row) => text.slice(row.open + 1, row.close))).toEqual(["\\frac{x}{2}=1", "y=2", ""]);
  });

  it("steps from the end of a row to the start of the next, and out after the last", () => {
    const { text, caret: start } = at(rows("x▮", "y"));
    let caret = caretStepRight(text, start);
    expect(shown(text, caret)).toBe(rows("x", "▮y"));
    caret = caretStepRight(text, caretStepRight(text, caret));
    expect(caret).toBe(text.length - 1);
    caret = caretStepLeft(text, caret);
    expect(shown(text, caret)).toBe(rows("x", "y▮"));
    caret = caretStepLeft(text, caretStepLeft(text, caret));
    expect(shown(text, caret)).toBe(rows("x▮", "y"));
  });

  it("deletes through the rows, last first, then the brace", () => {
    const seen: string[] = [];
    let { text, caret } = at(rows("x", "y▮"));
    for (let i = 0; i < 3; i += 1) {
      const next = spliceMathBackspace(text, { start: caret, end: caret });
      text = next.text;
      caret = next.selection.start;
      seen.push(text);
    }
    expect(seen).toEqual([rows("x", ""), "$x$", ""]);
  });

  it.each([
    [["x+y=5", "x-y=1", "▮"], ["x+y=5", "x-y=1▮"]],
    [["x+y=5", "▮", "x-y=1"], ["x+y=5▮", "x-y=1"]],
    [["▮", "x+y=5", "x-y=1"], ["▮x+y=5", "x-y=1"]],
  ])("drops an empty third row: %s", (before, after) => {
    const { text, caret } = at(rows(...before));
    const next = spliceMathBackspace(text, { start: caret, end: caret });
    expect(shown(next.text, next.selection.start)).toBe(rows(...after));
    expect(isUnfinished(next.text)).toBe(false);
  });

  it.each([
    ["$x+y=5▮$", rows("x+y=5", "▮")],
    // From anywhere in the line, a fraction's box included: the line stays whole.
    ["$\\frac{x▮}{2}=1$", rows("\\frac{x}{2}=1", "▮")],
    [rows("x+y=5", "x-y=1▮"), rows("x+y=5", "x-y=1", "▮")],
    [rows("x+y▮=5", "x-y=1"), rows("x+y=5", "▮", "x-y=1")],
    [rows("x+y=5▮", ""), rows("x+y=5", "▮")],
    ["Solve $x=2▮$ now", `Solve ${rows("x=2", "▮")} now`],
    ["x+y=5▮", rows("x+y=5", "▮")],
    // Words typed before the pad was opened stay words.
    ["Solve x+y=5▮", `Solve ${rows("x+y=5", "▮")}`],
    ["x=1 and y=2▮", `x=1 and ${rows("y=2", "▮")}`],
    ["x=1▮ and y=2", `${rows("x=1", "▮")} and y=2`],
    ["xy = 5▮", rows("xy = 5", "▮")],
    ["xyz = 5▮", rows("xyz = 5", "▮")],
    ["2 + abc = d▮", rows("2 + abc = d", "▮")],
    ["Solve -x=3▮", `Solve ${rows("-x=3", "▮")}`],
    ["x=1 or y=2▮", `x=1 or ${rows("y=2", "▮")}`],
    ["sin x = 1▮", rows("sin x = 1", "▮")],
    // Beside another formula's stack, the caret's own gets the line.
    [`$x=1▮$ and ${rows("y=2", "z=3")}`, `${rows("x=1", "▮")} and ${rows("y=2", "z=3")}`],
    [`$${rows("x=1", "y=2").slice(1, -1)}+z▮$`, `$${rows("x=1", "y=2", "▮").slice(1, -1)}+z$`],
  ])("starts a new line under the caret's: %s", (before, after) => {
    const { text, caret } = at(before);
    const next = spliceMathNewLine(text, caret)!;
    expect(shown(next.text, next.selection.start)).toBe(after);
  });

  it.each(["▮", "$▮$", "$x^{2▮$", "Solve this for me▮", rows("x+y=5", "▮"), rows("▮", "x+y=5")])("starts none where a line is empty or there is no maths: %s", (draft) => {
    const { text, caret } = at(draft);
    expect(spliceMathNewLine(text, caret)).toBeNull();
  });

  it("deletes three empty rows whole", () => {
    const { text, caret } = at(rows("", "", "▮"));
    expect(spliceMathBackspace(text, { start: caret, end: caret }).text).toBe("");
  });

  it("shows drawn after a sentence that asks for it", () => {
    expect(draftShowsMathPreview(`Solve this system of equations ${rows("", "")}`)).toBe(true);
  });

  it.each([
    [["x+y=5", "x-y=1"], "x+y=5, x-y=1"],
    [["\\frac{x}{2}+y=4", "x-y=1", "z=\\frac{1}{2}"], "x over 2+y=4, x-y=1, z=1 over 2"],
  ])("is read aloud row by row: %s", (of, said) => {
    expect(spokenDraft(rows(...of))).toBe(said);
  });

  it("keeps the one line left when the other is empty", () => {
    for (const [draft, after] of [[rows("▮", "x-y=1"), "$▮x-y=1$"], [rows("x-y=1", "▮"), "$x-y=1▮$"]] as const) {
      const { text, caret } = at(draft);
      const next = spliceMathBackspace(text, { start: caret, end: caret });
      expect(shown(next.text, next.selection.start)).toBe(after);
    }
  });

  it.each([
    [rows("x+y=5", "x-y=1"), false],
    [rows("x+y=5", ""), true],
    [rows("x+y=", "x=1"), true],
    [rows("x+y=5", "x-"), true],
    [rows("x+y=5", "x-y=1."), true],
    [rows("x+y=5.", "x-y=1"), true],
    // The = key pressed at the end of the last row asks for the answer.
    [rows("x+y=5", "x-y=1="), false],
    [rows("x+y=5", "x-y="), true],
    [rows("x+y=5", "x-y=1+="), true],
    [rows("x+y=5=", "x-y=1"), true],
  ])("%s left unfinished: %s", (text, unfinished) => {
    expect(isUnfinished(text)).toBe(unfinished);
  });
});
