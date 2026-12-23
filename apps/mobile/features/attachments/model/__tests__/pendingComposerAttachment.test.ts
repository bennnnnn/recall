import { getSessionGeneration } from "@/lib/auth/session";
import { discardLocalCopy } from "@/features/attachments/model/localAttachmentFile";
import {
  queueComposerAttachment,
  resetComposerAttachmentQueueForTest,
  subscribeComposerAttachmentQueue,
  takeQueuedComposerAttachment,
} from "@/features/attachments/model/pendingComposerAttachment";
jest.mock("@/features/attachments/model/localAttachmentFile", () => ({ discardLocalCopy: jest.fn() }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: jest.fn(() => 0) }));
beforeEach(() => {
  (getSessionGeneration as jest.Mock).mockReturnValue(0);
  jest.mocked(discardLocalCopy).mockClear();
});
/** The cleanup loads the file module lazily: let that import settle. */
const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("pendingComposerAttachment", () => {
  afterEach(() => {
    resetComposerAttachmentQueueForTest();
  });

  it("hands the pick to a subscriber and clears after take", () => {
    const pending = {
      localUri: "file://a.jpg",
      contentType: "image/jpeg",
      fileName: "a.jpg",
      kind: "image" as const,
      existingAttachmentId: "att-1",
    };
    const listener = jest.fn();
    const stop = subscribeComposerAttachmentQueue(listener);
    queueComposerAttachment(pending);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(takeQueuedComposerAttachment()).toEqual(pending);
    expect(takeQueuedComposerAttachment()).toBeNull();
    stop();
  });
});

it("does not consume an attachment intended for a different composer", () => {
  const pending = { localUri: "file://a.pdf", contentType: "application/pdf", fileName: "a.pdf", kind: "file" as const };
  queueComposerAttachment(pending, "chat-a");
  expect(takeQueuedComposerAttachment("chat-b")).toBeNull();
  expect(takeQueuedComposerAttachment("chat-a")).toEqual(pending);
});

it("discards an unconsumed attachment when the account session changes", async () => {
  queueComposerAttachment({ localUri: "file://private.pdf", contentType: "application/pdf", fileName: "private.pdf", kind: "file" });
  (getSessionGeneration as jest.Mock).mockReturnValue(1);
  expect(takeQueuedComposerAttachment()).toBeNull();
  // The private copy goes with the session it was made in.
  await settled();
  expect(discardLocalCopy).toHaveBeenCalledWith("file://private.pdf");
});

// Review of #3191: a second pick replaced the first, whose private copy stayed on the phone.
it("deletes a replaced pick's copy, and never the one queued again", async () => {
  const first = { localUri: "file://first.pdf", contentType: "application/pdf", fileName: "first.pdf", kind: "file" as const };
  const second = { localUri: "file://second.pdf", contentType: "application/pdf", fileName: "second.pdf", kind: "file" as const };
  queueComposerAttachment(first);
  queueComposerAttachment(first);
  await settled();
  expect(discardLocalCopy).not.toHaveBeenCalled();
  queueComposerAttachment(second);
  await settled();
  expect(discardLocalCopy).toHaveBeenCalledWith("file://first.pdf");
  expect(discardLocalCopy).toHaveBeenCalledTimes(1);
  expect(takeQueuedComposerAttachment()).toEqual(second);
});
