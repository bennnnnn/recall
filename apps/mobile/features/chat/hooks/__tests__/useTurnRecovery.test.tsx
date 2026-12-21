import { act, renderHook } from "@testing-library/react-native";
import { useTurnRecovery } from "@/features/chat/hooks/useTurnRecovery";
import type { ChatTurnEvent } from "@/features/chat/model/chatTurnCore";
import { recoveryPaused } from "@/lib/network/recovery";

const mockRead = jest.fn();
const mockRelease = jest.fn();
const mockAccount = { account: "one", getToken: () => "token" };
const mockDrafts = { release: mockRelease, restored: [{ key: "chat", id: "original", text: "Q", dispatched: true }] };
jest.mock("@/lib/api", () => ({ api: { turnStatus: (...args: unknown[]) => mockRead(...args) } }));
jest.mock("@/contexts/accountSession", () => ({ useAccountSession: () => mockAccount }));
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({ useComposerDraftApiOptional: () => mockDrafts }));

const step = jest.fn<void, [ChatTurnEvent]>();
const options = { step, isCurrentView: () => true, messages: [], chatId: "chat" };
beforeEach(() => {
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
  mockRead.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ state: "failed", messages: [] });
  await renderHook(() => useTurnRecovery(options));
  recoveryPaused.set(true);
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(mockRead).toHaveBeenCalledTimes(1);
  expect(step).not.toHaveBeenCalled();
  recoveryPaused.set(false);
  await act(async () => { await jest.advanceTimersByTimeAsync(0); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", id: "original", text: "Q" });
  expect(mockRelease).not.toHaveBeenCalled();
});

it("preserves unknown delivery and the original ID through bounded recovery", async () => {
  mockRead.mockResolvedValue({ state: "unknown", messages: [] });
  const hook = await renderHook(() => useTurnRecovery(options));
  expect(hook.result.current.status).toBe("chat.delivery_checking");
  expect(step).not.toHaveBeenCalled();
  await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  expect(step).toHaveBeenCalledWith({ type: "restore_outgoing", id: "original", text: "Q", uncertain: true });
  expect(mockRelease).not.toHaveBeenCalled();
});

it("ignores a delayed status after switching chats", async () => {
  let answer!: (value: object) => void;
  mockRead.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  const hook = await renderHook((chatId: string) => useTurnRecovery({ ...options, chatId }), { initialProps: "chat" });
  await hook.rerender("other");
  await act(async () => { answer({ state: "failed", messages: [] }); });
  expect(mockRead.mock.calls[0][3].aborted).toBe(true);
  expect(step).not.toHaveBeenCalled();
});
