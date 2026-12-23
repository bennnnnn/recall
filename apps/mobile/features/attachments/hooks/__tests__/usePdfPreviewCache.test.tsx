import { act, renderHook, waitFor } from "@testing-library/react-native";

import { usePdfPreview } from "@/features/attachments/hooks/usePdfPreview";
import { resetLocalAttachmentFileCache } from "@/features/attachments/model/downloadChatAttachment";
import { downloadAttachmentFile } from "@/features/attachments/model/fetchAttachmentBytes";
import { lightTheme as mockLightTheme } from "@/lib/theme/colors";

const mockAccount = { account: "one", getToken: () => "token" };
jest.mock("@/contexts/accountSession", () => ({ useAccountSession: () => mockAccount }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1, requireTokenSession: jest.fn() }));
jest.mock("@/lib/vendorAssets", () => ({ readVendorLibraries: async () => ({ pdf: "pdf", pdfWorker: "worker" }) }));
jest.mock("@/lib/theme/colors", () => ({ ...jest.requireActual("@/lib/theme/colors"), useTheme: () => mockLightTheme }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("expo-media-library", () => ({}));
jest.mock("expo-crypto", () => ({ randomUUID: () => "uuid" }));
jest.mock("@/features/attachments/model/attachmentFileStore", () => ({
  attachmentFilePath: async () => "file:///doc.pdf",
  partialFilePath: () => "file:///doc.part",
  sweepAttachmentFiles: async () => undefined,
}));

// Only native I/O is simulated. The hook, shared download cache and bridge run together.
let mockSize = 0;
jest.mock("expo-file-system/legacy", () => ({
  EncodingType: { Base64: "base64" },
  getInfoAsync: async () => ({ exists: mockSize > 0, size: mockSize }),
  readAsStringAsync: async () => "QQ==",
  deleteAsync: async () => undefined,
  moveAsync: async () => { mockSize = 3; },
}));
jest.mock("@/features/attachments/model/fetchAttachmentBytes", () => ({
  downloadAttachmentFile: jest.fn(async () => undefined),
}));

it.each(["read:0", "failed", "password"])("reopens after %s with fresh bytes only for damaged copies", async (data) => {
  resetLocalAttachmentFileCache();
  mockSize = 0;
  jest.mocked(downloadAttachmentFile).mockClear();
  const hook = await renderHook(({ enabled }: { enabled: boolean }) =>
    usePdfPreview({ uri: "https://api.test/doc", fileName: "doc.pdf", enabled }), { initialProps: { enabled: true } });
  await waitFor(() => expect(hook.result.current.status).toBe("ready"));
  const ready = hook.result.current;
  if (ready.status !== "ready") throw new Error("PDF unavailable");
  const { ref, onMessage } = ready.webViewProps as unknown as {
    ref: (view: object) => void;
    onMessage: (event: { nativeEvent: { data: string } }) => Promise<void>;
  };
  ref({ injectJavaScript: jest.fn() });
  if (data === "read:0") mockSize = 1;
  await act(async () => onMessage({ nativeEvent: { data } }));
  expect(hook.result.current.status).toBe(data === "password" ? "password" : "failed");
  await hook.rerender({ enabled: false });
  await hook.rerender({ enabled: true });
  await waitFor(() => expect(hook.result.current.status).toBe("ready"));
  expect(downloadAttachmentFile).toHaveBeenCalledTimes(data === "password" ? 1 : 2);
  expect(mockSize).toBe(3);
});
