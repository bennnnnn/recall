import { act, fireEvent, render } from "@testing-library/react-native";

import { resetShareGuard } from "@/lib/share/file";
import { ChatMessagePdf } from "@/features/attachments/components/ChatMessagePdf";
import { downloadChatAttachment } from "@/features/attachments/model/downloadChatAttachment";
import { serverUnreachableError } from "@/lib/api/deadline";
import { registerConnectionCheck } from "@/lib/network/connectionLine";
import { SharingUnavailableError } from "@/lib/share/unavailable";
import { lightTheme as mockLightTheme } from "@/lib/theme/colors";
import { alertDialog } from "@/ui/overlay/dialogs";

jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "tok" }));
jest.mock("@/features/attachments/hooks/useAttachmentIndexed", () => ({
  useAttachmentIndexed: () => ({ indexed: true, failed: false }),
}));
jest.mock("@/features/attachments/model/attachmentUri", () => ({
  resolveAttachmentUri: ({ attachmentId }: { attachmentId?: string }) => `https://api.test/attachments/${attachmentId}/file`,
}));
jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({
  downloadChatAttachment: jest.fn(),
}));
let mockShare: (() => Promise<void>) | null = null;
let mockClose: (() => void) | null = null;
let mockSharing: boolean | undefined;
jest.mock("@/features/attachments/components/AttachmentPdfViewer", () => ({
  AttachmentPdfViewer: ({ onShare, onClose, sharing }: { onShare: () => Promise<void>; onClose: () => void; sharing?: boolean }) => {
    mockShare = onShare;
    mockClose = onClose;
    mockSharing = sharing;
    return null;
  },
}));
jest.mock("@/ui/overlay/dialogs", () => ({ alertDialog: jest.fn() }));
const mockWarning = jest.fn();
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => ({ warning: mockWarning }) }));
jest.mock("@/ui/icons/Icon", () => ({ Icon: "Icon" }));
jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => mockLightTheme,
}));
const mockWebViewProps: Record<string, unknown>[] = [];
jest.mock("@/lib/webView", () => ({
  getPreviewWebView: () => ({
    mode: "rnc",
    Component: (props: Record<string, unknown>) => {
      mockWebViewProps.push(props);
      const { View: MockView } = jest.requireActual<typeof import("react-native")>("react-native");
      return <MockView testID="pdf-webview" />;
    },
  }),
}));

// A sent PDF showed its card, then a second bubble with page 1 drawn: the same file twice,
// read as another message (2026-11-07). The card alone names it and opens the viewer.
it("draws the file's card and no page picture under it", async () => {
  const { getByText, queryByTestId } = await render(
    <ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />,
  );
  expect(getByText("lease-notes.pdf")).toBeOnTheScreen();
  expect(queryByTestId("pdf-webview", { includeHiddenElements: true })).toBeNull();
  expect(mockWebViewProps).toHaveLength(0);
});

it("gives a screen reader one way in: the named card", async () => {
  const { getAllByRole } = await render(<ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />);
  expect(getAllByRole("button").map((button) => button.props.accessibilityLabel)).toEqual([
    "chat.pdf_open_a11y",
  ]);
});

// The viewer's Share showed the failure's English as it came, in every language.
it.each([
  ["no answer", serverUnreachableError(), "common.unreachable"],
  ["no connection", new TypeError("Network request failed"), "common.unreachable"],
  ["a file the phone could not open", new Error("Could not open this attachment."), "chat.pdf_export_failed"],
  ["a build that cannot share files", new SharingUnavailableError(), "common.share_needs_update"],
])("words a share that failed with %s in the phone's language", async (_label, failure, key) => {
  jest.mocked(downloadChatAttachment).mockRejectedValueOnce(failure);
  await render(<ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />);
  await act(async () => { await mockShare?.(); });
  expect(alertDialog).toHaveBeenLastCalledWith({ title: "common.download_failed", message: key });
});

// The Library's Share said an offline phone was offline; this card's said it couldn't reach
// Raylem. One file's Share words one failure the same way in both places.
it("says a share that got no answer on an offline phone is offline, as the Library does", async () => {
  const unregister = registerConnectionCheck(async () => "no_internet");
  try {
    jest.mocked(downloadChatAttachment).mockRejectedValueOnce(new TypeError("Network request failed"));
    await render(<ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />);
    await act(async () => { await mockShare?.(); });
    expect(alertDialog).toHaveBeenLastCalledWith({
      title: "common.download_failed",
      message: "common.offline_try_again",
    });
  } finally {
    unregister();
  }
});

