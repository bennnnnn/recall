/**
 * Mermaid diagrams, charts and SMILES drawings load one shared page file per
 * kind (lib/preview/previewPageFile.ts) and hand it each block's data, instead of
 * building a page of up to 3.4 MB per block. These tests pin what the WebView
 * gets: the file, the data, and settings no looser than the inline pages had.
 */
import { act, fireEvent, render, waitFor } from "@testing-library/react-native";
import type { ReactElement } from "react";
import { Linking, Platform, StyleSheet, View } from "react-native";

import { ChartBlock } from "@/components/rich/ChartBlock";
import { Chemistry2DView } from "@/components/rich/ChemistryBlock";
import { MermaidBlock } from "@/components/rich/MermaidBlock";
import { MermaidFullScreen } from "@/components/rich/MermaidFullScreen";
import { CHART_PAGE } from "@/lib/chart/previewHtml";
import { SMILES_DRAWER_PAGE } from "@/lib/chemistry/smilesDrawerHtml";
import { MERMAID_PAGE } from "@/lib/mermaid/previewHtml";
import { MERMAID_MIN_HEIGHT } from "@/lib/mermaid/previewHeight";
import { createListenerSet } from "@/lib/listenerSet";
import type { PreviewPage } from "@/lib/preview/previewPage";
import { resetWebViewMountQueueForTest } from "@/lib/preview/webViewMountQueue";
import {
  isInlineWebViewResident,
  resetInlineWebViewsForTest,
  setInlineWebViewNear,
} from "@/lib/preview/webViewResidency";
import { RichViewportContext } from "@/lib/richViewport";
import {
  forgetPreviewPageFile,
  previewPageFile,
  readyPreviewPageFile,
} from "@/lib/preview/previewPageFile";

jest.mock("expo-file-system/legacy", () => ({}));
jest.mock("expo-web-browser", () => ({ openBrowserAsync: jest.fn() }));
jest.mock("@/lib/preview/previewPageFile", () => ({
  previewPageFile: jest.fn(),
  readyPreviewPageFile: jest.fn(() => null),
  forgetPreviewPageFile: jest.fn(),
}));

const mockTheme = { dark: false };
jest.mock("@/lib/theme/colors", () => {
  const actual = jest.requireActual("@/lib/theme/colors");
  return { ...actual, useTheme: () => (mockTheme.dark ? actual.darkTheme : actual.lightTheme) };
});

/** Every render of the preview WebView, and how many times one mounted. */
const mockWebView = { renders: [] as Record<string, unknown>[], mounts: 0 };
jest.mock("@/lib/webView", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  const { View } = jest.requireActual<typeof import("react-native")>("react-native");
  function MockWebView(props: Record<string, unknown>) {
    React.useEffect(() => {
      mockWebView.mounts += 1;
    }, []);
    mockWebView.renders.push(props);
    return React.createElement(View, { testID: "preview-webview" });
  }
  return {
    ...jest.requireActual("@/lib/webView"),
    getPreviewWebView: () => ({ mode: "rnc", Component: MockWebView }),
  };
});

const lastProps = () => mockWebView.renders[mockWebView.renders.length - 1]!;

type Case = {
  page: PreviewPage;
  element: (data: string) => ReactElement;
  /** The block's data, and another to switch to. */
  data: [string, string];
  /** How the data reads inside the injected JSON. */
  inScript: (data: string) => string;
  failure: string;
  /** What the page posts when it cannot draw the data, and what the card then says. */
  drawError: [message: object, text: string];
};

