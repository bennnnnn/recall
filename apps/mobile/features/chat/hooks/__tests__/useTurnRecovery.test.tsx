import { useDroppedTurnReconcile } from "@/features/chat/hooks/useDroppedTurnReconcile";
import { act, renderHook } from "@testing-library/react-native";
import { useDeliveryNotice, useTurnRecovery } from "@/features/chat/hooks/useTurnRecovery";
import type { ChatTurnEvent } from "@/features/chat/model/chatTurnCore";
import type { RejectedSend } from "@/features/chat/model/sendLogic";
import { ApiRequestError } from "@/lib/api/errorBody";
import type { Message } from "@/lib/api";
import { recoveryPaused } from "@/lib/network/recovery";
import { forgetSettledRestore } from "@/features/chat/model/turnStatusRead";

jest.mock("@/features/chat/model/pageReads", () => ({ noteChatPageRead: jest.fn() }));
const mockGone = jest.fn((_chat: string, error: unknown) => error instanceof Error && "status" in error && error.status === 404);
jest.mock("@/features/chat/model/chatGone", () => ({ forgetChatIfGone: (chat: string, error: unknown) => mockGone(chat, error) }));
const mockRead = jest.fn();
const mockRelease = jest.fn();
// A new session object each test: what a session keeps (cooldowns, settled restores) is its own.
let mockAccount = { account: "one", getToken: () => "token" };
const mockDrafts = { release: mockRelease, restored: [{ key: "chat", id: "original", text: "Q", dispatched: true }] };
jest.mock("@/lib/api", () => ({ api: { turnStatus: (...args: unknown[]) => mockRead(...args) } }));
jest.mock("@/contexts/accountSession", () => ({ useAccountSession: () => mockAccount }));
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({ useComposerDraftApiOptional: () => mockDrafts }));

const step = jest.fn<void, [ChatTurnEvent]>();
const options = { step, isCurrentView: () => true, messages: [], chatId: "chat" };
beforeEach(() => {
  mockAccount = { account: "one", getToken: () => "token" };
  jest.useFakeTimers();
  jest.clearAllMocks();
  mockRead.mockReset();
});
afterEach(() => {
  recoveryPaused.set(false);
  jest.useRealTimers();
});

it("keeps processing with no rows, then installs only the named pair", async () => {
  const messages = ["user", "assistant"].map((role, i) => ({
    role, id: "0190a000-0000-7000-8000-00000000000" + i, client_message_id: "original",
    content: i ? "A" : "Q", created_at: "t", model: null,
  }));
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockResolvedValueOnce({ state: "completed", messages });
  const hook = await renderHook(() => useTurnRecovery(options));
  expect(hook.result.current.status).toBe("chat.delivery_processing");
  expect(step).not.toHaveBeenCalled();
  expect(mockRelease).not.toHaveBeenCalled();
  await act(async () => { await jest.advanceTimersByTimeAsync(2500); });
  expect(mockRead).toHaveBeenLastCalledWith("token", "chat", "original", expect.any(AbortSignal));
  expect(mockRelease).toHaveBeenCalledWith("original");
  const edit = step.mock.calls[0][0];
  if (edit.type !== "thread_edit" || typeof edit.update !== "function") throw Error("No page update");
  expect(edit.update([])).toEqual(messages);
});

it("pauses after a failed status read, wakes on reconnect, and offers Retry only on confirmed failure", async () => {
  // Confirmed: the server held the turn's claim, then released it with nothing saved.
  mockRead.mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockResolvedValueOnce({ state: "unknown", messages: [] });
  await renderHook(() => useTurnRecovery(options));
  recoveryPaused.set(true);
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(mockRead).toHaveBeenCalledTimes(1);
  expect(step).not.toHaveBeenCalled();
  recoveryPaused.set(false);
  await act(async () => { await jest.advanceTimersByTimeAsync(0); });
  expect(step).not.toHaveBeenCalled();
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q" });
  expect(mockRelease).not.toHaveBeenCalled();
});

