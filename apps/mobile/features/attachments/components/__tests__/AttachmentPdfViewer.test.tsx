import { act, fireEvent, render, waitFor } from "@testing-library/react-native";
import { getInfoAsync, readAsStringAsync } from "expo-file-system/legacy";
import { Linking, StyleSheet } from "react-native";
import { createOnShouldStartLoadWithRequest } from "react-native-webview/lib/WebViewShared";

import { AttachmentPdfViewer } from "@/features/attachments/components/AttachmentPdfViewer";
import { MAX_ATTACHMENT_BYTES } from "@/features/attachments/model/attachmentLimits";
import { ensureLocalAttachmentFile, invalidateCachedAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import { buildPdfPreviewHtml } from "@/features/attachments/model/pdfPreviewHtml";
import { darkTheme, lightTheme as mockLightTheme } from "@/lib/theme/colors";
import { reportFailure } from "@/lib/sentry";
import { readVendorLibraries } from "@/lib/vendorAssets";

// One object, as the provider keeps it: a new getter per render re-runs every effect.
const mockAccountSession = { account: "user-1:0", getToken: () => "tok" };
jest.mock("@/contexts/accountSession", () => ({
  useAccountSession: () => mockAccountSession,
}));
jest.mock("@/contexts/AuthContext", () => ({
  useAuthToken: () => "tok",
}));
jest.mock("@/features/attachments/model/attachmentUri", () => ({
  resolveAttachmentUri: ({ attachmentId, localUri }: { attachmentId?: string; localUri?: string }) => localUri ?? `https://api.test/attachments/${attachmentId}/file`,
}));
jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({
  ensureLocalAttachmentFile: jest.fn(),
  invalidateCachedAttachmentFile: jest.fn(),
}));
jest.mock("@/lib/vendorAssets", () => ({
  readVendorLibraries: jest.fn(async () => ({ pdf: "/*pdf.js*/", pdfWorker: "/*worker*/" })),
}));
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  EncodingType: { Base64: "base64" },
  getInfoAsync: jest.fn(),
  readAsStringAsync: jest.fn(async () => "QUJD"),
}));
jest.mock("@/lib/sentry", () => ({ ...jest.requireActual("@/lib/sentry"), reportFailure: jest.fn() }));
const mockTheme = { current: mockLightTheme };
jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => mockTheme.current,
}));
jest.mock("@/features/attachments/model/pdfPreviewHtml", () => {
  const actual = jest.requireActual<typeof import("@/features/attachments/model/pdfPreviewHtml")>(
    "@/features/attachments/model/pdfPreviewHtml",
  );
  return { ...actual, buildPdfPreviewHtml: jest.fn(actual.buildPdfPreviewHtml) };
});

const mockWebViewProps: Record<string, unknown>[] = [];
// Mounts, not renders: a view replaced after its process died is a new mount.
let mockWebViewMounts = 0;
/** The page each mount started with. */
const mockMountedPages: string[] = [];
jest.mock("@/lib/webView", () => {
  // One component, as the real module keeps it: a new one per render would remount every time.
  function MockWebView(props: Record<string, unknown>) {
    mockWebViewProps.push(props);
    const { useEffect: useMockEffect } = jest.requireActual<typeof import("react")>("react");
    useMockEffect(() => {
      mockWebViewMounts += 1;
      mockMountedPages.push(String((props.source as { html?: unknown } | undefined)?.html ?? ""));
    }, []);
    const { View: MockView } = jest.requireActual<typeof import("react-native")>("react-native");
    return <MockView testID="pdf-webview" />;
  }
  const preview = { mode: "rnc", Component: MockWebView };
  return { ...jest.requireActual("@/lib/webView"), getPreviewWebView: () => preview };
});

const lastProps = () => mockWebViewProps[mockWebViewProps.length - 1]!;

function viewer(visible: boolean) {
  return (
    <AttachmentPdfViewer visible={visible} onClose={jest.fn()} onShare={jest.fn()} attachmentId="doc" fileName="doc.pdf" />
  );
}

/** The page the WebView loads: it must be HTML handed over whole, never a file URL. */
async function shownPage(): Promise<{ html: string; props: Record<string, unknown> }> {
  const { findByTestId } = await render(viewer(true));
  await findByTestId("pdf-webview");
  const props = lastProps();
  const source = props.source as { html?: unknown; uri?: unknown };
  expect(source.uri).toBeUndefined();
  expect(typeof source.html).toBe("string");
  return { html: source.html as string, props };
}

