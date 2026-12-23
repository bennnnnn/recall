import { act, renderHook } from "@testing-library/react-native";
import { pendingFromLibraryItem } from "@/features/attachments/model/pendingFromLibraryItem";
import { resetLocalAttachmentFileCache } from "@/features/attachments/model/downloadChatAttachment";
import { initialChatTurnState } from "@/features/chat/model/chatTurnCore";
import { useSendAttachment } from "@/features/chat/hooks/useSendAttachment";
import { useChatTurnActions } from "@/features/chat/hooks/useChatTurnActions";

// Back the native file operations with a real temporary directory. Age every
// shared download past the sweep threshold before the composer can copy it.
const mockFs = jest.requireActual<{
  mkdtempSync(prefix: string): string;
  readdirSync(path: string): string[];
  readFileSync(path: string, encoding: string): string;
  writeFileSync(path: string, text: string): void;
  copyFileSync(from: string, to: string): void;
  renameSync(from: string, to: string): void;
  existsSync(path: string): boolean;
  rmSync(path: string, opts: { force: boolean; recursive?: boolean }): void;
}>("node:fs");
const mockRoot = mockFs.mkdtempSync(jest.requireActual<{ tmpdir(): string }>("node:os").tmpdir() + "/draft-") + "/";
const mockPath = (uri: string) => mockRoot + uri.slice(uri.lastIndexOf("/") + 1);
const mockContents = "Private Library notes";
let mockSource: string;
/** How far the clock moved past the download: its copy, a week on, is a sweep's to evict. */
let mockClockOffset = 0;
const realNow = Date.now;
jest.spyOn(Date, "now").mockImplementation(() => realNow() + mockClockOffset);
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  getInfoAsync: async (uri: string) => ({
    exists: mockFs.existsSync(mockPath(uri)), isDirectory: false, size: 21, modificationTime: 1,
  }),
  readDirectoryAsync: async () => mockFs.readdirSync(mockRoot),
  deleteAsync: async (uri: string) => mockFs.rmSync(mockPath(uri), { force: true }),
  moveAsync: async ({ from, to }: { from: string; to: string }) => mockFs.renameSync(mockPath(from), mockPath(to)),
}));
jest.mock("expo-file-system", () => ({
  Paths: { cache: { uri: "file:///cache/" } },
  Directory: class { create() {} },
  File: class {
    uri: string;
    constructor(source: string, name?: string) { this.uri = name ? "file:///cache/" + name : source; }
    get exists() { return mockFs.existsSync(mockPath(this.uri)); }
    delete() { mockFs.rmSync(mockPath(this.uri), { force: true }); }
    async text() { return mockFs.readFileSync(mockPath(this.uri), "utf8"); }
    async copy(dest: { uri: string }) {
      mockSource = mockPath(this.uri);
      mockClockOffset = 8 * 24 * 60 * 60_000;
      await new Promise((resolve) => setTimeout(resolve, 0));
      mockFs.copyFileSync(mockSource, mockPath(dest.uri));
    }
  },
}));
jest.mock("@/features/attachments/model/fetchAttachmentBytes", () => ({
  downloadAttachmentFile: async (_uri: string, dest: string) => mockFs.writeFileSync(mockPath(dest), mockContents),
}));
jest.mock("expo-crypto", () => ({
  randomUUID: () => "abcdef01", CryptoDigestAlgorithm: { SHA256: "sha256" }, digestStringAsync: async () => "a".repeat(64),
}));
jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.test" }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1, requireTokenSession: jest.fn() }));
jest.mock("@/lib/accountFiles", () => ({ OPENED_FILE_DIRECTORY: "opened" }));
jest.mock("@/lib/api", () => ({ api: {} }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/share/file", () => ({}));
jest.mock("expo-media-library", () => ({}));
jest.mock("expo-document-picker", () => ({}));
jest.mock("expo-image-picker", () => ({}));
jest.mock("@/features/attachments/api", () => ({}));
jest.mock("@/features/attachments/model/attachmentPrep", () => ({}));
jest.mock("@/features/attachments/model/uploadTransfer", () => ({}));
jest.mock("@/features/attachments/model/confirmUpload", () => ({}));
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({ useComposerDraftApiOptional: () => null }));

afterAll(() => mockFs.rmSync(mockRoot, { recursive: true, force: true }));
afterEach(() => {
  resetLocalAttachmentFileCache();
  mockClockOffset = 0;
});

it.each(["dismiss", "sign out"])("keeps a rejected Library paste after eviction until %s", async (action) => {
  const attachment = await pendingFromLibraryItem({
    id: "notes", original_filename: "notes.txt", content_type: "text/plain", pasted: true,
    download_url: "/attachments/notes/file",
  }, "token");
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(mockFs.existsSync(mockSource)).toBe(false);
  const turn = initialChatTurnState("chat", 1);
  turn.rejected = new Map([["chat", [{
    reason: "attachment_rejected", content: "Q", options: { composerDraft: { text: "Q", attachment } },
    messageId: null, retryingRejected: false, dispatched: true,
  }]]]);
  const hook = await renderHook(() => ({
    composer: useSendAttachment("token"),
    actions: useChatTurnActions({
      token: "token", chatId: "chat", turn: { current: turn }, step: jest.fn(), messagesRef: { current: [] },
      isCurrentView: () => true, onUnreachable: jest.fn(),
      transport: { connect: jest.fn(), currentSocket: jest.fn(), sendViaSse: jest.fn(), regenerateViaSse: jest.fn() },
    }),
  }));
  await act(async () => {
    expect(hook.result.current.actions.restoreRejectedAttachmentDraft((draft) => {
      hook.result.current.composer.setPendingAttachment(draft.attachment);
      return true;
    })).toBe(true);
  });
  const restored = hook.result.current.composer.pendingAttachment!;
  expect(restored.existingAttachmentId).toBeUndefined();
  const copy = mockPath(restored.localUri);
  expect(mockFs.readFileSync(copy, "utf8")).toBe(mockContents);
  await act(async () => {
    const { composer } = hook.result.current;
    if (action === "dismiss") composer.replacePendingAttachment(null);
    else composer.resetAttachmentDrafts();
  });
  expect(mockFs.existsSync(copy)).toBe(false);
});
