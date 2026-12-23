import { useDroppedTurnReconcile } from "@/features/chat/hooks/useDroppedTurnReconcile";
import { act, renderHook } from "@testing-library/react-native";
import { useDeliveryNotice, useTurnRecovery } from "@/features/chat/hooks/useTurnRecovery";
import type { ChatTurnEvent } from "@/features/chat/model/chatTurnCore";
import type { RejectedSend } from "@/features/chat/model/sendLogic";
import { ApiRequestError } from "@/lib/api/errorBody";
import type { Message } from "@/lib/api";
import { recoveryPaused } from "@/lib/network/recovery";
import { forgetTurn } from "@/features/chat/model/turnStatusRead";
import { REFUSED_POLLS_MAX } from "@/features/chat/model/turnReconcile";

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

// Review of #3190: a pair placed past a pageable end of the thread (after an older window's last
// row, or before the head with more pages above) left a gap, and Load newer or earlier paged from
// it, skipping the rows between. It is confirmed and left for those pages to bring.
it("places a restored turn only where no page is missing", async () => {
  const row = (role: string, n: number, client?: string): Message => ({
    role: role as Message["role"], id: `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`, client_message_id: client,
    content: role, created_at: `2026-01-01T00:00:${String(n).padStart(2, "0")}Z`, model: null,
  });
  const window = [row("user", 10), row("assistant", 11)];
  const pair = [row("user", 50, "original"), row("assistant", 51, "original")];
  const early = [row("user", 1, "original"), row("assistant", 2, "original")];
  const questionOnly = { state: "processing", messages: [pair[0]] };
  for (const [reply, edges, expected] of [
    [{ state: "completed", messages: pair }, { older: false, newer: true }, window],
    [{ state: "completed", messages: pair }, { older: false, newer: false }, [...window, ...pair]],
    [questionOnly, { older: false, newer: true }, window],
    [{ state: "completed", messages: early }, { older: true, newer: false }, window],
    [{ state: "completed", messages: early }, { older: false, newer: false }, [...early, ...window]],
  ] as const) {
    step.mockClear();
    mockAccount = { account: "one", getToken: () => "token" }; // A fresh sign-in: nothing kept.
    mockRead.mockReset().mockResolvedValueOnce(reply);
    const shown = { ...options, edges: { current: edges } };
    const hook = await renderHook(() => useTurnRecovery(shown));
    await act(async () => { await jest.advanceTimersByTimeAsync(0); });
    const edit = step.mock.calls.find(([event]) => event.type === "thread_edit")?.[0];
    if (edit?.type !== "thread_edit" || typeof edit.update !== "function") throw Error("No page update");
    expect(edit.update(window)).toEqual(expected);
    expect(step).toHaveBeenCalledWith({ type: "confirmed", ids: new Set(["original"]) });
    await hook.unmount();
  }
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
  follower.result.current(settle, { claimed: true, polls: 2, pollMs: () => 2000, awaiting: savedQuestion.id });
  await act(async () => { await jest.advanceTimersByTimeAsync(49_999); });
  expect(mockRead).toHaveBeenCalledTimes(1);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(mockRead).toHaveBeenCalledTimes(2);
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state: "answered" }));
});

// Review of #3190: the follower only forgets the gone chat; the deletion's give-back
// (useUnsentOfDeletedChats) returns what the chat still checks, whichever read found it gone.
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
  // Its words go back with the deletion's give-back, not from here.
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing" }));
});

// Retry sends the same ID again; the old claim must not call the retry's first "unknown"
// (before the server claims it) a refusal.
// Review of #3190: a restored send the user sent again was checked again when the chat reopened
// (or another restored send settled), and its saved question drew a second reply bubble beside
// the live one. Once Retry sends it, the live send owns it.
it("leaves a restored message to its live send once Retry sends it again", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] }).mockResolvedValue({ state: "unknown", messages: [] });
  const first = await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q" });
  await first.unmount();
  forgetTurn(mockAccount, "chat", "original"); // The Retry.
  step.mockClear();
  mockRead.mockClear();
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(120_000); });
  expect(mockRead).not.toHaveBeenCalled();
  expect(step).not.toHaveBeenCalled();
});

