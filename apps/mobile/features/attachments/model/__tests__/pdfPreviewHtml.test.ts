import * as pdfPage from "@/features/attachments/model/pdfPreviewHtml";
import { buildPdfPreviewHtml, PDF_LIBRARIES } from "@/features/attachments/model/pdfPreviewHtml";
import { PDF_PREVIEW_CSP, PREVIEW_VIEWPORT } from "@/lib/preview/previewSandbox";
import type { Theme } from "@/lib/theme/colors";

const theme = { bg: "#FFFFFF", text: "#111113" } as Theme;
const SOURCES = { pdf: "/*pdf.js*/", pdfWorker: "/*pdf.js worker*/" };

function pageCsp(html: string): string {
  const csp = /<meta http-equiv="Content-Security-Policy" content="([^"]*)">/.exec(html)?.[1];
  if (csp === undefined) throw new Error("The page has no CSP.");
  return csp;
}

describe("buildPdfPreviewHtml", () => {
  it("uses the shared zoomable viewport", () => {
    const html = buildPdfPreviewHtml(3, theme, SOURCES);
    expect(html).toContain(`content="${PREVIEW_VIEWPORT}"`);
    expect(html).not.toContain("maximum-scale");
  });

  it("keeps the PDF out of the markup and rejects invalid sizes", () => {
    const html = buildPdfPreviewHtml(5, theme, SOURCES);
    expect(html).not.toContain("pdf-data");
    expect(html).toContain('"bg":"#FFFFFF"');
    expect(() => buildPdfPreviewHtml(-1, theme, SOURCES)).toThrow();
  });

  it("loads under a policy that fetches nothing: no file, no network", () => {
    const html = buildPdfPreviewHtml(3, theme, SOURCES);
    const csp = pageCsp(html);
    expect(csp).toBe(PDF_PREVIEW_CSP);
    // A meta CSP binds only what follows it: it leads the head, before any script.
    expect(html.indexOf('http-equiv="Content-Security-Policy"')).toBeLessThan(html.indexOf("<script"));
    expect(html.match(/http-equiv="Content-Security-Policy"/g)).toHaveLength(1);
    expect(csp).toContain("connect-src 'none'");
    expect(csp).not.toMatch(/file:|https?:|\*/);
  });

  it("has no file path or network request", () => {
    const html = buildPdfPreviewHtml(3, theme, SOURCES);
    expect(html).not.toMatch(/XMLHttpRequest|fetch\(|cfg\.src|file:/);
  });

  it("runs pdf.js's worker in the page, before pdf.js, and starts no Worker", () => {
    expect(PDF_LIBRARIES).toEqual(["pdf", "pdfWorker"]);
    const html = buildPdfPreviewHtml(3, theme, SOURCES);
    const worker = html.indexOf(`<script>${SOURCES.pdfWorker}</script>`);
    expect(worker).toBeGreaterThan(-1);
    expect(html.indexOf(`<script>${SOURCES.pdf}</script>`)).toBeGreaterThan(worker);
    // A sandboxed page has no origin: a blob: worker never starts there.
    expect(html).not.toMatch(/workerSrc|createObjectURL|new Worker/);
  });

  it("draws pages lazily for the viewer", () => {
    const html = buildPdfPreviewHtml(3, theme, SOURCES);
    expect(html).toContain("item.canvas.remove()");
    expect(html).toContain("return lazyPages(pdf, first)");
  });

  it("loads the PDF with eval-compiled fonts off", () => {
    const html = buildPdfPreviewHtml(3, theme, SOURCES);
    expect(html).toContain("getDocument({ data: bytes, isEvalSupported: false })");
  });

  it.each([true, false])("delivers the exact PDF bytes and signals parser rejection %s", async (rejects) => {
    const html = buildPdfPreviewHtml(5, theme, SOURCES);
    const start = html.lastIndexOf("<script>") + "<script>".length;
    const body = html.slice(start, html.indexOf("</script>", start));
    const elements: Record<string, unknown> = { pages: { appendChild: () => undefined } };
    const postMessage = jest.fn();
    const getDocument = jest.fn(() => ({
      promise: rejects ? Promise.reject(new Error("corrupt PDF")) : new Promise(() => undefined),
    }));
    const page = {
      window: { RECALL_PDF: { colors: {}, size: 5 }, ReactNativeWebView: { postMessage }, innerWidth: 320, devicePixelRatio: 2 },
      document: { documentElement: { style: { setProperty: () => undefined } }, getElementById: (id: string) => elements[id] },
      pdfjsLib: { getDocument },
    };
    new Function(...Object.keys(page), body)(...Object.values(page));
    const receiver = page.window as unknown as { receivePdf: (offset: number, text: string) => void };
    expect(postMessage).toHaveBeenCalledWith("read:0");
    receiver.receivePdf(0, "JVBE");
    expect(postMessage).toHaveBeenCalledWith("read:3");
    receiver.receivePdf(3, "Ri0=");
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(getDocument).toHaveBeenCalledWith({
      data: new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d]),
      isEvalSupported: false,
    });
    expect(receiver.receivePdf).toBeUndefined();
    if (rejects) expect(postMessage).toHaveBeenCalledWith("failed");
    else expect(postMessage).not.toHaveBeenCalledWith("failed");
  });

  it("ships a page script that parses", () => {
    const html = buildPdfPreviewHtml(3, theme, SOURCES);
    const start = html.lastIndexOf("<script>") + "<script>".length;
    const body = html.slice(start, html.indexOf("</script>", start));
    expect(() => new Function(body)).not.toThrow();
  });
});