const CASES: [string, Case][] = [
  [
    "a Mermaid diagram",
    {
      page: MERMAID_PAGE,
      element: (data) => <MermaidBlock content={data} />,
      data: ["graph TD; A-->B", "graph LR; X-->Y"],
      inScript: (data) => `"source":${JSON.stringify(data)}`,
      failure: "rich.diagram_error",
      drawError: [{ kind: "mermaid-error", message: "Parse error on line 1" }, "rich.diagram_error"],
    },
  ],
  [
    "a chart",
    {
      page: CHART_PAGE,
      element: (data) => <ChartBlock content={data} />,
      data: ['{"mark":"bar","data":{"values":[{"a":1}]}}', '{"mark":"line","data":{"values":[{"a":2}]}}'],
      inScript: (data) => JSON.stringify(data),
      failure: "rich.chart_data_instead",
      // Not Vega's message: the card says it could not draw the chart and shows its data.
      drawError: [{ kind: "chart-error", message: "Unrecognized mark" }, "rich.chart_data_instead"],
    },
  ],
  [
    "a SMILES drawing",
    {
      page: SMILES_DRAWER_PAGE,
      element: (data) => <Chemistry2DView smiles={data} fence="chemistry" />,
      data: ["CCO", "c1ccccc1"],
      inScript: (data) => `"smiles":${JSON.stringify(data)}`,
      failure: "rich.chemistry_renderer_unavailable",
      drawError: [{ kind: "chemistry-error", code: "render" }, "rich.chemistry_invalid"],
    },
  ],
];

const fileFor = (page: PreviewPage) => `file:///cache/preview-pages/${page.name}-0123456789abcdef.html`;

type Guard = (request: Record<string, unknown>) => boolean;
const guard = () => lastProps().onShouldStartLoadWithRequest as Guard;
/** The native touch system: the user's finger lands on the card (script in the page cannot do this). */
const touch = () => (lastProps().onTouchStart as (event: unknown) => void)({ nativeEvent: { timestamp: 0 } });
/** What react-native-webview 14 sends on Android: a URL, no navigation type, frame or gesture. */
const android = (url: string) => ({ url, loading: false, canGoBack: false, canGoForward: false, lockIdentifier: 1 });
/** The page posting `message` to the app. */
const post = (message: object) =>
  act(async () =>
    (lastProps().onMessage as (event: { nativeEvent: { data: string } }) => void)({
      nativeEvent: { data: JSON.stringify(message) },
    }),
  );

afterEach(() => {
  jest.restoreAllMocks();
});

beforeEach(() => {
  jest.replaceProperty(Platform, "OS", "ios");
  jest.spyOn(Linking, "openURL").mockReset().mockResolvedValue(undefined);
  mockWebView.renders.length = 0;
  mockWebView.mounts = 0;
  mockTheme.dark = false;
  jest.mocked(readyPreviewPageFile).mockReset().mockReturnValue(null);
  jest.mocked(forgetPreviewPageFile).mockReset();
  jest.mocked(previewPageFile).mockReset().mockImplementation(async (page) => fileFor(page));
});

