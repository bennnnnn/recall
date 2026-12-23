import { ApiRequestError } from "@/lib/api/client";
import {
  AttachmentError,
  attachmentErrorMessage,
  documentStatusLabel,
  profilePhotoFailureMessage,
  presignFailure,
  type AttachmentFailure,
} from "@/features/attachments/model/attachmentErrors";
import en from "@/lib/i18n/en.json";

jest.mock("@/lib/config", () => ({ getApiUrl: () => "http://test.local" }));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => 0,
  requireTokenSession: jest.fn(),
  SessionChangedError: class extends Error {},
  getRefreshToken: jest.fn(),
  setTokenPair: jest.fn(),
}));

const refused = (status: number, detail: unknown) => new ApiRequestError(status, JSON.stringify({ detail }));
const translate = (key: string, options?: Record<string, unknown>) =>
  `${key}${options?.limit ? `:${String(options.limit)}` : ""}`;

describe("presignFailure", () => {
  it.each<[ApiRequestError, AttachmentFailure]>([
    [refused(400, { code: "unsupported_type", message: "Unsupported content type" }), "unsupported_type"],
    [refused(400, { code: "invalid_size", message: "Invalid file size" }), "too_large"],
    [refused(422, [{ loc: ["body", "size_bytes"], msg: "Input should be less than or equal to 10485760" }]), "too_large"],
    [refused(429, { code: "daily_limit", message: "Reworded limit." }), "daily_limit"],
    // A plan whose uploads follow its messages, with none left today.
    [refused(429, { code: "quota_exceeded", message: "Reworded quota." }), "messages_used"],
    [refused(429, { code: "rate_limited", message: "Reworded busy." }), "rate_limited"],
    [refused(409, { code: "storage_full", message: "Reworded full." }), "storage_full"],
    [refused(400, "Unsupported content type"), "upload_failed"],
    // Recall or its storage down: the app's usual unavailable line, not "Could not upload".
    [refused(503, { code: "unavailable", message: "Attachment storage is temporarily unavailable." }), "unavailable"],
    [new ApiRequestError(502, "Bad Gateway"), "unavailable"],
    // Uploads switched off, or no storage behind them: no outage, so no "try again in a moment",
    // and never "check your connection" (it was a failed upload's line).
    [refused(503, { code: "attachments_off", message: "Attachments are disabled" }), "attachments_off"],
    [refused(422, [{ loc: ["body", "filename"], msg: "String should have at most 255 characters" }]), "upload_failed"],
    [new ApiRequestError(500, "Internal Server Error"), "upload_failed"],
  ])("names the API's refusal %#", (error, reason) => {
    expect(presignFailure(error)).toMatchObject({ name: "AttachmentError", reason });
  });

  it("passes a session change or a network failure through", () => {
    const offline = new TypeError("Network request failed");
    expect(presignFailure(offline)).toBe(offline);
  });
});

describe("attachmentErrorMessage", () => {
  it.each<[unknown, string]>([
    [new AttachmentError("too_large"), "chat.attach_too_large:10"],
    [new AttachmentError("too_large", 64 * 1024 * 1024), "chat.attach_too_large:64"],
    [new AttachmentError("unsupported_type"), "chat.attach_unsupported_type:10"],
    [new AttachmentError("messages_used"), "chat.quota_exceeded_free:10"],
    [new AttachmentError("unavailable"), "common.service_unavailable:10"],
    [new AttachmentError("attachments_off"), "chat.attach_off:10"],
    [new Error("{\"detail\":\"Invalid file size\"}"), "chat.attach_failed"],
    ["not an error", "chat.attach_failed"],
    // Offline at the presign: no answer from Recall, said as everywhere else.
    [new TypeError("Network request failed"), "common.unreachable"],
  ])("maps %p to a message key, never raw text", (error, message) => {
    expect(attachmentErrorMessage(error, translate)).toBe(message);
  });

  it("has an English message for every reason", () => {
    const reasons: AttachmentFailure[] = [
      "too_large", "unsupported_type", "unreadable", "changed", "upload_failed", "daily_limit", "storage_full",
      "messages_used", "rate_limited", "unavailable",
    ];
    const keys = reasons.map((reason) => attachmentErrorMessage(new AttachmentError(reason), (key) => key));
    for (const key of keys) expect(en).toHaveProperty([key]);
    expect(en["chat.attach_too_large"]).toContain("{{limit}}");
  });

  it("says a full Library on Free offers more room, the chat and the profile photo alike", () => {
    // Review of #2845: the profile photo said the paid line while the chat offered the upgrade.
    const full = new AttachmentError("storage_full");
    const key = (key: string) => key;
    expect(attachmentErrorMessage(full, key, { isPaid: false })).toBe("chat.attach_storage_full_free");
    expect(profilePhotoFailureMessage(full, key, { isPaid: false })).toBe("chat.attach_storage_full_free");
    expect(profilePhotoFailureMessage(full, key, { isPaid: true })).toBe("chat.attach_storage_full");
    expect(attachmentErrorMessage(full, key)).toBe("chat.attach_storage_full");
  });
});

it("shows incomplete page counts even when searchable chunks exist", () => {
  const partial = { partial: true, indexed: true, failed: false, totalPages: 12, pagesRead: 8 };
  const t = jest.fn(translate);
  expect(documentStatusLabel(partial, "PDF", t)).toBe("chat.file_partial_pages");
  expect(t).toHaveBeenCalledWith("chat.file_partial_pages", { read: 8, total: 12 });
  expect(documentStatusLabel({ ...partial, pagesRead: 12 }, "PDF", t)).toBe("chat.file_partial");
  // A one-page scan cut off at its token budget: its text is read, no page counted (review of
  // #3191). Never "Read 0 of 1 pages".
  expect(documentStatusLabel({ ...partial, pagesRead: 0, totalPages: 1 }, "PDF", t)).toBe("chat.file_partial");
});