describe("pdfPreviewHtml exports", () => {
  it("offer no page that may read files", () => {
    // A PDF is untrusted: no policy or page from this module opens file: to it.
    for (const [name, value] of Object.entries(pdfPage)) {
      if (typeof value === "string") expect([name, value]).toEqual([name, expect.not.stringMatching(/file:/)]);
    }
  });
});

// The last case's tall page is bound by the canvas's pixel budget, the others' by its height.
it.each([[true, 400, 40_000], [false, 400, 40_000], [false, 800, 40_000], [false, 400, 4000]] as const)(
  "measures mixed pages before drawing, restoring %s at width %s, pages %s tall", async (restore, width, tallHeight) => {
  const html = buildPdfPreviewHtml(3, theme, SOURCES);
  const start = html.lastIndexOf("<script>") + "<script>".length;
  const body = html.slice(start, html.indexOf("</script>", start));
  const pages = { style: { height: "" }, appendChild: jest.fn() };
  const frames: (() => void)[] = [];
  const target = restore ? { page: 29, fraction: 0.75 } : null;
  const render = jest.fn(() => ({ promise: Promise.resolve(), cancel: jest.fn() }));
  const viewport = {
    RECALL_PDF: { size: 3 }, innerWidth: width + 16, innerHeight: 800, scrollX: 0, scrollY: 0, devicePixelRatio: 3,
    addEventListener: jest.fn(), ReactNativeWebView: { postMessage: jest.fn() },
    scrollTo: (x: number, y: number) => {
      viewport.scrollX = x;
      viewport.scrollY = Math.min(y, parseFloat(pages.style.height) - 800);
    },
    receivePdf: jest.fn(),
  };
  const getPage = jest.fn(async (n: number) => ({
    getViewport: ({ scale }: { scale: number }) => ({
      width: width * scale,
      height: scale * (restore ? (n === 1 ? 120 : 900) : (n === 1 ? 10 : tallHeight)),
    }),
    render, cleanup: jest.fn(),
  }));
  const sandbox = {
    window: viewport,
    document: {
      documentElement: { style: {} }, getElementById: () => pages,
      createElement: () => ({ style: {}, remove: jest.fn(), getContext: jest.fn() }),
    },
    pdfjsLib: { getDocument: () => ({ promise: Promise.resolve({ numPages: 30, getPage }) }) },
    requestAnimationFrame: (f: () => void) => frames.push(f),
  };
  new Function(...Object.keys(sandbox), body)(...Object.values(sandbox));
  viewport.receivePdf(0, "QUJD", target);
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(render).not.toHaveBeenCalled();
  if (!restore) {
    expect(getPage.mock.calls.length).toBeGreaterThan(20);
    frames.shift()?.();
    expect(render).toHaveBeenCalledTimes(2);
    expect(pages.appendChild).toHaveBeenCalledTimes(2);
    const tall = pages.appendChild.mock.calls[1][0];
    expect(tall.height).toBeGreaterThan(1000);
    expect(tall.height).toBeLessThanOrEqual(8192);
    expect(tall.width * tall.height).toBeLessThanOrEqual(4_000_001);
    if (tallHeight === 4000) expect(tall.width * tall.height).toBeGreaterThan(3_990_000);
    else expect(tall.height).toBeGreaterThan(8100);
    return;
  }
  expect(getPage).toHaveBeenCalledWith(29);
  expect(viewport.scrollY).toBe(28 * 128 + 0.75 * 908);
  expect(frames.length).toBeGreaterThan(0);
  // Zoomed in and panned right: keeping the page's anchor moves the view up or down, never left.
  viewport.scrollX = 120;
  frames.shift()?.();
  expect(viewport.scrollX).toBe(120);
  const above = getPage.mock.calls.filter(([n]) => n > 1 && n < 29).length;
  expect(above).toBeGreaterThan(0);
  expect(viewport.scrollY).toBe(28 * 128 + above * (908 - 128) + 0.75 * 908);
});

