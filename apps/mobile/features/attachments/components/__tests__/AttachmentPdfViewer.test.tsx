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
  ensureLocalAttachmentFile: jest.fn(), invalidateCachedAttachmentFile: jest.fn(),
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
  jest.mocked(readAsStringAsync).mockClear();
  jest.mocked(getInfoAsync).mockReset().mockResolvedValue({
    exists: true, isDirectory: false, size: 3, uri: "file:///cache/att-1-2-doc.pdf", modificationTime: 0,
  });
  jest.mocked(ensureLocalAttachmentFile).mockReset().mockResolvedValue("file:///cache/att-1-2-doc.pdf");
});

it("carries the cached PDF inline in its page, every page", async () => {
  const { html } = await shownPage();
  expect(ensureLocalAttachmentFile).toHaveBeenCalledWith(expect.objectContaining({
    uri: "https://api.test/attachments/doc/file", fileName: "doc.pdf", signal: expect.any(AbortSignal),
  }));
  // The bytes come from the cached file, read here, not by the page.
  expect(readAsStringAsync).toHaveBeenCalledWith("file:///cache/att-1-2-doc.pdf", { encoding: "base64" });
  expect(html).toContain('<script type="application/pdf" id="pdf-data">QUJD</script>');
  expect(html).toContain("lazyPages(pdf, first)");
  expect(html).not.toContain("att-1-2-doc.pdf");
  // pdf.js rides in the page too, read from its vendored asset.
  expect(readVendorLibraries).toHaveBeenCalledWith(["pdf", "pdfWorker"]);
  expect(html).toContain("/*pdf.js*/");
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
  jest.mocked(readAsStringAsync).mockReturnValueOnce(new Promise(() => {}));
  await view.rerender(viewer(true));
  await waitFor(() => expect(readAsStringAsync).toHaveBeenCalledTimes(2));
  // Nothing of the last opening is kept to show.
  expect(view.queryByTestId("pdf-webview")).toBeNull();
});