it("preserves unknown delivery and the original ID through bounded recovery", async () => {
  mockRead.mockResolvedValue({ state: "unknown", messages: [] });
  const hook = await renderHook(() => useTurnRecovery(options));
  expect(hook.result.current.status).toBe("chat.delivery_checking");
  expect(step).not.toHaveBeenCalled();
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
  expect(mockRelease).not.toHaveBeenCalled();
});

it("ignores a delayed status after switching chats", async () => {
  let answer!: (value: object) => void;
  mockRead.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  const hook = await renderHook((chatId: string) => useTurnRecovery({ ...options, chatId }), { initialProps: "chat" });
  await hook.rerender("other");
  await act(async () => { answer({ state: "unknown", messages: [] }); });
  expect(mockRead.mock.calls[0][3].aborted).toBe(true);
  expect(step).not.toHaveBeenCalled();
});

it("keeps the named answer pending after acknowledging a restored question on an empty page", async () => {
  const question: Message = { id: "0190a000-0000-7000-8000-000000000001", role: "user", content: "Q",
    created_at: "t", client_message_id: "original", model: null };
  const answer = { ...question, id: "0190a000-0000-7000-8000-000000000002", role: "assistant" as const, content: "A" };
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockResolvedValueOnce({ state: "processing", messages: [question] })
    .mockResolvedValueOnce({ state: "completed", messages: [question, answer] });
  let thread: Message[] = [];
  const apply = (event: ChatTurnEvent) => {
    if (event.type === "thread_edit" && typeof event.update === "function") thread = event.update(thread);
  };
  const original = mockDrafts.restored;
  try {
    const hook = await renderHook(() => useTurnRecovery({ ...options, step: apply, messages: thread }));
    await act(async () => { await jest.advanceTimersByTimeAsync(2500); });
    expect(mockRelease).toHaveBeenCalledWith("original");
    expect(thread).toEqual([question, expect.objectContaining({ pendingSaveId: "original" })]);
    mockDrafts.restored = [];
    await hook.rerender({});
    await act(async () => { await jest.advanceTimersByTimeAsync(2000); });
    expect(thread).toEqual([expect.objectContaining(question), expect.objectContaining(answer)]);
    expect(mockRead).toHaveBeenCalledTimes(3);
  } finally {
    mockDrafts.restored = original;
  }
});

it("keeps Retry-After across a chat switch and a sibling release", async () => {
  mockRead.mockRejectedValueOnce(new ApiRequestError(429, "", 60_000))
    .mockResolvedValueOnce({ state: "cancelled", messages: [] });
  const hook = await renderHook((chatId: string) => useTurnRecovery({ ...options, chatId }), { initialProps: "chat" });
  await hook.rerender("other");
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  mockDrafts.restored = [...mockDrafts.restored];
  await hook.rerender("chat");
  await act(async () => { await jest.advanceTimersByTimeAsync(49_999); });
  expect(mockRead).toHaveBeenCalledTimes(1);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(mockRead).toHaveBeenCalledTimes(2);
});

const savedQuestion: Message = { id: "0190a000-0000-7000-8000-000000000001", role: "user", content: "Q",
  created_at: "t", client_message_id: "original", model: null };
const savedAnswer = { ...savedQuestion, id: "0190a000-0000-7000-8000-000000000002", role: "assistant" as const, content: "A" };

it("keeps a saved pair when the older question lookup arrives last", async () => {
  let resolve!: (value: object) => void;
  mockRead.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  let thread: Message[] = [];
  const apply = (event: ChatTurnEvent) => {
    if (event.type === "thread_edit" && typeof event.update === "function") thread = event.update(thread);
  };
  const hook = await renderHook(() => useTurnRecovery({ ...options, step: apply, messages: thread }));
  const pair = [savedQuestion, savedAnswer];
  thread = pair;
  await hook.rerender({});
  await act(async () => resolve({ state: "processing", messages: [savedQuestion] }));
  expect(thread).toBe(pair);
  await hook.rerender({});
  await act(async () => { await jest.advanceTimersByTimeAsync(5000); });
  expect(mockRead).toHaveBeenCalledTimes(1);
});