// One damaged page replaced the whole viewer with "Couldn't preview this PDF", and Retry failed
// at the same page. Only the document or page 1 fails the preview now.
it.each([
  [2, false],
  [1, true],
])("gives a broken page %i a blank sheet in place, failing the preview only for page 1", async (bad, whole) => {
  const html = buildPdfPreviewHtml(3, theme, SOURCES);
  const start = html.lastIndexOf("<script>") + "<script>".length;
  const body = html.slice(start, html.indexOf("</script>", start));
  const appended: { className?: string; style: Record<string, string> }[] = [];
  const pages = { style: { height: "" }, appendChild: jest.fn((node) => appended.push(node)) };
  const frames: (() => void)[] = [];
  const posted = jest.fn();
  const viewport = {
    RECALL_PDF: { size: 3 }, innerWidth: 416, innerHeight: 800, scrollY: 0,
    addEventListener: jest.fn(), ReactNativeWebView: { postMessage: posted }, scrollTo: jest.fn(),
    receivePdf: jest.fn(),
  };
  const page = (n: number) => ({
    getViewport: () => ({ width: 400, height: 300 }),
    render: () => ({
      promise: n === bad ? Promise.reject(new Error("bad page")) : Promise.resolve(),
      cancel: jest.fn(),
    }),
    cleanup: jest.fn(),
  });
  const sandbox = {
    window: viewport,
    document: {
      documentElement: { style: {} }, getElementById: () => pages,
      createElement: (tag: string) => ({ tag, style: {}, remove: jest.fn(), getContext: jest.fn() }),
    },
    pdfjsLib: { getDocument: () => ({ promise: Promise.resolve({ numPages: 3, getPage: async (n: number) => page(n) }) }) },
    requestAnimationFrame: (f: () => void) => frames.push(f),
  };
  new Function(...Object.keys(sandbox), body)(...Object.values(sandbox));
  viewport.receivePdf(0, "QUJD", null);
  for (let round = 0; round < 4; round += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    frames.splice(0).forEach((frame) => frame());
  }
  expect(posted.mock.calls.some(([message]) => message === "failed")).toBe(whole);
  const sheets = appended.filter((node) => node.className === "broken");
  expect(sheets).toHaveLength(whole ? 0 : 1);
  if (!whole) expect(sheets[0].style).toMatchObject({ position: "absolute", height: "300px" });
});

