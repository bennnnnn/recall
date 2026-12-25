import {
  buildMermaidPageHtml,
  MERMAID_MIN_SCALE,
  MERMAID_PAGE,
  mermaidPreviewConfig,
} from "@/lib/mermaid/previewHtml";
import { MERMAID_MAX_HEIGHT } from "@/lib/mermaid/previewHeight";
import { PREVIEW_CSP } from "@/lib/preview/previewSandbox";

import { previewPageSandbox, settle } from "./fixtures/previewPageSandbox";

const LIGHT = { surface: "#FFFFFF", danger: "#D92D20", isDark: false };
const DARK = { surface: "#101010", danger: "#F97066", isDark: true };
const LIBRARY = "/*mermaid*/";

function fakeMermaid(run: () => Promise<void>) {
  return { initialize: jest.fn(), run: jest.fn(run) };
}

/**
 * Mermaid 10 as it behaves on a page: when its script loads it listens for the
 * window's load event and then draws every `.mermaid` node unless startOnLoad
 * is off by then; it never draws a node it has already tried, failed or not.
 */
function autoStartingMermaid() {
  let startOnLoad = true;
  const tried = new Set<unknown>();
  const drawn: string[] = [];
  const mermaid = {
    initialize: jest.fn((config: { startOnLoad?: boolean }) => {
      if (config.startOnLoad !== undefined) startOnLoad = config.startOnLoad;
    }),
    run: jest.fn(async ({ nodes }: { nodes: { textContent: string }[] }) => {
      for (const node of nodes) {
        if (tried.has(node)) continue;
        tried.add(node);
        if (!node.textContent) throw new Error("No diagram type detected");
        drawn.push(node.textContent);
      }
    }),
  };
  /** Its load listener on the page `html` builds, finding nodes by class. */
  function listen(page: ReturnType<typeof previewPageSandbox>, html: string) {
    page.window.addEventListener("load", () => {
      const nodes = /class="mermaid"/.test(html) ? [page.document.getElementById("diagram")] : [];
      if (startOnLoad) void mermaid.run({ nodes }).catch(() => undefined);
    });
  }
  return { mermaid, drawn, listen };
}