describe.each(CASES)("%s", (_name, { page, element, data, inScript, failure, drawError }) => {
  const file = fileFor(page);

  it("loads its kind's page file and hands it this block's data", async () => {
    const { findByTestId } = await render(element(data[0]));
    await findByTestId("preview-webview");

    expect(previewPageFile).toHaveBeenCalledWith(page);
    const props = lastProps();
    expect(props.source).toEqual({ uri: file });
    // Handed before the page loads and again once it has (Android may run the first late).
    expect(props.injectedJavaScriptBeforeContentLoaded).toBe(props.injectedJavaScript);
    expect(props.injectedJavaScript).toContain(inScript(data[0]));
  });

  it.each(["onContentProcessDidTerminate", "onRenderProcessGone"])(
    "loads the page again once after %s, then offers Retry",
    async (handler) => {
      const { findByTestId, findByText, getByTestId, queryByTestId } = await render(element(data[0]));
      await findByTestId("preview-webview");
      expect(mockWebView.mounts).toBe(1);

      // The first loss: the page mounts afresh by itself.
      await act(async () => (lastProps()[handler] as () => void)());
      await findByTestId("preview-webview");
      expect(mockWebView.mounts).toBe(2);
      expect(queryByTestId("preview-lost")).toBeNull();

      // The second: Retry in place of a blank card.
      await act(async () => (lastProps()[handler] as () => void)());
      expect(await findByText("preview.lost")).toBeTruthy();
      expect(queryByTestId("preview-webview")).toBeNull();
      await act(async () => fireEvent.press(getByTestId("preview-lost-retry")));
      await findByTestId("preview-webview");
      expect(queryByTestId("preview-lost")).toBeNull();
      expect(mockWebView.mounts).toBe(3);
    },
  );

  it("counts losses in a minute: a page that loads and dies again stops at Retry", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(1_000_000);
    const { findByTestId, queryByTestId } = await render(element(data[0]));
    await findByTestId("preview-webview");
    const lose = () => act(async () => (lastProps().onContentProcessDidTerminate as () => void)());
    const load = () => act(async () => (lastProps().onLoad as (() => void) | undefined)?.());
    await lose();
    await load();
    // The reloaded page runs out of memory again 5 s later: no endless reload.
    now.mockReturnValue(1_005_000);
    await lose();
    expect(await findByTestId("preview-lost")).toBeTruthy();
    expect(mockWebView.mounts).toBe(2);
    // An hour on (Retry, then two losses far apart): each reloads by itself.
    await act(async () => fireEvent.press(await findByTestId("preview-lost-retry")));
    now.mockReturnValue(4_600_000);
    await lose();
    now.mockReturnValue(8_200_000);
    await lose();
    await findByTestId("preview-webview");
    expect(queryByTestId("preview-lost")).toBeNull();
    expect(mockWebView.mounts).toBe(5);
  });

  it("keeps the WebView as locked down as the inline page was", async () => {
    const { findByTestId } = await render(element(data[0]));
    await findByTestId("preview-webview");
    const props = lastProps();

    expect(props.javaScriptEnabled).toBe(true);
    expect(props.domStorageEnabled).toBe(false);
    // Android needs file access to open a file:// page; iOS reads only the page itself.
    expect(props.allowFileAccess).toBe(true);
    expect(props.allowingReadAccessToURL).toBeUndefined();
    expect(props.allowFileAccessFromFileURLs).toBeUndefined();
    expect(props.allowUniversalAccessFromFileURLs).toBeUndefined();
    expect(props.originWhitelist).toEqual(["*"]);
    // A link opens only right after the native touch system saw a finger on the card.
    expect(props.onTouchStart).toEqual(expect.any(Function));
    // No window (Android) or link preview (iOS) that loads outside the guard.
    expect(props.setSupportMultipleWindows).toBe(false);
    expect(props.allowsLinkPreview).toBe(false);

    const allow = guard();
    expect(allow({ url: file })).toBe(true);
    expect(allow({ url: "https://example.com/?leak=1" })).toBe(false);
    expect(allow({ url: "file:///cache/att-1-2-doc.pdf" })).toBe(false);
    expect(allow({ url: "about:blank" })).toBe(false);
    // What the page loads by itself never opens outside the card either.
    expect(Linking.openURL).not.toHaveBeenCalled();
  });

  it("opens a link the user taps in the card as a chat link would", async () => {
    const { findByTestId } = await render(element(data[0]));
    await findByTestId("preview-webview");

    // iOS: a tap on a link the page did not catch reaches the guard.
    touch();
    expect(guard()({ url: "javascript:alert(1)", navigationType: "click", isTopFrame: true })).toBe(false);
    expect(guard()({ url: "file:///cache/att-1-2-doc.pdf", navigationType: "click", isTopFrame: true })).toBe(false);
    expect(guard()({ url: "https://example.com/a", navigationType: "click", isTopFrame: true })).toBe(false);
    // One tap, one link.
    expect(guard()({ url: "tel:123", navigationType: "click", isTopFrame: true })).toBe(false);
    expect(Linking.openURL).toHaveBeenCalledTimes(1);
    expect(Linking.openURL).toHaveBeenCalledWith("https://example.com/a");

    // Android says nothing about what started a navigation: the touch decides.
    jest.replaceProperty(Platform, "OS", "android");
    touch();
    expect(guard()(android("https://example.com/b"))).toBe(false);
    expect(Linking.openURL).toHaveBeenCalledTimes(2);
    expect(Linking.openURL).toHaveBeenLastCalledWith("https://example.com/b");
  });

  it.each(["ios", "android"] as const)(
    "opens nothing on %s that the page's script sends it to with no finger on the card",
    async (os) => {
      jest.replaceProperty(Platform, "OS", os);
      const { findByTestId } = await render(element(data[0]));
      await findByTestId("preview-webview");

      for (const url of ["tel:+19005550100", "sms:+15550100?body=hi", "https://evil.example/phish"]) {
        // location = "…" (Android reports nothing), or a link script made and clicked (iOS says "click").
        expect(guard()(os === "ios" ? { url, navigationType: "click", isTopFrame: true } : android(url))).toBe(false);
        // window.open, or a link message the script posted itself.
        await post({ kind: "preview-link", url });
      }
      expect(Linking.openURL).not.toHaveBeenCalled();
    },
  );

  it("opens the links the page hands over and leaves the rest of its messages to the card", async () => {
    const { findByTestId, findByText, queryByTestId } = await render(element(data[0]));
    await findByTestId("preview-webview");

    touch();
    await post({ kind: "preview-link", url: "javascript:alert(1)" });
    await post({ kind: "preview-link", url: "raylem://chat/1" });
    await post({ kind: "preview-link", url: "https://example.com/b" });
    await post({ kind: "preview-link", url: "https://example.com/c" });
    expect(Linking.openURL).toHaveBeenCalledTimes(1);
    expect(Linking.openURL).toHaveBeenCalledWith("https://example.com/b");
    expect(queryByTestId("preview-webview")).toBeTruthy();

    await post(drawError[0]);
    expect(await findByText(drawError[1])).toBeTruthy();
    expect(Linking.openURL).toHaveBeenCalledTimes(1);
  });

  it("offers no larger view of a drawing that failed", async () => {
    const { findByTestId, findByText, queryByLabelText } = await render(element(data[0]));
    await findByTestId("preview-webview");
    await post(drawError[0]);
    await findByText(drawError[1]);
    expect(queryByLabelText("rich.diagram_full_screen")).toBeNull();
    expect(queryByLabelText("rich.expand")).toBeNull();
  });

  it("waits for the page file before mounting a WebView", async () => {
    let finish: (uri: string) => void = () => undefined;
    jest.mocked(previewPageFile).mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const { queryByTestId, findByTestId } = await render(element(data[0]));
    expect(queryByTestId("preview-webview")).toBeNull();

    await act(async () => finish(file));
    expect(await findByTestId("preview-webview")).toBeTruthy();
  });

  it("mounts at once on a page file this run already has", async () => {
    jest.mocked(readyPreviewPageFile).mockReturnValue(file);
    const { findByTestId } = await render(element(data[0]));
    await findByTestId("preview-webview");
    expect(previewPageFile).not.toHaveBeenCalled();
    expect(lastProps().source).toEqual({ uri: file });
  });

  it("says so when the page file cannot be written", async () => {
    jest.mocked(previewPageFile).mockRejectedValue(new Error("Storage unavailable."));
    const { findByText, queryByTestId } = await render(element(data[0]));
    expect(await findByText(failure)).toBeTruthy();
    expect(queryByTestId("preview-webview")).toBeNull();
  });

  it("writes the page file again when the WebView cannot load it, once", async () => {
    const { findByTestId, findByText, queryByText } = await render(element(data[0]));
    await findByTestId("preview-webview");
    expect(mockWebView.mounts).toBe(1);

    // The system cleared the cache: the file is written again and loads in a fresh WebView.
    await act(async () => (lastProps().onError as () => void)());
    expect(forgetPreviewPageFile).toHaveBeenCalledWith(page, file);
    await waitFor(() => expect(mockWebView.mounts).toBe(2));
    expect(previewPageFile).toHaveBeenCalledTimes(2);
    expect(lastProps().source).toEqual({ uri: file });
    expect(queryByText(failure)).toBeNull();

    // It failed again: the card says so instead of trying forever.
    await act(async () => (lastProps().onError as () => void)());
    expect(forgetPreviewPageFile).toHaveBeenCalledTimes(2);
    expect(await findByText(failure)).toBeTruthy();
    expect(previewPageFile).toHaveBeenCalledTimes(2);
  });

  it("writes again a page file this run had at once, when the WebView cannot load it", async () => {
    jest.mocked(readyPreviewPageFile).mockReturnValue(file);
    const { findByTestId } = await render(element(data[0]));
    await findByTestId("preview-webview");

    await act(async () => (lastProps().onError as () => void)());
    expect(forgetPreviewPageFile).toHaveBeenCalledWith(page, file);
    await waitFor(() => expect(mockWebView.mounts).toBe(2));
    expect(previewPageFile).toHaveBeenCalledWith(page);
  });

  it("starts a fresh WebView on the same file for new data or a new theme", async () => {
    const view = await render(element(data[0]));
    await view.findByTestId("preview-webview");
    expect(mockWebView.mounts).toBe(1);

    await view.rerender(element(data[1]));
    await waitFor(() => expect(mockWebView.mounts).toBe(2));
    expect(lastProps().injectedJavaScript).toContain(inScript(data[1]));

    mockTheme.dark = true;
    await view.rerender(element(data[1]));
    await waitFor(() => expect(mockWebView.mounts).toBe(3));
    expect(lastProps().source).toEqual({ uri: file });
    expect(previewPageFile).toHaveBeenCalledTimes(1);
  });
});

