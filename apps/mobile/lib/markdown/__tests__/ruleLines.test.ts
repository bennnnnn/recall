import { markdownItInstance } from "@/lib/markdown/parser";
import { preprocessMarkdown } from "@/lib/markdown/preprocess";
import { dashesAreRules } from "@/lib/markdown/ruleLines";

/** The block tokens markdown-it reads the text as, after the phone's preprocessing. */
function blocks(content: string): string[] {
  return markdownItInstance
    .parse(preprocessMarkdown(content), {})
    .map((token) => token.type)
    .filter((type) => type === "heading_open" || type === "hr");
}

describe("dashesAreRules", () => {
  it("draws a rule under a working line, never a heading, as the shared page does", () => {
    // The circuit reply of the QA walk (2026-12-02): the working became one large heading.
    const reply = "**Substitution**\n$I_1 = \\frac{12}{4}$\n$I_1 = 3\\,\\text{A}$\n---\n$I_2 = 2\\,\\text{A}$";
    expect(blocks(reply)).toEqual(["hr"]);
  });

  it("puts a blank line before dashes under text, and only there", () => {
    expect(dashesAreRules("Total: 5 A\n---\nNext")).toBe("Total: 5 A\n\n---\nNext");
    expect(dashesAreRules("Total: 5 A\n\n---\nNext")).toBe("Total: 5 A\n\n---\nNext");
    expect(dashesAreRules("---\nFirst line")).toBe("---\nFirst line");
    // One dash is a list item's start while a reply streams; two are no rule.
    expect(dashesAreRules("Steps\n-")).toBe("Steps\n-");
    expect(dashesAreRules("Steps\n--")).toBe("Steps\n--");
  });

  it("leaves code alone", () => {
    const code = "```\nusage\n---\n```";
    expect(dashesAreRules(code)).toBe(code);
    expect(dashesAreRules("Total\n===")).toBe("Total\n===");
  });

  it("keeps a table whole when its divider row is dashes", () => {
    expect(blocks("| a | b |\n| --- | --- |\n| 1 | 2 |")).toEqual([]);
  });
});