// Review of #3191: reopened near a page pdf.js cannot open, the restore measured it with no
// catch and failed the whole preview, and Retry kept the anchor and failed again.
it("restores a position next to a page that cannot open, giving that page a blank sheet", async () => {
  const html = buildPdfPreviewHtml(3, theme, SOURCES);
  const start = html.lastIndexOf("<script>") + "<script>".length;
  const body = html.slice(start, html.indexOf("</script>", start));
  const appended: { className?: string; style: Record<string, string> }[] = [];
  const pages = { style: { height: "" }, appendChild: jest.fn((node) => appended.push(node)) };
  const frames: (() => void)[] = [];
  const posted = jest.fn();
  const viewport = {
    RECALL_PDF: { size: 3 }, innerWidth: 416, innerHeight: 800, scrollY: 0,
    addEventListener: jest.fn(), ReactNativeWebView: { postMessage: posted },
    scrollTo: (_x: number, y: number) => { viewport.scrollY = y; },
    receivePdf: jest.fn(),
  };
  const getPage = jest.fn(async (n: number) => {
    if (n === 3) throw new Error("bad page");
    return {
      getViewport: () => ({ width: 400, height: 300 }),
      render: () => ({ promise: Promise.resolve(), cancel: jest.fn() }),
      cleanup: jest.fn(),
    };
  });
  const sandbox = {
    window: viewport,
    document: {
      documentElement: { style: {} }, getElementById: () => pages,
      createElement: (tag: string) => ({ tag, style: {}, remove: jest.fn(), getContext: jest.fn() }),
    },
    pdfjsLib: { getDocument: () => ({ promise: Promise.resolve({ numPages: 3, getPage }) }) },
    requestAnimationFrame: (f: () => void) => frames.push(f),
  };
  new Function(...Object.keys(sandbox), body)(...Object.values(sandbox));
  viewport.receivePdf(0, "QUJD", { page: 2, fraction: 0.75 });
  for (let round = 0; round < 6; round += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    frames.splice(0).forEach((frame) => frame());
  }
  expect(getPage).toHaveBeenCalledWith(3);
  expect(posted).not.toHaveBeenCalledWith("failed");
  expect(viewport.scrollY).toBeGreaterThan(0);
  expect(appended.filter((node) => node.className === "broken")).toHaveLength(1);
});

// Review of #3191: a long PDF keeps canvases only around the reader, each one dropped once
// scrolled away, and a scroll reports the page it settled on.
it("keeps a 500-page PDF's canvases around the reader and reports the page scrolled to", async () => {
  const html = buildPdfPreviewHtml(3, theme, SOURCES);
  const start = html.lastIndexOf("<script>") + "<script>".length;
  const body = html.slice(start, html.indexOf("</script>", start));
  type Canvas = { tag: string; style: Record<string, string>; removed: boolean; remove: () => void; getContext: () => null };
  const canvases: Canvas[] = [];
  const pages = { style: { height: "" }, appendChild: jest.fn() };
  const frames: (() => void)[] = [];
  const timers: (() => void)[] = [];
  const posted = jest.fn();
  let onScroll: () => void = () => {};
  const viewport = {
    RECALL_PDF: { size: 3 }, innerWidth: 416, innerHeight: 800, scrollY: 0,
    addEventListener: (type: string, listener: () => void) => { if (type === "scroll") onScroll = listener; },
    ReactNativeWebView: { postMessage: posted },
    scrollTo: (_x: number, y: number) => { viewport.scrollY = y; },
    receivePdf: jest.fn(),
  };
  const getPage = jest.fn(async (n: number) => ({
    number: n,
    getViewport: () => ({ width: 400, height: 300 }),
    render: () => ({ promise: Promise.resolve(), cancel: jest.fn() }),
    cleanup: jest.fn(),
  }));
  const sandbox = {
    window: viewport,
    document: {
      documentElement: { style: {} }, getElementById: () => pages,
      createElement: (tag: string) => {
        const element: Canvas = { tag, style: {}, removed: false, remove: () => { element.removed = true; }, getContext: () => null };
        if (tag === "canvas") canvases.push(element);
        return element;
      },
    },
    pdfjsLib: { getDocument: () => ({ promise: Promise.resolve({ numPages: 500, getPage }) }) },
    requestAnimationFrame: (f: () => void) => frames.push(f),
    setTimeout: (f: () => void) => { timers.push(f); return timers.length; },
  };
  new Function(...Object.keys(sandbox), body)(...Object.values(sandbox));
  const settle = async () => {
    for (let round = 0; round < 6; round += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
      frames.splice(0).forEach((frame) => frame());
    }
  };
  const live = () => canvases.filter((canvas) => !canvas.removed);
  viewport.receivePdf(0, "QUJD", null);
  await settle();
  const atStart = live().length;
  expect(atStart).toBeGreaterThan(0);
  expect(atStart).toBeLessThanOrEqual(12); // The screen, one above and two below: not 500.
  const opened = new Set(live());
  // Pages are 308 px apart (300 and the gap): page 451 starts at the top of the screen.
  viewport.scrollTo(0, 450 * 308);
  onScroll();
  await settle();
  expect(live().length).toBeGreaterThan(0);
  expect(live().length).toBeLessThanOrEqual(12);
  expect(live().some((canvas) => opened.has(canvas))).toBe(false); // The first pages' are gone.
  const tops = live().map((canvas) => parseFloat(canvas.style.top) / 308);
  expect(Math.min(...tops)).toBeGreaterThanOrEqual(447);
  expect(Math.max(...tops)).toBeLessThanOrEqual(458);
  timers.splice(0).forEach((timer) => timer());
  expect(posted).toHaveBeenLastCalledWith("page:451:0");
});

