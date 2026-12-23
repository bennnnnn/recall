// Review of #2621: a message typed into a chat deleted on the laptop was refused (not found),
// kept under Retry on that chat, and lost once the screen moved to New chat.
import { act, renderHook } from "@testing-library/react-native";

import { useUnsentOfDeletedChats } from "@/features/chat/hooks/useUnsentOfDeletedChats";
import { headRejectedSend, initialChatTurnState, type ChatTurnEvent, type ChatTurnState } from "@/features/chat/model/chatTurnCore";
import { reduceChatTurn } from "@/features/chat/model/chatTurnState";
import type { RejectedSend } from "@/features/chat/model/sendLogic";
import {
  resetComposerAttachmentQueueForTest,
  takeQueuedComposerAttachment,
} from "@/features/attachments/model/pendingComposerAttachment";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import { emitAppEvent } from "@/lib/appEvents";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
const mockDiscard = jest.fn();
jest.mock("@/features/attachments/model/localAttachmentFile", () => ({
  discardLocalCopy: (uri: string) => mockDiscard(uri),
}));
/** The composer's thread on screen: a chat ("other") or New chat ("new"). */
let mockThread = "other";
const mockComposer = {
  stashFailedDraftForThread: jest.fn(),
  getThreadKey: () => mockThread,
  inputRef: { current: "" },
  setInput: jest.fn((text: string) => { mockComposer.inputRef.current = text; }),
};
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({
  useComposerDraftApiOptional: () => mockComposer,
}));

const picked = { localUri: "file://photo.jpg", fileName: "photo.jpg", kind: "image", contentType: "image/jpeg" } as PendingAttachment;

function rejected(text: string, attachment: PendingAttachment | null = null, sentAt?: number): RejectedSend {
  return {
    sentAt,
    content: text,
    options: { composerDraft: { text, attachment } },
    messageId: `local-${text}`,
    retryingRejected: false,
    dispatched: true,
    reason: "send_rejected",
  } as RejectedSend;
}

function harness(rejectedByChat: Record<string, RejectedSend[]>) {
  const turn: { current: ChatTurnState } = { current: initialChatTurnState("gone", 1) };
  turn.current = { ...turn.current, rejected: new Map(Object.entries(rejectedByChat)) };
  const step = jest.fn((event: ChatTurnEvent) => {
    turn.current = reduceChatTurn(turn.current, event, 0).state;
  });
  return { turn, step };
}

beforeEach(() => {
  jest.clearAllMocks();
  resetComposerAttachmentQueueForTest();
  mockThread = "other";
  mockComposer.inputRef.current = "";
});

it.each(["connecting", "dispatched", "accepted"])("returns an early send exactly once on deletion (%s)", async (phase) => {
  const accepted = phase === "accepted";
  const { turn, step } = harness({});
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  step({ type: "send", content: "question", clientMessageId: "request",
    options: { composerDraft: { text: "draft", attachment: picked } } });
  if (phase !== "connecting") step({ type: "send_dispatched" });
  if (accepted) step({ type: "frame", payload: { type: "start" } });
  await act(async () => {
    emitAppEvent("chatsDeleted", { chatIds: ["other"] });
    expect(mockComposer.stashFailedDraftForThread).not.toHaveBeenCalled();
    emitAppEvent("chatsDeleted", { chatIds: ["gone"] });
    emitAppEvent("chatsDeleted", { chatIds: ["gone"] });
  });
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledTimes(accepted ? 0 : 1);
  if (!accepted) expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "draft");
  expect(takeQueuedComposerAttachment("new")).toEqual(accepted ? null : picked);
});

it("gives a deleted chat's unsent messages to New chat's composer, text and file, and drops them from the chat", async () => {
  const { turn, step } = harness({ gone: [rejected("A long message", picked)], other: [rejected("Keep me")] });
  await renderHook(() => useUnsentOfDeletedChats(turn, step));

  await act(async () => {
    emitAppEvent("chatsDeleted", { chatIds: ["gone"] });
    await Promise.resolve();
  });

  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "A long message");
  expect(takeQueuedComposerAttachment("new")).toBe(picked);
  expect(turn.current.rejected.get("gone") ?? []).toEqual([]);
  expect(headRejectedSend({ ...turn.current, chatId: "other" })?.content).toBe("Keep me");
});

// Review of #2834: a give-back per chat found New chat's one slot taken by the first, and the
// second chat's text was lost; the second file replaced the first, which was never discarded.
// Round 2: a chat's turns keep the place its first refusal took, so A's newest file (a2) came
// before B's older one; they go back in the order they were sent.
it("gives back the unsent messages of every chat deleted at once as one draft, the newest file kept", async () => {
  const a1 = { ...picked, localUri: "file://a1.jpg" };
  const b1 = { ...picked, localUri: "file://b1.jpg" };
  const a2 = { ...picked, localUri: "file://a2.jpg" };
  const { turn, step } = harness({
    gone: [rejected("First", a1, 1), rejected("Third", a2, 3)],
    other: [rejected("Second", b1, 2)],
  });
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => {
    emitAppEvent("chatsDeleted", { chatIds: "all" });
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  expect(turn.current.rejected.size).toBe(0);
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledTimes(1);
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "First\n\nSecond\n\nThird");
  expect(takeQueuedComposerAttachment("new")).toBe(a2);
  expect(mockDiscard.mock.calls.map(([uri]) => uri).sort()).toEqual(["file://a1.jpg", "file://b1.jpg"]);
});

it("does nothing for a deleted chat with nothing unsent", async () => {
  const { turn, step } = harness({});
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(step).not.toHaveBeenCalled();
  expect(mockComposer.stashFailedDraftForThread).not.toHaveBeenCalled();
});

// Review of #2621, round 2: with New chat already open, a stash to the thread on screen is
// skipped, and the text was lost; and a slot takes one text, so a second refused send was lost.
it("puts the text straight into the open New chat composer, after any text there", async () => {
  mockThread = "new";
  const { turn, step } = harness({ gone: [rejected("A long message")] });
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(mockComposer.inputRef.current).toBe("A long message");
  expect(mockComposer.stashFailedDraftForThread).not.toHaveBeenCalled();

  mockComposer.inputRef.current = "Something new";
  const second = harness({ gone: [rejected("Another one")] });
  await renderHook(() => useUnsentOfDeletedChats(second.turn, second.step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(mockComposer.inputRef.current).toBe("Something new\n\nAnother one");
});

it("gives back every refused send as one draft, a blank line between them", async () => {
  const { turn, step } = harness({ gone: [rejected("First"), rejected("Second")] });
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledTimes(1);
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "First\n\nSecond");
});
