import { act, renderHook } from "@testing-library/react-native";

import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { useUploadFailureReport } from "@/features/chat/hooks/useUploadFailureReport";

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