type Canvas = {
  width: number; height: number; offsetLeft: number; offsetTop: number;
  style: Record<string, string>; remove: () => void;
};

/** What a drawing asks of a page: how large, and which corner of it. */
type Crop = { scale: number; offsetX?: number; offsetY?: number };

/** The viewer's page over a phone 416 wide that can zoom, with drawing and timers in hand. */
function zoomablePdf(numPages: number, getPage: (page: object, n: number) => Promise<object> = async (page) => page, ops: [number, unknown[]?][] = []) {
  const html = buildPdfPreviewHtml(3, theme, SOURCES);
  const start = html.lastIndexOf("<script>") + "<script>".length;
  const body = html.slice(start, html.indexOf("</script>", start));
  const shown: Canvas[] = [];
  const pages = { style: { height: "" }, appendChild: (node: Canvas) => shown.push(node) };
  const frames: (() => void)[] = [];
  const timers = new Map<number, () => void>();
  let timerId = 0;
  const view = {
    scale: 1, offsetLeft: 0, offsetTop: 0, width: 416, height: 800,
    listeners: {} as Record<string, () => void>,
    addEventListener: (type: string, listener: () => void) => { view.listeners[type] = listener; },
  };
  const page = {
    listeners: {} as Record<string, () => void>,
    RECALL_PDF: { size: 3 }, innerWidth: 416, innerHeight: 800, scrollX: 0, scrollY: 0, devicePixelRatio: 3,
    visualViewport: view, ReactNativeWebView: { postMessage: jest.fn() },
    addEventListener: (type: string, listener: () => void) => { page.listeners[type] = listener; },
    scrollTo: jest.fn(), receivePdf: jest.fn(),
  };
  const drawn: ({ done: () => void; fail: () => void; cancel: jest.Mock; canvas: Canvas } & Crop)[] = [];
  const render = jest.fn(({ viewport, canvasContext }: { viewport: Crop; canvasContext: { canvas: Canvas } }) => {
    let done = () => {};
    let fail = () => {};
    const promise = new Promise<void>((resolve, reject) => { done = resolve; fail = () => reject(new Error("not drawn")); });
    // As pdf.js does, a cancelled drawing rejects.
    const task = { promise, cancel: jest.fn(() => fail()), done, fail, canvas: canvasContext.canvas, ...viewport };
    drawn.push(task);
    return task;
  });
  const paper = (height: number) => ({
    getViewport: ({ scale, offsetX = 0, offsetY = 0 }: Crop) => ({ width: 400 * scale, height: height * scale, scale, offsetX, offsetY }),
    render, cleanup: jest.fn(), getOperatorList: async () => ({ fnArray: ops.map(([op]) => op), argsArray: ops.map(([, args]) => args ?? null) }),
  });
  const sandbox = {
    window: page,
    document: {
      documentElement: { style: {}, clientWidth: 416 }, getElementById: () => pages,
      createElement: () => {
        const node: Canvas & Record<string, unknown> = {
          width: 0, height: 0, offsetLeft: 8, style: {}, getContext: () => ({ canvas: node }),
          get offsetTop() { return Math.round(parseFloat(node.style.top)); }, // Whole pixels, as in a browser.
          get isConnected() { return shown.includes(node); },
          remove: () => { if (shown.includes(node)) shown.splice(shown.indexOf(node), 1); },
          getBoundingClientRect: () => ({
            left: 8, right: 408, top: parseFloat(node.style.top) - page.scrollY,
            bottom: parseFloat(node.style.top) + 600 - page.scrollY,
          }),
        };
        return node;
      },
    },
    pdfjsLib: { OPS: { save: 10, restore: 11, transform: 12, paintFormXObjectBegin: 74, paintFormXObjectEnd: 75, beginAnnotation: 80, endAnnotation: 81, paintImageMaskXObject: 83 }, getDocument: () => ({ promise: Promise.resolve({
      numPages, getPage: (n: number) => getPage(paper(600), n),
    }) }) },
    requestAnimationFrame: (f: () => void) => frames.push(f),
    setTimeout: (f: () => void) => { timers.set(++timerId, f); return timerId; },
    clearTimeout: (id: number) => timers.delete(id),
  };
  new Function(...Object.keys(sandbox), body)(...Object.values(sandbox));
  const flush = async () => {
    for (let round = 0; round < 4; round += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
      frames.splice(0).forEach((frame) => frame());
    }
  };
  const settle = async () => {
    const due = [...timers.values()];
    timers.clear();
    due.forEach((timer) => timer());
    await flush();
  };
  const zoom = (to: Partial<typeof view>) => {
    Object.assign(view, to);
    page.innerWidth = view.width; // As iOS reports it.
    view.listeners.resize();
  };
  page.receivePdf(0, "QUJD", null);
  return { page, view, shown, drawn, render, paper, flush, settle, zoom };
}

