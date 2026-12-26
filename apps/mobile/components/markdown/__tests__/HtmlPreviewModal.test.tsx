import { act, fireEvent, render } from "@testing-library/react-native";

import { HtmlPreviewModal } from "@/components/markdown/HtmlPreviewModal";
import { shareLocalFile } from "@/lib/share/file";
import { SharingUnavailableError } from "@/lib/share/unavailable";
import { alertDialog } from "@/ui/overlay/dialogs";

// Same guard pattern as MermaidBlock.test.tsx —
// without either WebView backend linked, the Run tab must fall back to the
// static renderer.
jest.mock("react-native-webview", () => {
  throw new Error("react-native-webview native module is not linked (test)");
});
jest.mock("@expo/dom-webview", () => {
  throw new Error("@expo/dom-webview native module is not linked (test)");
});

// openHtmlPreview.ts (Share action) pulls in expo-file-system, which wraps a
// native module this plain jest-preset environment doesn't stub.
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  writeAsStringAsync: jest.fn(),
  makeDirectoryAsync: jest.fn(async () => undefined),
  readDirectoryAsync: jest.fn(async () => []),
  deleteAsync: jest.fn(async () => undefined),
  EncodingType: { UTF8: "utf8" },
}));

// expo-web-browser is a native module this plain jest-preset environment doesn't stub.
jest.mock("expo-web-browser", () => ({
  openBrowserAsync: jest.fn(),
}));
jest.mock("@/lib/share/file", () => ({ ...jest.requireActual("@/lib/share/file"), shareLocalFile: jest.fn() }));
jest.mock("@/ui/overlay/dialogs", () => ({ alertDialog: jest.fn() }));

// A settings-style demo page: a decorative gear icon sits in static markup,
// but the actual content only exists inside the <script> that populates
// #app — the same shape a model emits for a "live" JS-driven page.
const SCRIPT_DRIVEN_HTML = `<!DOCTYPE html>
<html>
<head><style>.fab{position:fixed;top:16px;right:16px}</style></head>
<body>
  <div class="fab">⚙️</div>
  <div id="app"></div>
  <script>document.getElementById('app').innerHTML = '<h1>Hello</h1><p>Real content</p>';</script>
</body>
</html>`;

describe("HtmlPreviewModal static fallback (no dev-build WebView linked)", () => {
  it("shows the live-preview hint instead of the lone decorative icon left after stripping <script>/<style>", async () => {
    // RTL v14 made render() async (it now drives an async act() internally).
    const { getByText, queryByText } = await render(
      <HtmlPreviewModal visible html={SCRIPT_DRIVEN_HTML} onClose={() => {}} />,
    );

    expect(getByText(/needs a live browser preview/i)).toBeOnTheScreen();
    // The real content only ever existed inside the stripped <script> — it must not leak through,
    // and the page must not silently render as just the icon with everything else missing.
    expect(queryByText("Hello")).toBeNull();
  });

  it("still renders markup that has real static content", async () => {
    const { getByText } = await render(
      <HtmlPreviewModal visible html="<p>Plain paragraph</p>" onClose={() => {}} />,
    );

    expect(getByText("Plain paragraph")).toBeOnTheScreen();
  });
});

// Share sent Android the file's path as text, under an English title, and its failure was dropped.
describe("HtmlPreviewModal Share", () => {
  beforeEach(() => jest.clearAllMocks());

  it("shares the page as a file under a translated title, once while the sheet is open", async () => {
    let close: () => void = () => {};
    jest.mocked(shareLocalFile).mockImplementationOnce(() => new Promise<void>((resolve) => { close = resolve; }));
    const view = await render(<HtmlPreviewModal visible html="<p>Plain paragraph</p>" onClose={() => {}} />);
    await fireEvent.press(view.getByLabelText("common.share"));
    await act(async () => { await Promise.resolve(); });
    await fireEvent.press(view.getByLabelText("common.share"));
    expect(shareLocalFile).toHaveBeenCalledTimes(1);
    expect(shareLocalFile).toHaveBeenCalledWith(expect.stringMatching(/\.html$/), {
      title: "preview.share_title",
      mimeType: "text/html",
      onSheet: expect.any(Function),
    });
    expect(view.getByLabelText("common.share").props.accessibilityState).toMatchObject({ busy: true });
    await act(async () => jest.mocked(shareLocalFile).mock.calls[0][1].onSheet?.());
    expect(view.getByLabelText("common.share").props.accessibilityState).toMatchObject({ busy: false });
    await act(async () => close());
    expect(view.getByLabelText("common.share").props.accessibilityState).toMatchObject({ busy: false });
  });

  // A second tap was dropped with no word, so nothing seemed to happen.
  it("says a share is already running when Share is tapped again", async () => {
    let close: () => void = () => {};
    jest.mocked(shareLocalFile).mockImplementationOnce(() => new Promise<void>((resolve) => { close = resolve; }));
    const view = await render(<HtmlPreviewModal visible html="<p>Plain paragraph</p>" onClose={() => {}} />);
    await fireEvent.press(view.getByLabelText("common.share"));
    await act(async () => { await Promise.resolve(); });
    await fireEvent.press(view.getByLabelText("common.share"));
    expect(await view.findByText("common.share_in_progress")).toBeOnTheScreen();
    expect(alertDialog).not.toHaveBeenCalled();
    await act(async () => close());
  });

  it.each([
    ["a build that cannot share files", new SharingUnavailableError(), "common.share_needs_update"],
    ["any other failure", new Error("boom"), "common.share_failed"],
  ])("says when the share failed: %s", async (_case, failure, key) => {
    jest.mocked(shareLocalFile).mockRejectedValueOnce(failure);
    const view = await render(<HtmlPreviewModal visible html="<p>Plain paragraph</p>" onClose={() => {}} />);
    await fireEvent.press(view.getByLabelText("common.share"));
    await act(async () => { await Promise.resolve(); });
    expect(alertDialog).toHaveBeenCalledWith({ title: key });
  });
});