// Review of #3190: on a cold reopen the page shows a restored send's question before its lookup
// answers. Released then, the lookup ended and nothing followed the reply; handed over blindly,
// a turn that had ended showed "Recovering…" for nothing. The question stays with its own check,
// whose read decides.
it.each([
  ["still being written", "processing", true],
  ["ended with none", "failed", false],
])("lets a restored question the page shows unanswered be settled by its read: a reply %s", async (_name, state, follows) => {
  let answer: (status: object) => void = () => {};
  mockRead.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  const page = [savedQuestion]; // One page, as the thread's state holds it.
  await renderHook(() => useTurnRecovery({ ...options, messages: page }));
  await act(async () => { await jest.advanceTimersByTimeAsync(0); });
  expect(mockRelease).not.toHaveBeenCalled(); // Its check is still out.
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "thread_edit" }));
  await act(async () => { answer({ state, messages: [savedQuestion] }); });
  const edits = step.mock.calls.map(([event]) => event)
    .filter((event): event is Extract<ChatTurnEvent, { type: "thread_edit" }> => event.type === "thread_edit");
  expect(edits).toHaveLength(1);
  const rows = (edits[0]!.update as (previous: Message[]) => Message[])([savedQuestion]);
  expect(rows.some((row) => row.pendingSaveId === "original")).toBe(follows);
  expect(mockRelease).toHaveBeenCalledWith("original");
});

it("releases at once a restored question the page shows answered", async () => {
  mockRead.mockReturnValue(new Promise(() => {}));
  const page = [savedQuestion, savedAnswer];
  await renderHook(() => useTurnRecovery({ ...options, messages: page }));
  expect(mockRelease).toHaveBeenCalledWith("original");
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "thread_edit" }));
});

// Review of #3190: Retry sends a restored message again while its check still runs; the check's
// later "wasn't sent" landed over the resend, and queued it a second time.
it("stops a restored send's check once Retry sends it again", async () => {
  mockRead.mockResolvedValue({ state: "unknown", messages: [] });
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(5_000); });
  forgetTurn(mockAccount, "chat", "original");
  const asked = mockRead.mock.calls.length;
  await act(async () => { await jest.advanceTimersByTimeAsync(300_000); });
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing" }));
  expect(mockRead).toHaveBeenCalledTimes(asked);
});

// Review of #3190: a chat opened and closed restarts these checks; the claim seen before still
// stands, so lookups that fail (offline) never turn it into "Couldn't confirm delivery".
// A run of failed lookups ends even that check, past the cap (review of #3190).
it("keeps a restored send at work across a restart while its lookups fail, up to the cap", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] });
  const first = await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(1_000); });
  await first.unmount();
  mockRead.mockRejectedValue(new Error("offline"));
  await renderHook(() => useTurnRecovery(options));
  // One read before the restart; then one short of the cap of failures in a row.
  for (let i = 0; i < 500 && mockRead.mock.calls.length < REFUSED_POLLS_MAX; i++) {
    await act(async () => { await jest.advanceTimersByTimeAsync(1_000); });
  }
  expect(mockRead).toHaveBeenCalledTimes(REFUSED_POLLS_MAX);
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing" }));
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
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
])("settles a follow at its deadline as unknown unless %s", async (_name, answers, claimed, state) => {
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
  follower.result.current(settle, { claimed });
  await act(async () => { await jest.advanceTimersByTimeAsync(56_000); });
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state }));
});