// Zoomed in, the page's own pixels were stretched and the text blurred.
it("draws the part on screen again at the zoomed size, and drops it when zoomed out", async () => {
  const { page, view, shown, drawn, render, flush, settle, zoom } = zoomablePdf(1);
  await flush();
  expect(shown).toHaveLength(1);

  // A pinch reports many sizes: one drawing, once it settles.
  for (let i = 0; i < 5; i += 1) zoom({ scale: 4, offsetLeft: 100, offsetTop: 200, width: 104, height: 200 });
  expect(render).toHaveBeenCalledTimes(1);
  await settle();
  expect(render).toHaveBeenCalledTimes(2);
  expect(shown).toHaveLength(1); // The page still shows; nothing blanks while this draws.
  drawn[1].done();
  await flush();
  expect(shown).toHaveLength(2);
  // Twelve pixels per page pixel, a phone's three four times over, whatever innerWidth says.
  expect(shown[1]).toMatchObject({ width: 104 * 12, height: 200 * 12 });
  // The part on screen: 92 across the page (it starts at 8) and 200 down it.
  expect(drawn[1]).toMatchObject({ scale: 12, offsetX: -92 * 12, offsetY: -200 * 12 });
  expect(shown[1].style).toMatchObject({ left: "100px", top: "200px", width: "104px" });

  // Panned twice in a row: the first drawing is cancelled, and the old part stays until the new.
  view.offsetTop = 260;
  view.listeners.scroll();
  await settle();
  view.offsetTop = 300;
  page.listeners.scroll(); // Some pans scroll the page and not the view on it.
  await settle();
  expect(drawn[2].cancel).toHaveBeenCalled();
  expect(shown).toHaveLength(2);
  drawn[3].done();
  await flush();
  expect(shown).toHaveLength(2);
  expect(shown[1].style.top).toBe("300px");
  expect(drawn[3]).toMatchObject({ offsetX: -92 * 12, offsetY: -300 * 12 });

  zoom({ scale: 1, offsetLeft: 0, offsetTop: 0, width: 416, height: 800 });
  await settle();
  expect(shown).toHaveLength(1);
});

it("sharpens a page that opens late, and moves a sharp part with its page", async () => {
  let open: (page: object) => void = () => {};
  let asked = 0;
  // Page 1 is read once to start; opened again to be shown, it comes late and taller.
  const pdf = zoomablePdf(2, (page, n) =>
    n === 1 && ++asked > 1 ? new Promise((resolve) => { open = resolve; }) : Promise.resolve(page));
  await pdf.flush();
  expect(pdf.shown).toHaveLength(1); // Page 2, below the space kept for page 1.
  pdf.zoom({ scale: 4, offsetLeft: 100, offsetTop: 550, width: 104, height: 200 });
  await pdf.settle();
  pdf.drawn[1].done();
  await pdf.flush();
  expect(pdf.shown[1].style.top).toBe("608px");
  open(pdf.paper(700));
  await pdf.flush();
  expect(pdf.shown[0].style.top).toBe("708px");
  expect(pdf.shown[1].style.top).toBe("708px");
  // Page 1's own sharp part, with no touch since it opened: 550 down that page.
  await pdf.settle();
  expect(pdf.drawn).toContainEqual(expect.objectContaining({ scale: 12, offsetY: -550 * 12 }));
});