it("keeps following a long processing reply through a transient failure", async () => {
  for (let i = 0; i < 13; i++) mockRead.mockResolvedValueOnce({ state: "processing", messages: [] });
  mockRead.mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ state: "completed", messages: [savedQuestion, savedAnswer] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "long", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(300_000); });
  expect(mockRead).toHaveBeenCalledTimes(15);
  expect(step).toHaveBeenCalledWith({ type: "commit_confirmed" });
});

it("shares the pending reply cooldown with the reopened chat follower", async () => {
  mockRead.mockRejectedValueOnce(new ApiRequestError(429, "", 60_000))
    .mockResolvedValueOnce({ state: "completed", messages: [savedQuestion, savedAnswer] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  const hook = await renderHook(() => useTurnRecovery({ ...options, chatId: "reopen", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(2000); });
  await hook.unmount();
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  const follower = await renderHook(() => useDroppedTurnReconcile({
    token: "token", chatId: "reopen", isCurrentView: options.isCurrentView,
    messages: () => [savedQuestion], attempt: () => 1, streaming: () => true, clientMessageId: () => undefined,
  }));
  const settle = jest.fn();
  follower.result.current(settle, 2, () => 2000, savedQuestion.id);
  await act(async () => { await jest.advanceTimersByTimeAsync(49_999); });
  expect(mockRead).toHaveBeenCalledTimes(1);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(mockRead).toHaveBeenCalledTimes(2);
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state: "answered" }));
});

it("stops following a pending reply once its chat is gone", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockRejectedValue(new ApiRequestError(404, ""));
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "deleted", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(mockRead).toHaveBeenCalledTimes(2);
  expect(mockGone).toHaveBeenCalledWith("deleted", expect.any(ApiRequestError));
});

it("stops checking a restored send once its chat is gone", async () => {
  // It read "processing" first: before, nothing took it out of `working`, and the gone chat
  // was polled every ~15 s while it stayed open.
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockRejectedValue(new ApiRequestError(404, ""));
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(mockRead).toHaveBeenCalledTimes(2);
  expect(mockGone).toHaveBeenCalledWith("chat", expect.any(ApiRequestError));
  expect(step).toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing", id: "original", text: "Q" }));
  expect(step.mock.invocationCallOrder[0]).toBeLessThan(mockGone.mock.invocationCallOrder[0]);
});

// Retry sends the same ID again; the old claim must not call the retry's first "unknown"
// (before the server claims it) a refusal.
it("forgets a seen claim once Retry sends the restored message again", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] }).mockResolvedValue({ state: "unknown", messages: [] });
  const first = await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q" });
  await first.unmount();
  forgetSettledRestore(mockAccount, "original");
  step.mockClear();
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(2_000); });
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing" }));
  await act(async () => { await jest.advanceTimersByTimeAsync(120_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
});

// Review of #3190: on a cold reopen the page shows a restored send's question, older than the
// opened-turn follower's two minutes, before its lookup answers; the release ended the lookup and
// nothing followed the reply. Now the question goes to the pending-reply follower first.
it("hands a restored question the page shows unanswered to the reply follower", async () => {
  mockRead.mockReturnValue(new Promise(() => {}));
  const page = [savedQuestion]; // One page, as the thread's state holds it.
  await renderHook(() => useTurnRecovery({ ...options, messages: page }));
  const edits = step.mock.calls.map(([event]) => event)
    .filter((event): event is Extract<ChatTurnEvent, { type: "thread_edit" }> => event.type === "thread_edit");
  expect(edits).toHaveLength(1);
  const update = edits[0]!.update as (previous: Message[]) => Message[];
  expect(update([savedQuestion])).toEqual([
    savedQuestion,
    expect.objectContaining({ role: "assistant", client_message_id: "original", pendingSaveId: "original" }),
  ]);
  expect(mockRelease).toHaveBeenCalledWith("original");
});

it("hands nothing over for a restored question the page shows answered", async () => {
  mockRead.mockReturnValue(new Promise(() => {}));
  const page = [savedQuestion, savedAnswer];
  await renderHook(() => useTurnRecovery({ ...options, messages: page }));
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "thread_edit" }));
});