beforeEach(() => {
  mockTheme.current = mockLightTheme;
  jest.mocked(buildPdfPreviewHtml).mockClear();
  mockWebViewProps.length = 0;
  mockWebViewMounts = 0;
  mockMountedPages.length = 0;
  jest.mocked(readAsStringAsync).mockClear().mockImplementation(async () => "QUJD");
  jest.mocked(getInfoAsync).mockReset().mockResolvedValue({
    exists: true, isDirectory: false, size: 3, uri: "file:///cache/att-1-2-doc.pdf", modificationTime: 0,
  });
  jest.mocked(ensureLocalAttachmentFile).mockReset().mockResolvedValue("file:///cache/att-1-2-doc.pdf");
});

it("reads the cached PDF in bounded chunks only when the viewer requests them", async () => {
  const { html, props } = await shownPage();
  expect(ensureLocalAttachmentFile).toHaveBeenCalledWith(expect.objectContaining({
    uri: "https://api.test/attachments/doc/file", fileName: "doc.pdf", signal: expect.any(AbortSignal),
  }));
  expect(readAsStringAsync).not.toHaveBeenCalled();
  const injectJavaScript = jest.fn();
  (props.ref as (view: unknown) => void)({ injectJavaScript });
  const ask = props.onMessage as (event: unknown) => Promise<void>;
  await ask({ nativeEvent: { data: "read:99999" } });
  expect(readAsStringAsync).not.toHaveBeenCalled();
  await ask({ nativeEvent: { data: "read:0" } });
  expect(readAsStringAsync).toHaveBeenCalledWith("file:///cache/att-1-2-doc.pdf", { encoding: "base64", position: 0, length: 3 });
  expect(injectJavaScript).toHaveBeenCalledWith(expect.stringContaining("QUJD"));
  expect(html).not.toContain("QUJD");
  expect(html).not.toContain("att-1-2-doc.pdf");
  // pdf.js rides in the page too, read from its vendored asset.
  expect(readVendorLibraries).toHaveBeenCalledWith(["pdf", "pdfWorker"]);
  expect(html).toContain("/*pdf.js*/");
});