// Review of #3166, round 7: a read that lands after the viewer closed builds and keeps no page.
// It lands as the close aborts the download, before the page's own step has re-run.
it("builds no page from a read that lands as the viewer closes", async () => {
  let signal!: AbortSignal;
  jest.mocked(ensureLocalAttachmentFile).mockImplementationOnce(async (options) => {
    signal = options.signal as AbortSignal;
    return "file:///cache/att-1-2-doc.pdf";
  });
  jest.mocked(readAsStringAsync).mockImplementationOnce(() => new Promise((resolve) => {
    signal.addEventListener("abort", () => resolve("QUJD"));
  }));
  const view = await render(viewer(true));
  await waitFor(() => expect(readAsStringAsync).toHaveBeenCalledTimes(1));
  await view.rerender(viewer(false));
  await act(async () => {});
  expect(buildPdfPreviewHtml).not.toHaveBeenCalled();

  // Opened again, nothing of it shows while the new read is out.
  jest.mocked(readAsStringAsync).mockReturnValueOnce(new Promise(() => {}));
  await view.rerender(viewer(true));
  await waitFor(() => expect(readAsStringAsync).toHaveBeenCalledTimes(2));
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

it("retries a PDF whose cached bytes fail inside the page parser", async () => {
  const view = await render(<AttachmentPdfViewer visible onClose={jest.fn()} onShare={jest.fn()}
    attachmentId="doc" localUri="file:///corrupt.pdf" fileName="doc.pdf" />);
  await view.findByTestId("pdf-webview");
  const fail = lastProps().onMessage as (event: unknown) => void;
  await act(async () => { fail({ nativeEvent: { data: "failed" } }); });
  await fireEvent.press(await view.findByTestId("media-load-retry"));
  await view.findByTestId("pdf-webview");
  expect(jest.mocked(ensureLocalAttachmentFile).mock.calls.map(([request]) => request.uri))
    .toEqual(["file:///corrupt.pdf", "https://api.test/attachments/doc/file"]);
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
  expect(invalidateCachedAttachmentFile).toHaveBeenCalledWith(request.uri);
  await view.findByTestId("pdf-webview");
  expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(2);
});

// Perf audit 2026-12-20: the page holds the whole PDF as base64. The hook kept a second copy
// beside it, to rebuild the page; it now builds the page once and keeps only that, so a
// theme change reads the cached file again instead.
it("builds its page once, and keeps no copy of the PDF beside it", async () => {
  const view = await render(viewer(true));
  await view.findByTestId("pdf-webview");
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(1);
  await view.rerender(viewer(true));
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(1);
  expect(readAsStringAsync).toHaveBeenCalledTimes(1);
  expect(mockWebViewMounts).toBe(1);

  // Review of #3166: a theme change rebuilds the page once, the shown page staying on screen
  // (no spinner) until the new one mounts in its place: one more mount, not two. The file read
  // is held open, so the old page is seen while the new one is built.
  let finishRead!: (base64: string) => void;
  jest.mocked(readAsStringAsync).mockImplementationOnce(() => new Promise((resolve) => { finishRead = resolve; }));
  mockTheme.current = darkTheme;
  await view.rerender(viewer(true));
  await waitFor(() => expect(readAsStringAsync).toHaveBeenCalledTimes(2));
  expect(view.getByTestId("pdf-webview")).toBeOnTheScreen();
  expect(view.queryByTestId("pdf-loading")).toBeNull();
  expect(mockWebViewMounts).toBe(1);
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(1);
  await act(async () => { finishRead("QUJD"); });
  await waitFor(() => expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(2));
  // With no copy kept, the new page is built from the file, read again; nothing is downloaded.
  expect(readAsStringAsync).toHaveBeenCalledTimes(2);
  expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(1);
  expect(buildPdfPreviewHtml).toHaveBeenLastCalledWith("QUJD", darkTheme, expect.anything());
  await waitFor(() => expect(mockWebViewMounts).toBe(2));
  // The one new mount starts on the dark page: the light one never remounts under the new key.
  expect(mockMountedPages[1]).toContain(darkTheme.bg);
  expect(mockMountedPages[1]).not.toContain(mockLightTheme.bg);
});

// Review of #3166: the theme was a dependency of the download, so a colour change mid-way
// aborted it and started it again from the first byte.
it("goes on downloading through a theme change, and builds the page in the new colours", async () => {
  let finish!: (path: string) => void;
  let signal!: AbortSignal;
  jest.mocked(ensureLocalAttachmentFile).mockImplementationOnce((options) => {
    signal = options.signal as AbortSignal;
    return new Promise((resolve) => { finish = resolve; });
  });
  const view = await render(viewer(true));
  mockTheme.current = darkTheme;
  await view.rerender(viewer(true));
  expect(ensureLocalAttachmentFile).toHaveBeenCalledTimes(1);
  expect(signal.aborted).toBe(false);

  await act(async () => { finish("file:///cache/att-1-2-doc.pdf"); });
  await view.findByTestId("pdf-webview");
  expect(buildPdfPreviewHtml).toHaveBeenCalledTimes(1);
  expect(buildPdfPreviewHtml).toHaveBeenLastCalledWith("QUJD", darkTheme, expect.anything());
  expect(mockWebViewMounts).toBe(1);
});

// Review of #3166: the page is built from the cached file in its own step; a file that can't
// be read back says so, and is reported.
it("says the preview failed, and reports it, when the cached file can't be read", async () => {
  const unreadable = new Error("file gone");
  jest.mocked(readAsStringAsync).mockRejectedValueOnce(unreadable);
  const { findByText, queryByTestId } = await render(viewer(true));
  await findByText("chat.pdf_preview_failed");
  expect(queryByTestId("pdf-webview")).toBeNull();
  expect(reportFailure).toHaveBeenCalledWith("pdf_preview", unreadable);
});