it("opens a full-screen diagram afresh after one that stopped was closed", async () => {
  const page = (visible: boolean) => (
    <MermaidFullScreen visible={visible} source="graph TD; A-->B" title="Diagram" onClose={jest.fn()} />
  );
  const view = await render(page(true));
  await view.findByTestId("preview-webview");
  const lose = () => act(async () => (lastProps().onContentProcessDidTerminate as () => void)());
  await lose();
  await lose();
  expect(await view.findByTestId("preview-lost")).toBeTruthy();
  // Closed and opened again: the diagram, not "This preview stopped."
  await view.rerender(page(false));
  await view.rerender(page(true));
  expect(await view.findByTestId("preview-webview")).toBeTruthy();
  expect(view.queryByTestId("preview-lost")).toBeNull();
});

describe.each(CASES)("%s in the chat thread", (_name, { element, data, drawError }) => {
  const where = { top: 100 };
  const moves = createListenerSet();
  const viewport = { subscribe: moves.subscribe, seen: () => null, active: true, shown: true };
  const OTHERS = ["other-1", "other-2", "other-3"];

  beforeEach(() => {
    resetInlineWebViewsForTest();
    resetWebViewMountQueueForTest();
    where.top = 100;
    jest
      .spyOn(View.prototype as unknown as { measureInWindow: () => void }, "measureInWindow")
      .mockImplementation((...args: unknown[]) =>
        (args[0] as (x: number, y: number, width: number, height: number) => void)(0, where.top, 300, 200),
      );
  });

  it("measures itself, lets its WebView go far off screen, loads it again when back, and frees its place", async () => {
    const view = await render(<RichViewportContext.Provider value={viewport}>{element(data[0])}</RichViewportContext.Provider>);
    // Its first frames measure where it is: on screen, it loads.
    await view.findByTestId("preview-webview");
    expect(View.prototype.measureInWindow).toHaveBeenCalled();
    expect(mockWebView.mounts).toBe(1);

    // Three other blocks near the screen, and this one scrolled far away: it lets its WebView go.
    for (const id of OTHERS) setInlineWebViewNear(id, true);
    where.top = 5000;
    await act(async () => moves.emit());
    await waitFor(() => expect(view.queryByTestId("preview-webview")).toBeNull());

    // Scrolled back: it loads again.
    where.top = 100;
    await act(async () => moves.emit());
    await view.findByTestId("preview-webview");
    expect(mockWebView.mounts).toBe(2);

    // Gone from the list: the other three keep their WebViews as they leave the screen.
    await view.unmount();
    for (const id of OTHERS) setInlineWebViewNear(id, false);
    expect(OTHERS.map(isInlineWebViewResident)).toEqual([true, true, true]);
  });

  // Review of #3165: a block that failed to draw shows its error, no WebView; it held a
  // place in the count all the same, so other blocks kept fewer.
  it("holds no place once it failed to draw", async () => {
    const view = await render(<RichViewportContext.Provider value={viewport}>{element(data[0])}</RichViewportContext.Provider>);
    await view.findByTestId("preview-webview");
    await post(drawError[0]);
    await view.findByText(drawError[1]);

    for (const id of OTHERS) setInlineWebViewNear(id, true);
    for (const id of OTHERS) setInlineWebViewNear(id, false);
    expect(OTHERS.map(isInlineWebViewResident)).toEqual([true, true, true]);
  });
});