describe("buildMermaidPageHtml", () => {
  it("is one page for every diagram: the sandbox CSP, the library once, no diagram", () => {
    const html = MERMAID_PAGE.build({ mermaid: LIBRARY });
    expect(MERMAID_PAGE.libraries).toEqual(["mermaid"]);
    expect(html).toBe(buildMermaidPageHtml(LIBRARY));
    expect(html).toContain(`content="${PREVIEW_CSP}"`);
    expect(html).toContain("connect-src 'none'");
    expect(html.split(LIBRARY)).toHaveLength(2);
    expect(html).not.toContain(LIGHT.surface);
  });

  it("turns Mermaid's load-time auto-start off before the window loads", () => {
    const html = buildMermaidPageHtml(LIBRARY);
    const library = html.indexOf(LIBRARY);
    const noAutoStart = html.indexOf("<script>mermaid.initialize({ startOnLoad: false });</script>");
    expect(noAutoStart).toBeGreaterThan(library);
    expect(noAutoStart).toBeLessThan(html.indexOf("<body>"));
    // And it finds nothing to start: the diagram has no `mermaid` class.
    expect(html).not.toMatch(/class="mermaid"/);
  });

  it("draws a diagram that arrives after the window loaded (Android's late hand-off)", async () => {
    const fake = autoStartingMermaid();
    const page = previewPageSandbox({ mermaid: fake.mermaid });
    const html = buildMermaidPageHtml(LIBRARY);
    fake.listen(page, html);
    page.loadPage(html);
    page.fire("load");
    page.hand(mermaidPreviewConfig("graph TD; A-->B", LIGHT));
    await settle();
    page.runFrames();
    expect(fake.drawn).toEqual(["graph TD; A-->B"]);
    expect(page.posted).toEqual([{ kind: "mermaid-size", height: 116, wide: false }]);
  });

  it("keeps a closing script tag in the library from ending its script", () => {
    expect(buildMermaidPageHtml("var a = '</script>';")).toContain("var a = '<\\/script>';");
  });

  it("draws the diagram it is handed, in strict mode and the block's theme", async () => {
    const mermaid = fakeMermaid(() => Promise.resolve());
    const page = previewPageSandbox({ mermaid });
    page.loadPage(buildMermaidPageHtml(LIBRARY));
    expect(mermaid.run).not.toHaveBeenCalled();

    page.hand(mermaidPreviewConfig("  graph TD; A-->B  ", DARK));
    expect(page.elements.diagram.textContent).toBe("graph TD; A-->B");
    expect(page.css).toEqual({ "--bg": DARK.surface, "--danger": DARK.danger });
    expect(mermaid.initialize).toHaveBeenCalledWith(
      expect.objectContaining({ startOnLoad: false, securityLevel: "strict", theme: "dark" }),
    );
    expect(mermaid.run).toHaveBeenCalledWith({ nodes: [page.elements.diagram] });

    await settle();
    page.runFrames();
    expect(page.posted).toEqual([{ kind: "mermaid-size", height: 116, wide: false }]);
  });

  it("fits a card's diagram to its width and draws the full-screen one at its own size", () => {
    const fitted = fakeMermaid(() => Promise.resolve());
    const card = previewPageSandbox({ mermaid: fitted });
    card.loadPage(buildMermaidPageHtml(LIBRARY));
    card.hand(mermaidPreviewConfig("erDiagram\n  A ||--o{ B : has", LIGHT));
    expect(fitted.initialize).toHaveBeenCalledWith(
      expect.objectContaining({ er: { useMaxWidth: true }, sequence: { useMaxWidth: true } }),
    );

    const natural = fakeMermaid(() => Promise.resolve());
    const full = previewPageSandbox({ mermaid: natural });
    full.loadPage(buildMermaidPageHtml(LIBRARY));
    full.hand(mermaidPreviewConfig("erDiagram\n  A ||--o{ B : has", LIGHT, { natural: true }));
    expect(natural.initialize).toHaveBeenCalledWith(
      expect.objectContaining({
        flowchart: { useMaxWidth: false, htmlLabels: false },
        er: { useMaxWidth: false },
        sequence: { useMaxWidth: false },
      }),
    );
  });

  it("keeps a wide card diagram readable and says it scrolls sideways", async () => {
    // A 1,200 px flowchart in a 375 pt card was fitted to about 6 pt words (QA walk, 2026-12-02).
    const svg = { style: { maxWidth: "1200px" } as Record<string, string>, getBoundingClientRect: () => ({ height: 400 }) };
    const page = previewPageSandbox({ mermaid: fakeMermaid(() => Promise.resolve()) });
    Object.assign(page.document, { querySelector: () => svg, body: { scrollHeight: 100, clientWidth: 359 } });
    page.loadPage(buildMermaidPageHtml(LIBRARY));
    page.hand(mermaidPreviewConfig("graph TD; A-->B", LIGHT));
    await settle();
    page.runFrames();
    expect(svg.style).toEqual({ maxWidth: "none", width: `${Math.round(1200 * MERMAID_MIN_SCALE)}px`, height: "auto" });
    expect(page.posted).toEqual([{ kind: "mermaid-size", height: 416, wide: true }]);

    // One that fits at that scale is fitted as before.
    const narrow = { style: { maxWidth: "400px" } as Record<string, string>, getBoundingClientRect: () => ({ height: 200 }) };
    const fits = previewPageSandbox({ mermaid: fakeMermaid(() => Promise.resolve()) });
    Object.assign(fits.document, { querySelector: () => narrow, body: { scrollHeight: 100, clientWidth: 359 } });
    fits.loadPage(buildMermaidPageHtml(LIBRARY));
    fits.hand(mermaidPreviewConfig("graph TD; A-->B", LIGHT));
    await settle();
    fits.runFrames();
    expect(narrow.style).toEqual({ maxWidth: "400px" });
    expect(fits.posted).toEqual([{ kind: "mermaid-size", height: 216, wide: false }]);
  });

  it("opens a wide diagram framed on its first rows, not its canvas's blank left edge", async () => {
    // A tall flowchart's trunk sat right of a blank left edge, "Introdu…" cut off (QA walk, 2026-12-02).
    const svg = { style: { maxWidth: "1400px" } as Record<string, string>, getBoundingClientRect: () => ({ height: 1800 }) };
    const node = (left: number, top: number, width: number) => ({
      getBoundingClientRect: () => ({ left, right: left + width, top, width }),
    });
    // Three rows of the trunk in the card's first view; a far-left branch further down.
    const nodes = [node(470, 20, 100), node(440, 90, 160), node(400, 300, 240), node(10, 1200, 120)];
    const scrolled: number[] = [];
    const page = previewPageSandbox({ mermaid: fakeMermaid(() => Promise.resolve()) });
    Object.assign(page.document, {
      querySelector: () => svg,
      querySelectorAll: () => nodes,
      body: { scrollHeight: 100, clientWidth: 359 },
      documentElement: { ...page.document.documentElement, clientWidth: 375, scrollWidth: 996 },
    });
    // iOS puts the page back at its left until the app lets the card scroll sideways.
    let scrollable = false;
    Object.assign(page.window, {
      scrollX: 0,
      scrollTo: (x: number) => {
        scrolled.push(x);
        if (scrollable) page.window.scrollX = x;
      },
    });
    page.loadPage(buildMermaidPageHtml(LIBRARY));
    page.hand(mermaidPreviewConfig("graph TD; A-->B", LIGHT));
    await settle();
    page.runFrames();
    expect(page.posted).toEqual([{ kind: "mermaid-size", height: 1816, wide: true }]);
    page.runFrames();
    // The first rows span 400–640: centred in 375 pt, the page opens at 333.
    expect(scrolled).toEqual([333]);
    await new Promise((resolve) => setTimeout(resolve, 120));
    expect(scrolled).toEqual([333, 333]);
    scrollable = true;
    await new Promise((resolve) => setTimeout(resolve, 120));
    await new Promise((resolve) => setTimeout(resolve, 120));
    // It held: no more tries.
    expect(scrolled).toEqual([333, 333, 333]);
    expect(page.window.scrollX).toBe(333);
  });

  /** A page drawing `nodes`, scrolled by `scrollTo`, in a 375 pt view of a 996 pt canvas. */
  async function opened(nodes: { left: number; top: number; width: number }[], natural = false) {
    const svg = { style: { maxWidth: "1400px" } as Record<string, string>, getBoundingClientRect: () => ({ height: 900 }) };
    const scrolled: number[] = [];
    const page = previewPageSandbox({ mermaid: fakeMermaid(() => Promise.resolve()) });
    Object.assign(page.document, {
      querySelector: () => svg,
      querySelectorAll: () =>
        nodes.map(({ left, top, width }) => ({ getBoundingClientRect: () => ({ left, right: left + width, top, width }) })),
      body: { scrollHeight: 100, clientWidth: 359 },
      documentElement: { ...page.document.documentElement, clientWidth: 375, scrollWidth: 996 },
    });
    Object.assign(page.window, { scrollX: 0, scrollTo: (x: number) => scrolled.push(x) });
    page.loadPage(buildMermaidPageHtml(LIBRARY));
    page.hand(mermaidPreviewConfig("graph TD; A-->B", LIGHT, { natural }));
    await settle();
    page.runFrames();
    page.runFrames();
    return scrolled;
  }

  it("opens first rows wider than the view at their left, and full screen the same way", async () => {
    expect(await opened([{ left: 40, top: 20, width: 500 }])).toEqual([32]);
    expect(await opened([{ left: 400, top: 20, width: 240 }], true)).toEqual([333]);
  });

  it("leaves a diagram with no nodes (a sequence, a gantt) at its left", async () => {
    expect(await opened([])).toEqual([]);
  });

  it("reports a diagram Mermaid cannot read", async () => {
    const page = previewPageSandbox({ mermaid: fakeMermaid(() => Promise.reject(new Error("Parse error"))) });
    page.loadPage(buildMermaidPageHtml(LIBRARY));
    page.hand(mermaidPreviewConfig("graph TD; A-->", LIGHT));
    await settle();
    expect(page.posted).toEqual([{ kind: "mermaid-error", message: "Parse error" }]);
    expect(page.elements.err.textContent).toBe("Diagram error: Parse error");
  });
});

describe("mermaidPreviewConfig", () => {
  it("names Mermaid's theme for the app's", () => {
    expect(mermaidPreviewConfig("graph TD; A-->B", LIGHT)).toEqual({
      source: "graph TD; A-->B",
      theme: "neutral",
      colors: { bg: LIGHT.surface, danger: LIGHT.danger },
      natural: false,
      minScale: MERMAID_MIN_SCALE,
      firstView: MERMAID_MAX_HEIGHT,
    });
    expect(mermaidPreviewConfig("graph TD; A-->B", DARK).theme).toBe("dark");
  });
});
