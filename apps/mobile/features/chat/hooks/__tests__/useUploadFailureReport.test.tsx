import { act, renderHook } from "@testing-library/react-native";

import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { useUploadFailureReport } from "@/features/chat/hooks/useUploadFailureReport";
import { registerConnectionCheck } from "@/lib/network/connectionLine";

const mockFeedback = { error: jest.fn() };
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));

function setup(isPaid: boolean) {
  const onChatError = jest.fn();
  const openUpgrade = jest.fn();
  const view = renderHook(() => useUploadFailureReport({ isPaid, onChatError, openUpgrade }));
  return { view, onChatError, openUpgrade };
}

beforeEach(() => jest.clearAllMocks());

// Free whose count here was stale (messages used on another device): it was a toast, with Send
// still on, no Upgrade and the plan never read again.
it.each([false, true])("says a presign refused for the day's messages as the chat's quota refusal (paid %s)", async (isPaid) => {
  const { view, onChatError } = setup(isPaid);
  const report = (await view).result.current;
  report(new AttachmentError("messages_used"));
  expect(onChatError).toHaveBeenCalledWith("", "quota_exceeded");
  expect(mockFeedback.error).not.toHaveBeenCalled();
});

it("offers the plans beside deleting files when Free's Library is full", async () => {
  const { view, openUpgrade } = setup(false);
  (await view).result.current(new AttachmentError("storage_full"));
  expect(mockFeedback.error).toHaveBeenCalledWith("chat.attach_storage_full_free", {
    action: { label: "chat.quota_nudge_cta", onPress: expect.any(Function) },
  });
  const { onPress } = mockFeedback.error.mock.calls[0][1].action;
  await act(async () => { onPress(); });
  expect(openUpgrade).toHaveBeenCalledWith("other");
});

it("says a full Library on a paid plan with no upgrade to offer", async () => {
  const { view } = setup(true);
  (await view).result.current(new AttachmentError("storage_full"));
  expect(mockFeedback.error).toHaveBeenCalledTimes(1);
  expect(mockFeedback.error.mock.calls[0][0]).toMatch(/^chat\.attach_storage_full\b(?!_free)/);
  expect(mockFeedback.error.mock.calls[0][1]).toBeUndefined();
});

it("says uploads switched off as unavailable, never as a connection problem", async () => {
  const { view, onChatError } = setup(false);
  (await view).result.current(new AttachmentError("attachments_off"));
  expect(mockFeedback.error.mock.calls[0][0]).toMatch(/^chat\.attach_off\b/);
  expect(onChatError).not.toHaveBeenCalled();
});

// The owner, 2026-12-07: a lost connection is never a popup; the chat's offline card says it.
it.each([
  ["down", "no_internet", 0],
  ["up", "online", 1],
] as const)("with the connection %s (%s), an upload that got no answer is said %i time(s)", async (_, found, said) => {
  const release = registerConnectionCheck(() => Promise.resolve(found));
  try {
    const { view } = setup(false);
    const report = (await view).result.current;
    // No answer at all, a gateway's 502–504 at the presign, a transfer that stalled.
    for (const error of [new TypeError("Network request failed"), new AttachmentError("unavailable"), new AttachmentError("upload_failed")]) {
      await act(async () => {
        report(error);
        await Promise.resolve();
      });
    }
    expect(mockFeedback.error).toHaveBeenCalledTimes(said * 3);
  } finally {
    release();
  }
});