// pdf.js gives a page-sized mask a canvas of the whole page at the drawing's size: 54 million
// pixels at 5x, for a screenful of three.
it.each([
  // The scan as large as its paper, 400 by 600, and one twice that each way, cropped by it.
  ["as large as its page", [400, 600], [[12, [400, 0, 0, 600, 0, 0]], [83]]],
  ["cropped by its page", [800, 1200], [[10], [12, [800, 0, 0, 1200, -200, -300]], [83], [11]]],
  // The canvas is the box around it: 1600 wide, not the 800 its area suggests.
  ["on a slant", [1600, 1200], [[12, [800, 0, -800, 1200, 200, -300]], [83]]],
  ["inside a form", [800, 1200], [[74, [[2, 0, 0, 2, 0, 0]]], [12, [400, 0, 0, 600, 0, 0]], [83], [75]]],
  // pdf.js ends a stamp without undoing its transform: the next one starts from the page again.
  ["inside the second of two stamps", [800, 1200], [
    [80, ["a", [0, 0, 80, 120], [1, 0, 0, 1, 0, 0], [3, 0, 0, 3, 0, 0]]], [12, [9, 0, 0, 9, 0, 0]], [81],
    [80, ["b", [0, 0, 800, 1200], [4, 0, 0, 4, 0, 0], [0.5, 0, 0, 0.5, 0, 0]]], [12, [400, 0, 0, 600, 0, 0]], [83], [81],
  ]],
] as [string, [number, number], [number, unknown[]?][]][])(
  "draws a black and white scan %s no larger than a phone can hold",
  async (_label, [width, height], ops) => {
    const pdf = zoomablePdf(1, async (page) => page, ops);
    await pdf.flush();
    pdf.zoom({ scale: 5, offsetLeft: 100, offsetTop: 200, width: 83, height: 160 });
    await pdf.settle();
    const { scale } = pdf.drawn[1];
    expect(width * scale * height * scale).toBeCloseTo(16_000_000, -2);
  },
);

it("leaves a page alone when its scan may be drawn no sharper than it already is", async () => {
  const pdf = zoomablePdf(1, async (page) => page, [[12, [8000, 0, 0, 12_000, 0, 0]], [83]]);
  await pdf.flush();
  pdf.zoom({ scale: 5, offsetLeft: 100, offsetTop: 200, width: 83, height: 160 });
  await pdf.settle();
  expect(pdf.drawn).toHaveLength(1);
});

it("still sharpens the next page when one has no canvas memory left", async () => {
  const pdf = zoomablePdf(2);
  await pdf.flush();
  pdf.zoom({ scale: 2, offsetLeft: 0, offsetTop: 500, width: 208, height: 400 });
  await pdf.settle();
  const before = pdf.drawn.length;
  pdf.render.mockImplementationOnce(() => { throw new TypeError("canvasContext is null"); });
  pdf.zoom({ scale: 3, offsetLeft: 0, offsetTop: 500, width: 139, height: 267 });
  await pdf.settle();
  expect(pdf.drawn).toHaveLength(before + 1);
});

it("draws a page with a small black and white logo at the screen's own sharpness", async () => {
  const pdf = zoomablePdf(1, async (page) => page, [[12, [72, 0, 0, 36, 0, 0]], [83]]);
  await pdf.flush();
  pdf.zoom({ scale: 5, offsetLeft: 100, offsetTop: 200, width: 83, height: 160 });
  await pdf.settle();
  expect(pdf.drawn[1].scale).toBe(15);
});

it("lays the sharp part exactly over a page that starts between two pixels", async () => {
  const pdf = zoomablePdf(2, async () => pdf.paper(600.4));
  await pdf.flush();
  pdf.zoom({ scale: 5, offsetLeft: 100, offsetTop: 700, width: 83, height: 160 });
  await pdf.settle();
  expect(pdf.shown[1].style.top).toBe("608.4px");
  expect(parseFloat(pdf.drawn.at(-1)!.canvas.style.top!)).toBeCloseTo(700, 6);
});

