import { render } from "@testing-library/react-native";

import { AttachmentPdfViewer } from "@/features/attachments/components/AttachmentPdfViewer";
import { usePdfPreview } from "@/features/attachments/hooks/usePdfPreview";

// The sheet keeps drawing its content while it slides away, as a native modal does.
jest.mock("@/ui/overlay/FullScreenModal", () => ({
  FullScreenModal: ({ children }: { children: React.ReactNode }) => children,
}));
jest.mock("@/features/attachments/hooks/usePdfPreview", () => ({ usePdfPreview: jest.fn() }));
jest.mock("@/features/attachments/model/attachmentUri", () => ({
  ...jest.requireActual("@/features/attachments/model/attachmentUri"),
  resolveAttachmentUri: () => "https://api.test/attachments/doc/file",
}));
jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({ invalidateCachedAttachmentFile: jest.fn() }));
jest.mock("@/lib/webView", () => {
  const { View: MockView } = jest.requireActual<typeof import("react-native")>("react-native");
  const preview = { mode: "rnc", Component: () => <MockView testID="pdf-webview" /> };
  return { ...jest.requireActual("@/lib/webView"), getPreviewWebView: () => preview };
});

function viewer(visible: boolean) {
  return <AttachmentPdfViewer visible={visible} onClose={jest.fn()} onShare={jest.fn()} attachmentId="doc" fileName="doc.pdf" />;
}

// Review of #3191: closing turns the preview idle in the same render; the sliding sheet showed
// "Couldn't preview this PDF" and a Retry button on its way out.
it("shows no failure and no Retry while the closed viewer slides away", async () => {
  jest.mocked(usePdfPreview).mockReturnValue({ status: "idle" });
  const view = await render(viewer(false));
  expect(view.queryByText("chat.pdf_preview_failed")).toBeNull();
  expect(view.queryByTestId("media-load-retry")).toBeNull();
});

it("still says the preview failed when an open viewer has no file to show", async () => {
  jest.mocked(usePdfPreview).mockReturnValue({ status: "idle" });
  const view = await render(viewer(true));
  expect(view.getByText("chat.pdf_preview_failed")).toBeOnTheScreen();
});
