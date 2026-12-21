import { ensureLocalAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import { pendingFromLibraryItem } from "@/features/attachments/model/pendingFromLibraryItem";

let mockGeneration = 0;
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockGeneration,
  requireTokenSession: jest.fn(),
  SessionChangedError: class extends Error { constructor() { super("Session changed"); } },
}));

jest.mock("expo-file-system", () => ({
  File: jest.fn().mockImplementation(() => ({ text: async () => "Dear Sam,\n\nthe pasted   words" })),
}));

jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({
  ensureLocalAttachmentFile: jest.fn(),
}));

jest.mock("@/features/attachments/model/attachmentUri", () => ({
  resolveAttachmentUri: ({ attachmentId }: { attachmentId: string }) =>
    `http://api.test/attachments/${attachmentId}/file`,
}));

beforeEach(() => {
  mockGeneration = 0;
  jest.mocked(ensureLocalAttachmentFile).mockReset().mockImplementation(async ({ fileName }) => `file:///cache/${fileName}`);
});

describe("pendingFromLibraryItem", () => {
  it("carries a Library paste as a paste, so the phone and the API agree on its words", async () => {
    const item = { id: "p1", content_type: "text/plain", original_filename: "pasted-text.txt", download_url: "/attachments/p1/file" };
    const pasted = await pendingFromLibraryItem({ ...item, pasted: true }, "tok");
    expect(pasted.pasted).toEqual({ chars: 29, preview: "Dear Sam, the pasted words" });
    const picked = await pendingFromLibraryItem(item, "tok");
    expect(picked.pasted).toBeUndefined();
  });

  it("downloads images and skips re-upload via existingAttachmentId", async () => {
    const pending = await pendingFromLibraryItem(
      {
        id: "img-1",
        content_type: "image/png",
        original_filename: "cat.png",
        download_url: "/attachments/img-1/file",
      },
      "tok",
    );

    expect(ensureLocalAttachmentFile).toHaveBeenCalled();
    expect(pending).toMatchObject({
      kind: "image",
      fileName: "cat.png",
      existingAttachmentId: "img-1",
    });
  });

  it("attaches a document by server id without downloading", async () => {
    const pending = await pendingFromLibraryItem(
      {
        id: "doc-1",
        content_type: "application/pdf",
        original_filename: "notes.pdf",
        download_url: "/attachments/doc-1/file",
      },
      "tok",
    );

    expect(ensureLocalAttachmentFile).not.toHaveBeenCalled();
    expect(pending).toMatchObject({
      kind: "file",
      fileName: "notes.pdf",
      existingAttachmentId: "doc-1",
      localUri: "http://api.test/attachments/doc-1/file",
    });
  });
});


it.each(["image/jpeg", "text/plain"])("does not return a previous account's Library selection after downloading %s", async (contentType) => {
  jest.mocked(ensureLocalAttachmentFile).mockImplementationOnce(async () => {
    mockGeneration++;
    return "file:///old-account.jpg";
  });
  await expect(pendingFromLibraryItem({
    id: "old-image", pasted: contentType === "text/plain", content_type: contentType, original_filename: "image.jpg", download_url: "/attachments/old-image/file",
  }, "old-token")).rejects.toThrow("Session changed");
});


it("surfaces a failed download when a paste needs its text", async () => {
  jest.mocked(ensureLocalAttachmentFile).mockRejectedValueOnce(new Error("Download offline"));
  await expect(pendingFromLibraryItem({
    id: "doc-1", content_type: "text/plain", pasted: true, original_filename: "notes.txt", download_url: "/attachments/doc-1/file",
  }, "tok")).rejects.toThrow("Download offline");
});