// Review of #3190: a chat opened and closed restarts these checks; the claim seen before still
// stands, so lookups that fail (offline) never turn it into "Couldn't confirm delivery".
it("keeps a restored send at work across a restart while its lookups fail", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] });
  const first = await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(1_000); });
  await first.unmount();
  mockRead.mockRejectedValue(new Error("offline"));
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(300_000); });
  expect(mockRead.mock.calls.length).toBeGreaterThan(7);
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing" }));
});

// Review of #3190: refusals with Retry-After (a long 503) waited without end, "Checking message
// status…" and no Retry; past the cap the restored send gets its Retry, the pending reply ends.
it("offers Retry for a restored send once its lookups have been refused too often", async () => {
  mockRead.mockRejectedValue(new ApiRequestError(503, "", 1_000));
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
  const asked = mockRead.mock.calls.length;
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(mockRead).toHaveBeenCalledTimes(asked);
});

it("gives up a pending reply whose lookups are refused too often", async () => {
  mockRead.mockRejectedValue(new ApiRequestError(503, "", 1_000));
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "refusing", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(1_800_000); });
  expect(step).toHaveBeenCalledWith(expect.objectContaining({ type: "delivery_timeout", id: "original" }));
  const asked = mockRead.mock.calls.length;
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(mockRead).toHaveBeenCalledTimes(asked);
});

it.each([
  ["no read ever answered", [], false, "unknown"],
  ["a read saw the turn's claim", [{ state: "processing", messages: [] }], false, "processing"],
  // Review of #3190: its `start` arrived, then the phone went offline; the server finishes it.
  ["the server took the send", [], true, "processing"],
])("settles a follow at its deadline as unknown unless %s", async (_name, answers, taken, state) => {
  // Every read after the given answers finds the phone offline, and recovery waits paused.
  for (const answer of answers) mockRead.mockResolvedValueOnce(answer);
  mockRead.mockImplementation(async () => {
    recoveryPaused.set(true);
    throw new Error("offline");
  });
  const follower = await renderHook(() => useDroppedTurnReconcile({
    token: "token", chatId: "offline", isCurrentView: options.isCurrentView,
    messages: () => [], attempt: () => 1, streaming: () => true, clientMessageId: () => "sent",
  }));
  const settle = jest.fn();
  follower.result.current(settle, undefined, undefined, undefined, taken);
  await act(async () => { await jest.advanceTimersByTimeAsync(56_000); });
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state }));
});

it("offers Retry at once for a pending reply the server refused, its claim gone with nothing saved", async () => {
  mockRead.mockResolvedValue({ state: "unknown", messages: [] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "refused", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(2500); });
  expect(mockRead).toHaveBeenCalledTimes(1);
  expect(step).toHaveBeenCalledWith({ type: "delivery_timeout", id: "original", uncertain: false });
});

it("offers Retry again for a restored send found unsent, with no second round of checks", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockResolvedValueOnce({ state: "unknown", messages: [] });
  const first = await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q" });
  expect(mockRead).toHaveBeenCalledTimes(2);
  await first.unmount();
  step.mockClear();
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q" });
  expect(mockRead).toHaveBeenCalledTimes(2);
});

it("reads an uncertain restored send once on reopening, since its reply may have saved since", async () => {
  mockRead.mockResolvedValue({ state: "unknown", messages: [] });
  const first = await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
  const reads = mockRead.mock.calls.length;
  expect(reads).toBe(6);
  await first.unmount();
  step.mockClear();
  const again = await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(mockRead).toHaveBeenCalledTimes(reads + 1);
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
  // Saved since: that one read finds it and confirms it.
  await again.unmount();
  step.mockClear();
  mockRead.mockResolvedValueOnce({ state: "completed", messages: [savedQuestion, savedAnswer] });
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(mockRead).toHaveBeenCalledTimes(reads + 2);
  expect(step).toHaveBeenCalledWith({ type: "confirmed", ids: new Set(["original"]) });
});