it("offers Retry at once for a pending reply the server refused, its claim gone with nothing saved", async () => {
  mockRead.mockResolvedValue({ state: "unknown", messages: [] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  const unsaved = { ...savedQuestion, id: "local-1" }; // No page ever held it saved.
  await renderHook(() => useTurnRecovery({ ...options, chatId: "refused", messages: [unsaved, pending] }));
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

// Review of #3190: a restored send the server kept calling "processing" was checked for as long as
// the server held its claim (a day, when a machine died mid-save).
it("gives a restored send still processing past the server's running claim its Retry", async () => {
  mockRead.mockResolvedValue({ state: "processing", messages: [] });
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(14 * 60_000); });
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing" }));
  await act(async () => { await jest.advanceTimersByTimeAsync(2 * 60_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
});

// Owner's rule (no unasked UI): a send left unconfirmed shows nothing new while its chat's page has
// its moment back, no notice and no Retry, then Retry.
it("shows nothing for a left send while its return hold lasts, then Retry", async () => {
  const left = { content: "Q", reason: "send_rejected", retryAt: Date.now() + 15_000, leftUnconfirmed: true } as RejectedSend;
  const hook = await renderHook(() => useDeliveryNotice(left, null, null));
  expect(hook.result.current).toEqual({ deliveryFoot: null, rejectedSend: null });
  await act(async () => { await jest.advanceTimersByTimeAsync(16_000); });
  expect(hook.result.current).toEqual({ deliveryFoot: null, rejectedSend: left });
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
  follower.result.current(settle, { claimed: false });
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
  follower.result.current(settle, { claimed: true, polls: 2, pollMs: () => 1000 });
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  expect(mockRead).toHaveBeenCalledTimes(2);
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state: "processing" }));
});

// Review of #3190: a check that ended with no answer left its saved question skipped by the
// page's acknowledgement for as long as the chat stayed open.
it("confirms a restored send from the page once its check has ended without an answer", async () => {
  mockRead.mockRejectedValue(new Error("unreachable"));
  const hook = await renderHook((props: Parameters<typeof useTurnRecovery>[0]) => useTurnRecovery(props), {
    initialProps: { ...options, messages: [] as Message[] },
  });
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
  step.mockClear();
  await hook.rerender({ ...options, messages: [savedQuestion] });
  expect(step).toHaveBeenCalledWith({ type: "confirmed", ids: new Set(["original"]) });
  expect(mockRelease).toHaveBeenCalledWith("original");
});

// Review of #3190: one read saw the turn at work, then every read was refused; the check
// polled on at the server's pace for as long as the chat stayed open.
it("ends a check whose reads keep failing after one saw the turn at work", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockRejectedValue(new ApiRequestError(503, "", 5000));
  await renderHook(() => useTurnRecovery(options));
  await act(async () => { await jest.advanceTimersByTimeAsync(3_600_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
  const reads = mockRead.mock.calls.length;
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(mockRead).toHaveBeenCalledTimes(reads);
});

it("gives up a pending reply whose reads keep failing after one saw it at work", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [] })
    .mockRejectedValue(new ApiRequestError(503, "", 5000));
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "stuck", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(3_600_000); });
  expect(step).toHaveBeenCalledWith({ type: "delivery_timeout", id: "original", uncertain: true });
  const reads = mockRead.mock.calls.length;
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(mockRead).toHaveBeenCalledTimes(reads);
});

// Review of #3190: one read held the question saved, the next (a replica behind) answered
// "unknown" with no rows: the follower took that for a refusal and gave the reply up.
it("keeps following a pending reply after a lagging read, once a read held its question", async () => {
  const answered = { ...savedAnswer, client_message_id: "original" };
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [savedQuestion] })
    .mockResolvedValueOnce({ state: "unknown", messages: [] })
    .mockResolvedValue({ state: "completed", messages: [savedQuestion, answered] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "lagging", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(120_000); });
  expect(mockRead).toHaveBeenCalledTimes(3);
  expect(step).toHaveBeenCalledWith({ type: "commit_confirmed" });
});

// Review of #3190: the page showed the question saved, and a first lagging read with nothing was
// taken for a refusal: the pending reply, and an opened turn's follow, were given up.
it("takes no lagging read for a refusal when the page shows the question saved", async () => {
  const answered = { ...savedAnswer, client_message_id: "original" };
  mockRead.mockResolvedValueOnce({ state: "unknown", messages: [] })
    .mockResolvedValue({ state: "completed", messages: [savedQuestion, answered] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "shown", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(120_000); });
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "delivery_timeout" }));
  expect(step).toHaveBeenCalledWith({ type: "commit_confirmed" });

  mockRead.mockReset();
  mockRead.mockResolvedValueOnce({ state: "unknown", messages: [] })
    .mockResolvedValue({ state: "processing", messages: [savedQuestion] });
  const follower = await renderHook(() => useDroppedTurnReconcile({
    token: "token", chatId: "opened", isCurrentView: options.isCurrentView,
    messages: () => [savedQuestion], attempt: () => 1, streaming: () => true, clientMessageId: () => "original",
  }));
  const settle = jest.fn();
  follower.result.current(settle, { claimed: true, polls: 2, pollMs: () => 1000 });
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  expect(mockRead.mock.calls.length).toBeGreaterThan(1);
  expect(settle).not.toHaveBeenCalledWith(expect.objectContaining({ state: "missing" }));
});

