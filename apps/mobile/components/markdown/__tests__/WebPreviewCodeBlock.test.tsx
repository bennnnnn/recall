import { act, fireEvent, render } from "@testing-library/react-native";

import { WebPreviewCodeBlock } from "@/components/markdown/WebPreviewCodeBlock";
import { bundleHtmlPreview, type PreviewFile } from "@/lib/preview/htmlPreviewBundle";
import { HtmlPreviewFilesProvider } from "@/lib/preview/htmlPreviewFiles";
import { openHtmlInBrowser } from "@/lib/preview/openHtmlPreview";

jest.mock("@/lib/theme/colors", () => {
  const actual = jest.requireActual("@/lib/theme/colors");
  return { ...actual, useTheme: () => actual.lightTheme };
});
jest.mock("@/lib/codeTokenize", () => ({
  tokenize: (code: string) => [{ text: code, color: "#111111" }],
  resolveHighlightLang: (lang: string) => lang,
}));
jest.mock("@/lib/preview/htmlPreviewBundle", () => {
  const actual = jest.requireActual("@/lib/preview/htmlPreviewBundle");
  return { ...actual, bundleHtmlPreview: jest.fn(actual.bundleHtmlPreview) };
});
jest.mock("@/lib/preview/openHtmlPreview", () => ({ openHtmlInBrowser: jest.fn(async () => undefined) }));
jest.mock("@/components/markdown/HtmlPreviewModal", () => ({ HtmlPreviewModal: () => null }));
const mockError = jest.fn();
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => ({ error: mockError }) }));

const HTML = "<html><head></head><body><p>hi</p></body></html>";
const css = (content: string): PreviewFile[] => [
  { kind: "html", name: "index.html", content: HTML },
  { kind: "css", name: "styles.css", content },
];

function block(files: PreviewFile[]) {
  return (
    <HtmlPreviewFilesProvider files={files}>
      <WebPreviewCodeBlock code={HTML} />
    </HtmlPreviewFilesProvider>
  );
}

beforeEach(() => {
  jest.clearAllMocks();
});

describe("WebPreviewCodeBlock", () => {
  it("bundles nothing while its sibling files stream and nobody opens it", async () => {
    const view = await render(block(css("body{}")));
    await view.rerender(block(css("body{color:red}")));
    await act(async () => {
      await Promise.resolve();
    });
    expect(bundleHtmlPreview).not.toHaveBeenCalled();
  });

  it("bundles the current siblings when the page opens in the browser", async () => {
    const view = await render(block(css("body{color:red}")));
    await fireEvent.press(view.getByLabelText("preview.open_in_browser"));
    expect(openHtmlInBrowser).toHaveBeenCalledWith(expect.stringContaining("body{color:red}"), "preview.share_title");
  });

  // A page nothing could open ended in silence: the result was thrown away.
  it("says so when nothing could open the page", async () => {
    jest.mocked(openHtmlInBrowser).mockRejectedValueOnce(new Error("no browser"));
    const view = await render(block(css("body{}")));
    await fireEvent.press(view.getByLabelText("preview.open_in_browser"));
    await act(async () => { await Promise.resolve(); });
    expect(mockError).toHaveBeenCalledWith("preview.open_failed");
  });
});
