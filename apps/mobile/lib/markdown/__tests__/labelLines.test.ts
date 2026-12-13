import { layoutLabelLines } from "@/lib/markdown/labelLines";

// The owner's layout (2026-12-12): no dash between a bold label and its description, the
// label on its own line and the description under it, short or long alike.
describe("layoutLabelLines", () => {
  it("puts every description on the line under its label, held in its list item", () => {
    const line = "- **Right angle** — between the legs of length 3 and 4, opposite the hypotenuse";
    expect(layoutLabelLines(line)).toBe(
      "- **Right angle**\\\n  between the legs of length 3 and 4, opposite the hypotenuse",
    );
    expect(layoutLabelLines("- **Area** — 6")).toBe("- **Area**\\\n  6");
    expect(layoutLabelLines("12. **Scaling** - multiply all three by any number")).toBe(
      "12. **Scaling**\\\n    multiply all three by any number",
    );
    expect(layoutLabelLines("- **Formula —** A = (a + b)/2 × h")).toBe("- **Formula**\\\n  A = (a + b)/2 × h");
    expect(layoutLabelLines("- **Hypotenuse** – 5")).toBe("- **Hypotenuse**\\\n  5");
    expect(layoutLabelLines("3. 🏛️ **Republic** — an elected head of state")).toBe(
      "3. 🏛️ **Republic**\\\n   an elected head of state",
    );
    expect(layoutLabelLines("5. **Theocracy:** — religious leaders rule")).toBe(
      "5. **Theocracy**\\\n   religious leaders rule",
    );
  });

  it("keeps a description that opens like a block as text", () => {
    expect(layoutLabelLines("- **Operators** — + − × ÷")).toBe("- **Operators**\\\n  \\+ − × ÷");
    expect(layoutLabelLines("- **Greater** — > means larger")).toBe("- **Greater**\\\n  \\> means larger");
    expect(layoutLabelLines("- **Steps** — 1. Add the numbers")).toBe("- **Steps**\\\n  1\\. Add the numbers");
    // An italic opening stays italic.
    expect(layoutLabelLines("- **Spanish** — *Hola* means hello")).toBe("- **Spanish**\\\n  *Hola* means hello");
  });

  it("drops a dash that ends its label's line", () => {
    expect(layoutLabelLines("- **Angle opposite 3** —\n  $\\sin\\theta = \\frac{3}{5}$")).toBe(
      "- **Angle opposite 3**\n  $\\sin\\theta = \\frac{3}{5}$",
    );
  });

  it("leaves fences, tables, headings, quotes, prose, colons, hyphens and lesson steps alone", () => {
    const kept = [
      "```python\n- **Not** — a label inside code\n```",
      "| **A** — b | c |",
      "## **Lesson** — Loops",
      "> **Note** — careful",
      "The **3–4–5** triangle is a right triangle.",
      "- **Food:** $30/day for local spots",
      "- **Well-known** result",
      "- **x**-intercept at 3",
      "**(b) Left-hand limit as x → 5^-**",
      "**1. Add 3 to both sides** – addition property of equality",
      // A paragraph: "**Answer** — 6" on two lines read as a worked solution's section.
      "**Answer** — 6",
      // Ranges.
      "- **1939**–1945 — World War II",
      "- **Mon**–**Fri**: 9 AM – 5 PM",
      "- **$10**–$20 a month",
      "- **3**–**5** years",
      "- **9:00 AM** – **10:30 AM**: Breakfast",
      "- **Monday** - **Friday**: open",
      "- **9:00 AM** – 10:30 AM: Breakfast",
      "- **1939** – 1945: World War II",
      "- **5** - 3 = 2",
      // A word in another script before the bold is no emoji (review of #3036).
      "- Это **кошка** — домашнее животное",
    ];
    for (const text of kept) expect(layoutLabelLines(text)).toBe(text);
  });
});