// Review of #3190: the page held a restored send's saved question back while its check ran, and
// nothing looked again when the check gave up: it stayed under Retry beside its own question.
it("confirms a restored send the page shows saved as soon as its check gives up", async () => {
  mockRead.mockRejectedValue(new ApiRequestError(503, "", 1_000));
  const shown = { ...options, messages: [savedQuestion] }; // The same page every render.
  await renderHook(() => useTurnRecovery(shown));
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "confirmed" }));
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", chatId: "chat", id: "original", text: "Q", uncertain: true });
  expect(step).toHaveBeenLastCalledWith({ type: "confirmed", ids: new Set(["original"]) });
  expect(mockRelease).toHaveBeenCalledWith("original");
});

it("keeps following a saved question across an inconclusive read after long processing", async () => {
  const answered = { ...savedAnswer, client_message_id: "original" };
  for (let i = 0; i < 13; i++) mockRead.mockResolvedValueOnce({ state: "processing", messages: [] });
  mockRead.mockResolvedValueOnce({ state: "unknown", messages: [] })
    .mockResolvedValue({ state: "completed", messages: [savedQuestion, answered] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "delayed", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(step).toHaveBeenCalledWith({ type: "commit_confirmed" });
});

// Review of #3190: a machine that died while the reply saved leaves the server answering
// "processing" for a day; the phone followed it all that time with no Retry.
it("gives up a reply still processing after the server's running claim would have ended", async () => {
  mockRead.mockResolvedValue({ state: "processing", messages: [] });
  const pending = { ...savedAnswer, content: "", pendingSaveId: "original" };
  await renderHook(() => useTurnRecovery({ ...options, chatId: "delayed", messages: [savedQuestion, pending] }));
  await act(async () => { await jest.advanceTimersByTimeAsync(14 * 60_000); });
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "delivery_timeout" }));
  const reads = mockRead.mock.calls.length;
  await act(async () => { await jest.advanceTimersByTimeAsync(2 * 60_000); });
  expect(step).toHaveBeenCalledWith(expect.objectContaining({ type: "delivery_timeout", id: "original" }));
  await act(async () => { await jest.advanceTimersByTimeAsync(5 * 60_000); });
  expect(mockRead.mock.calls.length).toBeLessThanOrEqual(reads + 8);
  const settled = mockRead.mock.calls.length;
  await act(async () => { await jest.advanceTimersByTimeAsync(5 * 60_000); });
  expect(mockRead).toHaveBeenCalledTimes(settled);
});

it("keeps the saved-question evidence when the last processing read omits it", async () => {
  mockRead.mockResolvedValueOnce({ state: "processing", messages: [savedQuestion] })
    .mockResolvedValue({ state: "processing", messages: [] });
  const follower = await renderHook(() => useDroppedTurnReconcile({
    token: "token", chatId: "delayed", isCurrentView: options.isCurrentView,
    messages: () => [], attempt: () => 1, streaming: () => true, clientMessageId: () => "original",
  }));
  const settle = jest.fn();
  follower.result.current(settle, { claimed: true, polls: 2, pollMs: () => 1000 });
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  expect(settle).toHaveBeenCalledWith(expect.objectContaining({ state: "processing", questionSaved: true }));
});

it("keeps looking for a restored answer when the page beats a lagging status after processing", async () => {
  for (let i = 0; i < 6; i++) mockRead.mockResolvedValueOnce({ state: "processing", messages: [] });
  let lag!: (result: unknown) => void;
  mockRead.mockReturnValueOnce(new Promise((resolve) => { lag = resolve; }))
    .mockResolvedValue({ state: "completed", messages: [savedQuestion, savedAnswer] });
  const view = await renderHook((messages: Message[]) => useTurnRecovery({ ...options, messages }),
    { initialProps: [] as Message[] });
  await act(async () => { await jest.advanceTimersByTimeAsync(600_000); });
  expect(mockRead).toHaveBeenCalledTimes(7);
  await view.rerender([savedQuestion]);
  await act(async () => {
    lag({ state: "unknown", messages: [] });
    await jest.advanceTimersByTimeAsync(60_000);
  });
  expect(mockRead).toHaveBeenCalledTimes(8);
  expect(step).not.toHaveBeenCalledWith(expect.objectContaining({ type: "restore_outgoing" }));
  expect(step).toHaveBeenCalledWith(expect.objectContaining({ type: "thread_edit" }));
});
