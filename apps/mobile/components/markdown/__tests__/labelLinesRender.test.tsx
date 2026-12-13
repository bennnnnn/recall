// The owner's layout (2026-12-12): a bold label and its description with no dash between
// them, the description on the line under the label, in the reply as drawn.
import { render } from "@testing-library/react-native";

import { MarkdownContent } from "@/components/markdown/MarkdownContent";

jest.mock("@/components/markdown/LinkPreviewCard", () => ({ LinkPreviewCard: "LinkPreviewCard" }));
jest.mock("expo-web-browser", () => ({ openBrowserAsync: jest.fn() }));
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  writeAsStringAsync: jest.fn(),
  EncodingType: { UTF8: "utf8" },
}));
jest.mock("@/components/markdown/WebPreviewCodeBlock", () => ({ WebPreviewCodeBlock: "WebPreviewCodeBlock" }));

type Node = { type?: string; parent?: Node | null; children?: (Node | string)[] | null };

/** The outermost Text a node sits in: two runs with different ones are drawn on lines of their own. */
function outermostText(node: Node): Node | null {
  let cur = node.parent ?? null;
  let last: Node | null = null;
  while (cur && cur.type === "Text") {
    last = cur;
    cur = cur.parent ?? null;
  }
  return last;
}

/** Every string a host node draws, in order. */
function drawnText(node: unknown): string {
  if (typeof node === "string") return node;
  const children = (node as { children?: unknown[] } | null)?.children ?? [];
  return children.map(drawnText).join("");
}

describe("a bold label and its description, as drawn", () => {
  it("draws each description on a line of its own under its label, with no dash or blank line", async () => {
    const md = [
      "- **Right angle** — between the legs of length 3 and 4, opposite the hypotenuse",
      "- **Area** — 6",
      "- 🏛️ **Republic** — an elected head of state",
    ].join("\n");
    const screen = await render(<MarkdownContent content={md} />);
    for (const [label, text] of [
      ["Right angle", /between the legs of length 3 and 4/],
      ["Area", "6"],
      ["Republic", "an elected head of state"],
    ] as const) {
      const name = outermostText(screen.getByText(label) as unknown as Node);
      const description = outermostText(screen.getByText(text) as unknown as Node);
      expect(name).not.toBeNull();
      expect(description).not.toBeNull();
      expect(description).not.toBe(name);
      // The item's column stacks the two runs, and nothing sits between them.
      expect(name?.parent).toBe(description?.parent);
    }
    const drawn = drawnText(screen.toJSON());
    expect(drawn).not.toContain("—");
    expect(drawn).not.toContain("\n");
  });

  it("draws a description that opens like a block as text, with no backslash", async () => {
    const screen = await render(<MarkdownContent content={"- **Operators** — + − × ÷\n- **Greater** — > means larger"} />);
    const drawn = drawnText(screen.toJSON());
    expect(drawn).toContain("+ − × ÷");
    expect(drawn).toContain("> means larger");
    expect(drawn).not.toContain("\\");
  });
});
