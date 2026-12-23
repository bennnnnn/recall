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
import { stashFailedSendDraft } from "@/features/chat/model/composerThreadDraft";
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
  release: jest.fn(),
  isOutgoing: (id: string) => id !== "confirmed",
  restored: [] as { key: string; id: string; text: string; dispatched: boolean }[],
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
  mockComposer.restored = [];
});

it("gives a deleted chat's unsent messages to New chat's composer, text and file, and drops them from the chat", async () => {
  const { turn, step } = harness({ gone: [rejected("A long message", picked)], other: [rejected("Keep me")] });
  await renderHook(() => useUnsentOfDeletedChats(turn, step));

  await act(async () => {
    emitAppEvent("chatsDeleted", { chatIds: ["gone"] });
    await Promise.resolve();
  });

  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "A long message", true);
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
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "First\n\nSecond\n\nThird", true);
  expect(takeQueuedComposerAttachment("new")).toBe(a2);
  expect(mockDiscard.mock.calls.map(([uri]) => uri).sort()).toEqual(["file://a1.jpg", "file://b1.jpg"]);
});

// Review of #3190: a send still being checked (a dropped connection's follow, one handed to its
// pending reply, one restored after a restart) was lost when another read found the chat gone:
// only what waited under Retry went back.
it("gives back what the deleted chat still checks, and its restored sends, with its Retry queue", async () => {
  const sending = (text: string, id: string, sentAt: number) =>
    ({ ...rejected(text, null, sentAt), clientMessageId: id, options: { composerDraft: { text, attachment: null }, offlineId: id } });
  const { turn, step } = harness({ gone: [rejected("Refused", null, 1)] });
  turn.current = {
    ...turn.current,
    following: sending("Followed", "f", 3),
    checking: new Map([["c", sending("Checked", "c", 2)]]),
  };
  mockComposer.restored = [
    { key: "gone", id: "confirmed", text: "Already sent", dispatched: true },
    { key: "gone", id: "r", text: "Restored", dispatched: true },
    { key: "other", id: "kept", text: "Elsewhere", dispatched: true },
  ];
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", expect.stringContaining("Refused\n\nChecked\n\nFollowed"), true);
  expect(mockComposer.stashFailedDraftForThread.mock.calls[0][1]).toContain("Restored");
  expect(mockComposer.stashFailedDraftForThread.mock.calls[0][1]).not.toContain("Elsewhere");
  expect(mockComposer.stashFailedDraftForThread.mock.calls[0][1]).not.toContain("Already sent");
  expect(turn.current.following).toBeNull();
  expect(turn.current.checking.size).toBe(0);
  expect(mockComposer.release.mock.calls.map(([id]) => id).sort()).toEqual(["c", "f", "r"]);
});

// Review of #3190: a send still out (or still connecting) when its chat was deleted was stopped by
// the forced navigation, and its words were lost or went back to the deleted chat.
it.each([["sent", true], ["still connecting", false]])("gives back a send %s when its chat is deleted", async (_name, dispatched) => {
  const { turn, step } = harness({});
  const live = { ...rejected("Still out", null, 1), clientMessageId: "l", dispatched, options: { composerDraft: { text: "Still out", attachment: null } } };
  turn.current = { ...turn.current, pending: live };
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "Still out", true);
  expect(turn.current.pending?.takenBack).toBe("page");
});

// The file of a followed or checked send goes to New chat with its words, its copy kept.
it("gives a followed or checked send's file back with its words, keeping its local copy", async () => {
  const followedFile = { ...picked, localUri: "file://followed.jpg" };
  const checkedFile = { ...picked, localUri: "file://checked.jpg" };
  const sending = (text: string, id: string, sentAt: number, attachment: PendingAttachment) =>
    ({ ...rejected(text, attachment, sentAt), clientMessageId: id, options: { composerDraft: { text, attachment }, offlineId: id } });
  const { turn, step } = harness({});
  turn.current = {
    ...turn.current,
    following: sending("Followed", "f", 2, followedFile),
    checking: new Map([["c", sending("Checked", "c", 1, checkedFile)]]),
  };
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "Checked\n\nFollowed", true);
  expect(takeQueuedComposerAttachment("new")).toBe(followedFile);
  expect(mockDiscard.mock.calls.map(([uri]) => uri)).toEqual(["file://checked.jpg"]);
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
  expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "First\n\nSecond", true);
});

it("joins a deleted chat's restored send to the draft already in New chat", async () => {
  const drafts = new Map([["new", "A fresh idea"]]);
  mockComposer.stashFailedDraftForThread.mockImplementationOnce((key, text, join) =>
    stashFailedSendDraft(drafts, key, text, join));
  mockComposer.restored = [{ id: "waiting", key: "gone", text: "Question", dispatched: true }];
  const { turn, step } = harness({});
  await renderHook(() => useUnsentOfDeletedChats(turn, step));
  await act(async () => { emitAppEvent("chatsDeleted", { chatIds: ["gone"] }); });
  expect(drafts.get("new")).toBe("Question\n\nA fresh idea");
  expect(mockComposer.release).toHaveBeenCalledWith("waiting", true);
});
