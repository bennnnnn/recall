const mockRequest = jest.fn();
jest.mock("@/lib/api/client", () => ({
  request: (...args: unknown[]) => mockRequest(...args),
  requestRaw: jest.fn(),
}));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => 0,
  requireTokenSession: jest.fn(),
  SessionChangedError: class extends Error {},
}));
jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({
  removeCachedAttachmentFiles: async () => {},
}));

import { attachmentsApi, libraryChangedAt } from "@/features/attachments/api";

/**
 * Settings' storage line reads again at once after a change to what Library holds
 * (`useLibraryStorage`); the writes that change it stamp the moment once the server took them.
 */
describe("library changes", () => {
  beforeEach(() => mockRequest.mockReset());

  it.each([
    ["an upload's presign", () => attachmentsApi.presignAttachment("t", { content_type: "image/png", size_bytes: 1 })],
    ["an upload's confirm", () => attachmentsApi.confirmAttachment("t", "a1")],
    ["a delete", () => attachmentsApi.deleteAttachment("t", "a1")],
  ])("are stamped after %s, and not after one the server refused", async (_name, write) => {
    mockRequest.mockRejectedValueOnce(new Error("refused"));
    const before = libraryChangedAt();
    await expect(write()).rejects.toThrow("refused");
    expect(libraryChangedAt()).toBe(before);
    mockRequest.mockResolvedValueOnce({});
    await write();
    expect(libraryChangedAt()).toBeGreaterThan(before);
  });
});