// Review of #3191: a file larger than one chunk crosses the bridge a chunk at a time, each read
// capped, never the whole remaining file at once.
it("reads a PDF larger than one chunk a capped chunk at a time, the last one short", async () => {
  const chunk = 192 * 1024;
  const size = 2 * chunk + 1000;
  jest.mocked(getInfoAsync).mockResolvedValue({
    exists: true, isDirectory: false, size, uri: "file:///cache/att-1-2-doc.pdf", modificationTime: 0,
  });
  // Base64 of exactly the bytes asked for (zeros: "AAAA" for each three, then the padding).
  const zeros = (bytes: number) => "AAAA".repeat(Math.floor(bytes / 3)) + ["", "AA==", "AAA="][bytes % 3];
  jest.mocked(readAsStringAsync).mockImplementation(async (_path, options) => zeros(options?.length ?? 0));
  const { props } = await shownPage();
  const injectJavaScript = jest.fn();
  (props.ref as (view: unknown) => void)({ injectJavaScript });
  const ask = props.onMessage as (event: unknown) => Promise<void>;
  await ask({ nativeEvent: { data: "read:0" } });
  await ask({ nativeEvent: { data: "read:" + chunk } });
  await ask({ nativeEvent: { data: "read:" + 2 * chunk } });
  await ask({ nativeEvent: { data: "read:" + size } }); // Past the end: nothing left to read.
  const reads = jest.mocked(readAsStringAsync).mock.calls.map(([, options]) => [options?.position, options?.length]);
  expect(reads).toEqual([[0, chunk], [chunk, chunk], [2 * chunk, 1000]]);
  expect(injectJavaScript.mock.calls.map(([source]) => /receivePdf\((\d+),/.exec(source)?.[1]))
    .toEqual(["0", String(chunk), String(2 * chunk)]);
});

it("gives the PDF's page no file access on either platform", async () => {
  const { props } = await shownPage();
  // Android: off is react-native-webview's default; a file:// page would need it on.
  expect(props.allowFileAccess).not.toBe(true);
  expect(props.allowFileAccessFromFileURLs).toBeUndefined();
  expect(props.allowUniversalAccessFromFileURLs).toBeUndefined();
  // iOS: no read access to the cache directory, or to anything.
  expect(props.allowingReadAccessToURL).toBeUndefined();
  expect(props.injectedJavaScriptBeforeContentLoaded).toBeUndefined();
});

it("keeps the PDF's page in place: a navigation it starts loads nothing and opens nothing", async () => {
  const { props } = await shownPage();
  jest.mocked(Linking.openURL).mockClear();
  // What react-native-webview does with each navigation: a URL outside
  // originWhitelist goes to Linking.openURL, with no tap; the rest ask the guard.
  const loads: [boolean, string][] = [];
  const navigate = createOnShouldStartLoadWithRequest(
    (shouldStart, url) => loads.push([shouldStart, url]),
    props.originWhitelist as string[],
    props.onShouldStartLoadWithRequest as (request: unknown) => boolean,
  );
  const request = (url: string) =>
    ({ nativeEvent: { url, isTopFrame: true, navigationType: "other", lockIdentifier: 0 } }) as Parameters<typeof navigate>[0];

  // The page itself: iOS asks for the string-loaded document as about:blank.
  navigate(request("about:blank"));
  expect(loads).toEqual([[true, "about:blank"]]);

  const elsewhere = [
    "https://evil.example/steal",
    "http://localhost:8081/",
    "https://localhost/",
    "tel:5551234",
    "sms:5551234",
    "mailto:a@example.com",
    "raylem://chat/1",
    "intent://x#Intent;end",
    "file:///etc/hosts",
    "data:text/html,hi",
    "blob:null/1",
    "javascript:alert(1)",
    "some-app:open",
    "some-app:open",
  ];
  for (const url of elsewhere) navigate(request(url));
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(Linking.openURL).not.toHaveBeenCalled();
  expect(loads.slice(1)).toEqual(elsewhere.map((url) => [false, url]));
});

it("opens no second window: on Android it would load with no guard", async () => {
  const { props } = await shownPage();
  expect(props.setSupportMultipleWindows).toBe(false);
  expect(props.allowsLinkPreview).toBe(false);
});

it("loads its page under a policy that fetches nothing: no file, no network", async () => {
  const { html } = await shownPage();
  const csp = /<meta http-equiv="Content-Security-Policy" content="([^"]*)">/.exec(html)?.[1];
  expect(csp).toBeDefined();
  expect(csp).toContain("default-src 'none'");
  expect(csp).toContain("connect-src 'none'");
  expect(csp).not.toMatch(/file:|https?:|\*/);
  // The page script reads nothing either.
  expect(html).not.toMatch(/XMLHttpRequest|fetch\(/);
});

it("does not preview a file past the upload cap: the page would hold all of it", async () => {
  jest.mocked(getInfoAsync).mockResolvedValue({
    exists: true, isDirectory: false, size: MAX_ATTACHMENT_BYTES + 1, uri: "file:///cache/att-1-2-doc.pdf", modificationTime: 0,
  });
  const { findByText, queryByTestId } = await render(viewer(true));
  await findByText("chat.pdf_preview_failed");
  expect(queryByTestId("pdf-webview")).toBeNull();
  expect(readAsStringAsync).not.toHaveBeenCalled();
});

it("lets go of the PDF when the viewer closes: opened again, it waits for a new read", async () => {
  const view = await render(viewer(true));
  await view.findByTestId("pdf-webview");
  await view.rerender(viewer(false));
  expect(view.queryByTestId("pdf-webview")).toBeNull();
  jest.mocked(ensureLocalAttachmentFile).mockReturnValueOnce(new Promise(() => {}));
  await view.rerender(viewer(true));
  await waitFor(() => expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(2));
  // Nothing of the last opening is kept to show.
  expect(view.queryByTestId("pdf-webview")).toBeNull();
});

// Review of #3166, round 7: a download that lands as the viewer closes builds and keeps no page.
it("builds no page from a download that lands as the viewer closes", async () => {
  jest.mocked(ensureLocalAttachmentFile).mockImplementationOnce((options) => new Promise((resolve) => {
    (options.signal as AbortSignal).addEventListener("abort", () => resolve("file:///cache/att-1-2-doc.pdf"));
  }));
  const view = await render(viewer(true));
  await waitFor(() => expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(1));
  await view.rerender(viewer(false));
  await act(async () => {});
  expect(buildPdfPreviewHtml).not.toHaveBeenCalled();

  // Opened again, nothing of it shows while the new download is out.
  jest.mocked(ensureLocalAttachmentFile).mockReturnValueOnce(new Promise(() => {}));
  await view.rerender(viewer(true));
  await waitFor(() => expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(2));
  expect(view.queryByTestId("pdf-webview")).toBeNull();
  expect(buildPdfPreviewHtml).not.toHaveBeenCalled();
});