// A second tap on Share while the PDF downloaded reached Android's share module while the
// first was still open, which refused it, and the viewer said the export failed.
it("tries no second Share while the first is downloading, says so, and spins until it is done", async () => {
  let finish: () => void = () => {};
  jest.mocked(alertDialog).mockClear();
  jest.mocked(downloadChatAttachment).mockClear();
  jest.mocked(downloadChatAttachment).mockImplementationOnce(() => new Promise<void>((resolve) => { finish = resolve; }));
  await render(<ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />);
  let first: Promise<void> | undefined;
  await act(async () => { first = mockShare?.(); });
  expect(mockSharing).toBe(true);
  await act(async () => { await mockShare?.(); });
  expect(downloadChatAttachment).toHaveBeenCalledTimes(1);
  expect(mockWarning).toHaveBeenCalledWith("common.share_in_progress");
  await act(async () => { finish(); await first; });
  expect(mockSharing).toBe(false);
  expect(alertDialog).not.toHaveBeenCalled();
});

it("stops spinning once the share sheet opens, and still tries no second Share while it is up", async () => {
  let opens: (() => void) | undefined;
  let close: () => void = () => {};
  mockWarning.mockClear();
  jest.mocked(downloadChatAttachment).mockReset().mockImplementationOnce(({ onSheet }) => {
    opens = onSheet;
    return new Promise<void>((resolve) => { close = resolve; });
  });
  await render(<ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />);
  let first: Promise<void> | undefined;
  await act(async () => { first = mockShare?.(); });
  expect(mockSharing).toBe(true);
  await act(async () => opens?.());
  expect(mockSharing).toBe(false);
  await act(async () => { await mockShare?.(); });
  expect(downloadChatAttachment).toHaveBeenCalledTimes(1);
  expect(mockWarning).toHaveBeenCalledWith("common.share_in_progress");
  await act(async () => { close(); await first; });
});

// Review of #3145: the failure is worded after the connection check, which takes seconds;
// a later share that worked, or a card no longer on screen, got the first one's alert over it.
it("drops a failed share's alert once a later share began, or the card left the screen", async () => {
  let found!: (status: "no_internet") => void;
  const unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
  try {
    jest.mocked(alertDialog).mockClear();
    jest.mocked(downloadChatAttachment).mockReset();
    jest.mocked(downloadChatAttachment)
      .mockRejectedValueOnce(new TypeError("Network request failed"))
      .mockResolvedValueOnce(undefined as never);
    const ui = await render(<ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />);
    let first!: Promise<void> | undefined;
    // The first share failed and its button is free: only its words wait on the check.
    await act(async () => { first = mockShare?.(); });
    expect(mockSharing).toBe(false);
    await act(async () => { await mockShare?.(); });
    expect(downloadChatAttachment).toHaveBeenCalledTimes(2);
    await act(async () => { found("no_internet"); await first; });
    expect(alertDialog).not.toHaveBeenCalled();

    jest.mocked(downloadChatAttachment).mockRejectedValueOnce(new TypeError("Network request failed"));
    await act(async () => { first = mockShare?.(); });
    expect(downloadChatAttachment).toHaveBeenCalledTimes(3);
    await ui.unmount();
    await act(async () => { found("no_internet"); await first; });
    expect(alertDialog).not.toHaveBeenCalled();
  } finally {
    unregister();
  }
});

it("stops every share still running when the viewer closes, one the guard gave up on included", async () => {
  jest.useFakeTimers();
  const warn = jest.spyOn(console, "warn").mockImplementation(() => {});
  try {
    const signals: (AbortSignal | undefined)[] = [];
    jest.mocked(downloadChatAttachment).mockReset().mockImplementation(({ signal }) => {
      signals.push(signal);
      return new Promise(() => {});
    });
    const ui = await render(<ChatMessagePdf attachmentId="doc" fileName="lease-notes.pdf" />);
    await fireEvent.press(ui.getByRole("button"));
    await act(async () => { void mockShare?.(); });
    await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
    await act(async () => { void mockShare?.(); });
    expect(signals.map((signal) => signal?.aborted)).toEqual([false, false]);
    await act(async () => mockClose?.());
    expect(signals.map((signal) => signal?.aborted)).toEqual([true, true]);
  } finally {
    resetShareGuard();
    warn.mockRestore();
    jest.useRealTimers();
  }
});