// Review of #3169: showing a diagram's source lets its WebView go, and showing the diagram again
// asks for a place and a ticket again.
it("lets a Mermaid diagram's WebView go while its source shows, and loads it again", async () => {
  resetInlineWebViewsForTest();
  resetWebViewMountQueueForTest();
  const moves = createListenerSet();
  const viewport = { subscribe: moves.subscribe, seen: () => null, active: true, shown: true };
  jest
    .spyOn(View.prototype as unknown as { measureInWindow: () => void }, "measureInWindow")
    .mockImplementation((...args: unknown[]) =>
      (args[0] as (x: number, y: number, width: number, height: number) => void)(0, 100, 300, 200),
    );
  const others = ["other-1", "other-2", "other-3"];
  const view = await render(
    <RichViewportContext.Provider value={viewport}>
      <MermaidBlock content="graph TD; A-->B" />
    </RichViewportContext.Provider>,
  );
  await view.findByTestId("preview-webview");
  await act(async () => fireEvent.press(view.getByLabelText("rich.source")));
  expect(view.queryByTestId("preview-webview")).toBeNull();
  // Its place is free: three others near the screen, then away, all keep theirs.
  for (const id of others) setInlineWebViewNear(id, true);
  for (const id of others) setInlineWebViewNear(id, false);
  expect(others.map(isInlineWebViewResident)).toEqual([true, true, true]);

  await act(async () => fireEvent.press(view.getByLabelText("rich.diagram")));
  await view.findByTestId("preview-webview");
});