it("offers Retry on the first render back in a chat whose cooldown ended while another was open", async () => {
  const now = Date.now();
  const refused = { content: "Q", reason: "send_rejected", retryAt: now + 5000, retryNotice: "common.rate_limited" } as RejectedSend;
  const seen: ReturnType<typeof useDeliveryNotice>[] = [];
  const hook = await renderHook(({ rejected }: { rejected: RejectedSend | null }) => {
    const notice = useDeliveryNotice(rejected, null, null);
    seen.push(notice);
    return notice;
  }, { initialProps: { rejected: refused as RejectedSend | null } });
  expect(hook.result.current).toEqual({ deliveryFoot: expect.objectContaining({ statusKey: "common.rate_limited" }), rejectedSend: null });
  await hook.rerender({ rejected: null }); // Another chat opened.
  await act(async () => { await jest.advanceTimersByTimeAsync(6000); });
  seen.length = 0;
  await hook.rerender({ rejected: refused }); // Back, after the cooldown.
  expect(seen.every((notice) => notice.deliveryFoot === null && notice.rejectedSend === refused)).toBe(true);
  expect(seen.length).toBeGreaterThan(0);
});

// Another restored send acknowledged gives `restored` a new identity and reruns the checks: a
// claim seen before still makes the next "unknown" a refusal, Retry at once and sure.
it("keeps a claim seen across a rerun of the restore checks", async () => {
  const original = mockDrafts.restored;
  mockDrafts.restored = [{ key: "chat", id: "second", text: "B", dispatched: true }];
  try {
    mockRead.mockResolvedValueOnce({ state: "processing", messages: [] }).mockResolvedValue({ state: "unknown", messages: [] });
    const hook = await renderHook(() => useTurnRecovery(options));
    await act(async () => { await jest.advanceTimersByTimeAsync(0); });
    expect(mockRead).toHaveBeenCalledTimes(1);
    mockDrafts.restored = [...mockDrafts.restored];
    await hook.rerender({});
    await act(async () => { await jest.advanceTimersByTimeAsync(1_000); });
    expect(mockRead).toHaveBeenCalledTimes(2);
    expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "second", text: "B" });
  } finally {
    mockDrafts.restored = original;
  }
});

it("stops a dropped turn after one deleted-chat refusal", async () => {
  mockRead.mockRejectedValue(new ApiRequestError(404, ""));
  const follower = await renderHook(() => useDroppedTurnReconcile({
    token: "token", chatId: "gone", isCurrentView: options.isCurrentView,
    messages: () => [], attempt: () => 1, streaming: () => true, clientMessageId: () => "sent",
  }));
  const settle = jest.fn();
  follower.result.current(settle);
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(mockGone).toHaveBeenCalledWith("gone", expect.any(ApiRequestError));
  expect(mockRead).toHaveBeenCalledTimes(1);
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state: "gone", questionSaved: false }));
  expect(settle.mock.invocationCallOrder[0]).toBeLessThan(mockGone.mock.invocationCallOrder[0]);
});

it("keeps acceptance when all status calls fail before the deadline", async () => {
  mockRead.mockRejectedValue(new Error("unavailable"));
  const follower = await renderHook(() => useDroppedTurnReconcile({
    token: "token", chatId: "unreachable", isCurrentView: options.isCurrentView,
    messages: () => [], attempt: () => 1, streaming: () => true, clientMessageId: () => "sent",
  }));
  const settle = jest.fn();
  follower.result.current(settle, 2, () => 1000, undefined, true);
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  expect(mockRead).toHaveBeenCalledTimes(2);
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state: "processing" }));
});