it("stops the download when the viewer closes", async () => {
  jest.mocked(ensureLocalAttachmentFile).mockReturnValueOnce(new Promise(() => {}));
  const view = await render(viewer(true));
  const signal = jest.mocked(ensureLocalAttachmentFile).mock.calls[0]![0].signal!;
  expect(signal.aborted).toBe(false);
  await view.rerender(viewer(false));
  expect(signal.aborted).toBe(true);
});

it("lays the pages out across the screen: nothing above the page shrinks it", async () => {
  const { findByTestId } = await render(viewer(true));
  // react-native-webview's container takes its width from its parent's alignItems;
  // centered, it shrank to its content and the page drew 0 wide.
  let node = (await findByTestId("pdf-webview")).parent;
  while (node) {
    const align = StyleSheet.flatten(node.props.style)?.alignItems;
    expect(align === undefined || align === "stretch").toBe(true);
    node = node.parent;
  }
});

it("replaces the page's view when the system ends its web process, and offers Retry after a second", async () => {
  const view = await render(viewer(true));
  await view.findByTestId("pdf-webview");
  const first = lastProps();
  // Android: the dead WebView "can't be used, and should be removed"; iOS leaves it blank.
  expect(typeof first.onRenderProcessGone).toBe("function");
  expect(typeof first.onContentProcessDidTerminate).toBe("function");
  expect(mockWebViewMounts).toBe(1);

  await act(async () => (first.onRenderProcessGone as () => void)());
  await view.findByTestId("pdf-webview");
  expect(mockWebViewMounts).toBe(2);

  await act(async () => (lastProps().onContentProcessDidTerminate as () => void)());
  expect(view.queryByTestId("pdf-webview")).toBeNull();
  await act(async () => fireEvent.press(view.getByTestId("preview-lost-retry")));
  await view.findByTestId("pdf-webview");
  expect(mockWebViewMounts).toBe(3);
});

it("opens again with no losses counted: the viewer stays mounted between files", async () => {
  const view = await render(viewer(true));
  await view.findByTestId("pdf-webview");
  await act(async () => (lastProps().onRenderProcessGone as () => void)());
  await view.findByTestId("pdf-webview");
  await act(async () => (lastProps().onRenderProcessGone as () => void)());
  expect(view.getByTestId("preview-lost")).toBeTruthy();

  await view.rerender(viewer(false));
  await view.rerender(viewer(true));
  await view.findByTestId("pdf-webview");
  expect(view.queryByTestId("preview-lost")).toBeNull();
});

it("retries an evicted picker copy using the saved attachment", async () => {
  jest.mocked(ensureLocalAttachmentFile).mockRejectedValueOnce(new Error("missing"));
  const onShare = jest.fn();
  const view = await render(<AttachmentPdfViewer visible onClose={jest.fn()} onShare={onShare}
    attachmentId="doc" localUri="file:///gone.pdf" fileName="doc.pdf" />);
  await fireEvent.press(await view.findByTestId("media-load-retry"));
  await view.findByTestId("pdf-webview");
  expect(jest.mocked(ensureLocalAttachmentFile).mock.calls.map(([request]) => request.uri))
    .toEqual(["file:///gone.pdf", "https://api.test/attachments/doc/file"]);
  await fireEvent.press(view.getByLabelText("chat.pdf_share_a11y"));
  expect(onShare).toHaveBeenCalledWith("https://api.test/attachments/doc/file");
});

it("shows download progress and retries a stalled transfer in place", async () => {
  let fail!: (error: Error) => void;
  jest.mocked(ensureLocalAttachmentFile).mockReturnValueOnce(new Promise((_, reject) => { fail = reject; }));
  const view = await render(viewer(true));
  // The percent's line is there, empty, before the first percent: the spinner does not jump.
  const line = view.getByTestId("pdf-percent-line");
  expect(StyleSheet.flatten(line.props.style)).toMatchObject({ minHeight: expect.any(Number) });
  expect(view.queryByText("chat.image_gen_percent")).toBeNull();
  const request = jest.mocked(ensureLocalAttachmentFile).mock.calls[0][0];
  await act(async () => request.onProgress?.(47));
  expect(view.getByTestId("pdf-percent-line")).toBe(line);
  // The percent is the locale's own ("47%", "47 %", "%47"); this test's t gives the key.
  expect(view.getByText("chat.image_gen_percent").props.accessibilityValue).toEqual({ min: 0, max: 100, now: 47 });
  await act(async () => { fail(new Error("timeout")); });
  await fireEvent.press(await view.findByTestId("media-load-retry"));
  // The copy on disk may be the unreadable one: Retry downloads fresh bytes.
  expect(invalidateCachedAttachmentFile).toHaveBeenCalledWith(request.uri);
  await view.findByTestId("pdf-webview");
  expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(2);
});