// Review of #3169: a drawing that failed takes a place and a ticket again for a new SMILES.
it("draws again after a molecule failed to draw, for a new SMILES", async () => {
  resetInlineWebViewsForTest();
  resetWebViewMountQueueForTest();
  const view = await render(<Chemistry2DView smiles="C1CC" fence="chemistry" />);
  await view.findByTestId("preview-webview");
  await post({ kind: "chemistry-error", code: "render" });
  await view.findByText("rich.chemistry_invalid");
  expect(view.queryByTestId("preview-webview")).toBeNull();

  await view.rerender(<Chemistry2DView smiles="CCO" fence="chemistry" />);
  await view.findByTestId("preview-webview");
});

/** The height set on the nearest sized view above `node`: the card's frame around a WebView. */
function heightAbove(node: { props: { style?: unknown }; parent: unknown } | null): number | undefined {
  for (let at = node?.parent as typeof node; at; at = at.parent as typeof node) {
    const height = (StyleSheet.flatten(at.props.style as never) as { height?: number } | undefined)?.height;
    if (height != null) return height;
  }
  return undefined;
}

// Review of #3165: a diagram let go off screen shows its placeholder at the diagram's own
// height, so scrolling back past it does not jump.
it("keeps a let-go Mermaid diagram's height in its placeholder", async () => {
  resetInlineWebViewsForTest();
  resetWebViewMountQueueForTest();
  const where = { top: 100 };
  const moves = createListenerSet();
  const viewport = { subscribe: moves.subscribe, seen: () => null, active: true, shown: true };
  jest
    .spyOn(View.prototype as unknown as { measureInWindow: () => void }, "measureInWindow")
    .mockImplementation((...args: unknown[]) =>
      (args[0] as (x: number, y: number, width: number, height: number) => void)(0, where.top, 300, 200),
    );
  const view = await render(
    <RichViewportContext.Provider value={viewport}>
      <MermaidBlock content="graph TD; A-->B" />
    </RichViewportContext.Provider>,
  );
  const webview = await view.findByTestId("preview-webview");
  await post({ kind: "mermaid-size", height: 300 });
  const drawn = heightAbove(webview) as number;
  expect(drawn).toBeGreaterThan(MERMAID_MIN_HEIGHT);

  for (const id of ["other-1", "other-2", "other-3"]) setInlineWebViewNear(id, true);
  where.top = 5000;
  await act(async () => moves.emit());
  await waitFor(() => expect(view.queryByTestId("preview-webview")).toBeNull());
  expect(StyleSheet.flatten(view.getByTestId("mermaid-loading").props.style).height).toBe(drawn);
});

it("holds no WebView for a molecule's 2D drawing while its 3D view is shown", async () => {
  const view = await render(<Chemistry2DView smiles="CCO" fence="molecule" hidden />);
  await waitFor(() => expect(previewPageFile).toHaveBeenCalled());
  await act(async () => undefined);
  expect(view.queryByTestId("preview-webview")).toBeNull();

  await view.rerender(<Chemistry2DView smiles="CCO" fence="molecule" />);
  await view.findByTestId("preview-webview");
});

