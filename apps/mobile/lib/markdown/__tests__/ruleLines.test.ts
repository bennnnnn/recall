import { markdownItInstance } from "@/lib/markdown/parser";
import { preprocessMarkdown } from "@/lib/markdown/preprocess";
import { preprocessMarkdownForStream } from "@/lib/markdown/preprocessStream";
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

  it("runs after the tables, so a dash line between two table rows stays their debris", () => {
    const tokens = markdownItInstance.parse(preprocessMarkdown("| a | b |\n---\n| 1 | 2 |"), {});
    expect(tokens.some((token) => token.type === "table_open")).toBe(true);
    expect(tokens.some((token) => token.type === "hr")).toBe(false);
  });

  it("draws a streamed dash line as a rule before its next line arrives", () => {
    // The tail's first line is the dashes; the closed text's last line is the working.
    const reply = "The current through R1:\n\n$I_1 = 3\\,\\text{A}$\n---";
    let cache: Parameters<typeof preprocessMarkdownForStream>[1] = null;
    let prepared = "";
    for (let end = 1; end <= reply.length; end += 1) {
      ({ prepared, cache } = preprocessMarkdownForStream(reply.slice(0, end), cache));
    }
    const types = markdownItInstance.parse(prepared, {}).map((token) => token.type);
    expect(types).not.toContain("heading_open");
  });
});
