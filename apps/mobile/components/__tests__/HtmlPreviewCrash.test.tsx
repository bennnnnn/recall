import { render } from "@testing-library/react-native";

import { HtmlPreviewModal } from "@/components/markdown/HtmlPreviewModal";
import { reportBoundaryError } from "@/lib/sentry";

// A Run tab whose WebView throws while it renders: the crash stays in the preview.
jest.mock("@/lib/webView", () => {
  const actual = jest.requireActual("@/lib/webView");
  const CrashingWebView = () => {
    throw new Error("webview boom");
  };
  return { ...actual, getPreviewWebView: () => ({ Component: CrashingWebView, mode: "rnc" }) };
});
jest.mock("@/lib/sentry", () => ({ reportBoundaryError: jest.fn() }));
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  writeAsStringAsync: jest.fn(),
  EncodingType: { UTF8: "utf8" },
}));
jest.mock("expo-web-browser", () => ({ openBrowserAsync: jest.fn() }));

describe("HtmlPreviewModal crash", () => {
  const warn = jest.spyOn(console, "warn").mockImplementation(() => undefined);
  const error = jest.spyOn(console, "error").mockImplementation(() => undefined);

  afterAll(() => {
    warn.mockRestore();
    error.mockRestore();
  });

  it("shows the render-failed note and reports the crash as the HTML preview's", async () => {
    const { getByText } = await render(<HtmlPreviewModal visible html="<p>Plain paragraph</p>" onClose={() => {}} />);
    expect(getByText("preview.render_failed")).toBeOnTheScreen();
    expect(reportBoundaryError).toHaveBeenCalledTimes(1);
    expect(jest.mocked(reportBoundaryError).mock.calls[0][0]).toBe("html_preview");
    expect(jest.mocked(reportBoundaryError).mock.calls[0][1].message).toBe("webview boom");
  });
});