it("shows the localized password requirement instead of PDF.js internals", async () => {
  const view = await render(viewer(true));
  await view.findByTestId("pdf-webview");
  const props = lastProps();
  (props.ref as (view: unknown) => void)({ injectJavaScript: jest.fn() });
  await act(async () => {
    await (props.onMessage as (event: unknown) => Promise<void>)({ nativeEvent: { data: "password" } });
  });
  await view.findByText("chat.pdf_password_required");
});

it("rejects a truncated cache entry and never sends the short chunk", async () => {
  const view = await render(viewer(true));
  await view.findByTestId("pdf-webview");
  const props = lastProps();
  const injectJavaScript = jest.fn();
  (props.ref as (view: unknown) => void)({ injectJavaScript });
  jest.mocked(readAsStringAsync).mockResolvedValueOnce("QQ==");
  await act(async () => {
    await (props.onMessage as (event: unknown) => Promise<void>)({ nativeEvent: { data: "read:0" } });
  });
  expect(injectJavaScript).not.toHaveBeenCalled();
  await view.findByText("chat.pdf_preview_failed");
  expect(reportFailure).toHaveBeenCalledWith("pdf_preview", expect.any(Error));
});

it("passes the last valid page anchor to a replacement WebView", async () => {
  const { props } = await shownPage();
  const attach = props.ref as (view: unknown) => void;
  const ask = props.onMessage as (event: unknown) => Promise<void>;
  const send = (data: string) => ask({ nativeEvent: { data } });
  attach({ injectJavaScript: jest.fn() });
  await send("read:0");
  await send("page:29:750000");
  await send("page:1:invalid");
  attach(null);
  const injectJavaScript = jest.fn();
  attach({ injectJavaScript });
  await send("read:0");
  expect(injectJavaScript).toHaveBeenCalledWith(expect.stringContaining('{"page":29,"fraction":0.75}'));
});

// Perf audit 2026-12-20 and review of #3166: the page is built once per set of colours, and a
// theme change builds it again around the same cached file, downloading nothing again.
it("builds its page once, and once more in new colours, without downloading again", async () => {
  const view = await render(viewer(true));
  await view.findByTestId("pdf-webview");
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(1);
  await view.rerender(viewer(true));
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(1);
  expect(mockWebViewMounts).toBe(1);

  mockTheme.current = darkTheme;
  await view.rerender(viewer(true));
  await waitFor(() => expect(mockWebViewMounts).toBe(2));
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(2);
  expect(buildPdfPreviewHtml).toHaveBeenLastCalledWith(3, darkTheme, expect.anything());
  expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(1);
  expect(mockMountedPages[1]).toContain(darkTheme.bg);
  expect(mockMountedPages[1]).not.toContain(mockLightTheme.bg);
});

// Review of #3166: a colour change mid-download must not abort it and start again from the first byte.
it("goes on downloading through a theme change, and builds the page in the new colours", async () => {
  let finish!: (path: string) => void;
  let signal!: AbortSignal;
  jest.mocked(ensureLocalAttachmentFile).mockImplementationOnce((options) => {
    signal = options.signal as AbortSignal;
    return new Promise((resolve) => { finish = resolve; });
  });
  const view = await render(viewer(true));
  expect(view.getByTestId("pdf-loading")).toBeOnTheScreen();
  mockTheme.current = darkTheme;
  await view.rerender(viewer(true));
  expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(1);
  expect(signal.aborted).toBe(false);

  await act(async () => { finish("file:///cache/att-1-2-doc.pdf"); });
  await view.findByTestId("pdf-webview");
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(1);
  expect(buildPdfPreviewHtml).toHaveBeenLastCalledWith(3, darkTheme, expect.anything());
  expect(mockWebViewMounts).toBe(1);
});