it.each(["cancelled", "failed"])("lets go of a %s drawing's canvas, keeping the page and its last sharp part", async (how) => {
  const pdf = zoomablePdf(1);
  await pdf.flush();
  pdf.zoom({ scale: 4, offsetLeft: 100, offsetTop: 200, width: 104, height: 200 });
  await pdf.settle();
  pdf.drawn[1].done();
  await pdf.flush();
  const before = [...pdf.shown];
  expect(before).toHaveLength(2);
  pdf.view.offsetTop = 260;
  pdf.view.listeners.scroll();
  await pdf.settle();
  const { canvas, cancel, fail } = pdf.drawn[2];
  expect(canvas.width).toBeGreaterThan(0);
  if (how === "cancelled") cancel();
  else fail();
  await pdf.flush();
  expect(canvas).toMatchObject({ width: 0, height: 0 });
  expect(pdf.shown).toEqual(before);
  expect(before[1].width).toBe(104 * 12);
});

it("draws each page on screen once, and no page off it, as their scans are measured", async () => {
  const pdf = zoomablePdf(3, async (page) => page, [[12, [400, 0, 0, 600, 0, 0]], [83]]);
  await pdf.flush();
  const pages = pdf.drawn.length;
  expect(pages).toBeGreaterThan(1);
  pdf.zoom({ scale: 4, offsetLeft: 100, offsetTop: 200, width: 104, height: 200 });
  await pdf.settle();
  expect(pdf.drawn).toHaveLength(pages + 1);
});

it("lets go of a sharp part, drawn or still drawing, with the page it lies on", async () => {
  const pdf = zoomablePdf(9);
  await pdf.flush();
  const pages = pdf.drawn.length;
  pdf.zoom({ scale: 4, offsetLeft: 100, offsetTop: 200, width: 104, height: 200 });
  await pdf.settle();
  pdf.drawn[pages]!.done();
  await pdf.flush();
  const sharp = pdf.shown.at(-1)!;
  expect(sharp.width).toBe(104 * 12);
  pdf.view.offsetTop = 260;
  pdf.view.listeners.scroll();
  await pdf.settle();
  const pending = pdf.drawn.at(-1)!;

  pdf.page.scrollY = 4000;
  pdf.page.listeners.scroll();
  await pdf.flush();
  expect(pending.cancel).toHaveBeenCalled();
  expect(pdf.shown).not.toContain(sharp);
  expect(sharp).toMatchObject({ width: 0, height: 0 });

  // The page scrolled to is sharpened in turn: from 100 across and 4260 down the document.
  const before = pdf.drawn.length;
  await pdf.settle();
  const part = pdf.drawn.slice(before).find((drawing) => drawing.scale === 12)!;
  expect(part.offsetX).toBe(-92 * 12);
  expect(parseFloat(part.canvas.style.top!)).toBeCloseTo(4260, 6);
});

it("leaves a page whose repeated pattern holds a scan at its first drawing", async () => {
  const pattern = { fnArray: [12, 83], argsArray: [[8, 0, 0, 8, 0, 0], null] };
  const pdf = zoomablePdf(1, async (page) => page, [[59, ["TilingPattern", null, pattern, [1, 0, 0, 1, 0, 0]]]]);
  await pdf.flush();
  pdf.zoom({ scale: 5, offsetLeft: 100, offsetTop: 200, width: 83, height: 160 });
  await pdf.settle();
  expect(pdf.drawn).toHaveLength(1);
});

it("draws a tablet's part on screen with no more than six million pixels", async () => {
  const pdf = zoomablePdf(1);
  await pdf.flush();
  pdf.page.devicePixelRatio = 6;
  pdf.zoom({ scale: 1.5, offsetLeft: 8, offsetTop: 0, width: 400, height: 600 });
  await pdf.settle();
  const { width, height } = pdf.drawn[1].canvas;
  expect(width * height).toBeGreaterThan(5_990_000);
  expect(width * height).toBeLessThan(6_010_000);
});

it("lets go of a page's sharp part when the page itself cannot be drawn", async () => {
  const pdf = zoomablePdf(2);
  await pdf.flush();
  pdf.zoom({ scale: 4, offsetLeft: 100, offsetTop: 700, width: 104, height: 200 });
  await pdf.settle();
  pdf.drawn[2].done();
  await pdf.flush();
  const sharp = pdf.drawn[2].canvas;
  expect(pdf.shown).toContain(sharp);
  pdf.drawn[1].fail();
  await pdf.flush();
  expect(pdf.shown).not.toContain(sharp);
  expect(sharp).toMatchObject({ width: 0, height: 0 });
  expect(pdf.shown.at(-1)).toMatchObject({ className: "broken", style: { width: "400px" } });
});
