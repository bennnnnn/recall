import { act, render, waitFor } from "@testing-library/react-native";
import { useLayoutEffect } from "react";
import { Text } from "react-native";

import { useLiveTalk } from "@/features/speech/hooks/useLiveTalk";
import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";
import type { LiveTalkGate } from "@/features/speech/model/liveTalkLogic";
import type { LiveCallView } from "@/features/speech/model/liveTalkCall";
import type { Message } from "@/lib/api";
import { onAppEvent } from "@/lib/appEvents";

/** The chat stops being the page on top, still mounted. */
let mockLeavePage: () => void = () => {};
jest.mock("expo-router", () => {
  const { useEffect } = jest.requireActual<typeof import("react")>("react");
  return {
    useFocusEffect: (effect: () => () => void) =>
      useEffect(() => {
        const leave = effect();
        mockLeavePage = leave;
        return leave;
      }, [effect]),
  };
});

const mockStatus = jest.fn();
const mockStart = jest.fn();
const mockPermission = jest.fn();
const mockReport = jest.fn();
const mockPermissionOff = jest.fn();
let mockOnTop = true;
const mockIsOnTop = () => mockOnTop;
const mockCue = jest.fn(async (_kind: string) => undefined);

jest.mock("@/lib/api", () => ({ api: { liveTalkStatus: (...args: unknown[]) => mockStatus(...args) } }));
jest.mock("@/features/speech/model/liveTalkCall", () => ({
  startLiveTalkCall: (...args: unknown[]) => mockStart(...args),
}));
jest.mock("@/features/speech/model/liveTalkSfx", () => ({ playLiveTalkCue: (kind: string) => mockCue(kind) }));
jest.mock("@/lib/speech/voiceAudio", () => ({
  loadExpoAudio: () => ({}),
  requestVoicePermission: () => mockPermission(),
}));
jest.mock("@/features/speech/api", () => ({ speechLanguageHint: () => "en" }));
jest.mock("@/features/speech/model/readAloudSession", () => ({ stopReadAloud: jest.fn() }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/hooks/useKeepAwakeWhile", () => ({ useKeepAwakeWhile: jest.fn() }));
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (_feedback: unknown, message: string) => mockReport(message),
}));
jest.mock("@/lib/network/connectionLine", () => ({ sayUnlessOffline: (_error: unknown, say: () => void) => say() }));
jest.mock("@/lib/permissionOff", () => ({ showPermissionOff: (...args: unknown[]) => mockPermissionOff(...args) }));
jest.mock("@/ui/overlay/useAndroidBack", () => ({ useAndroidBack: jest.fn(), useIsOnTop: () => mockIsOnTop }));
jest.mock("@/lib/datetime/deviceTimezone", () => ({ getDeviceTimezone: () => "Europe/London" }));

const READY = { enabled: true, entitled: true, remaining: 30, limit: 60, remaining_seconds: 1800 };

type CallOptions = {
  model: string | null;
  language: string | null;
  onView: (view: LiveCallView) => void;
  onThread: (turnId: string, event: LiveTalkSpeakEvent) => void;
  onClosed: (gate: LiveTalkGate | null) => void;
};

let live!: ReturnType<typeof useLiveTalk>;
let thread: Message[] = [];
/** The chat on screen: an edit naming another waits for it, as the chat's writer does. */
let screenChat = "chat-1";
const heldEdits: { chatId: string; update: unknown }[] = [];
const onUpgrade = jest.fn();
const onFirstReply = jest.fn();
const onScrollToLatest = jest.fn();
const newMessageCountRef = { current: 0 };

/** The chat made for the call: "" is the one on screen. */
let ensured: string | null | undefined;
let mockView = 0;
const mockEnsureChatId = jest.fn<Promise<string | null | undefined>, [isCurrent: () => boolean]>();

function Harness({ chatId = "chat-1" }: { chatId?: string }) {
  const value = useLiveTalk({
    token: "tok",
    chatId,
    model: "everyday-chat",
    ensureChatId: mockEnsureChatId,
    viewNow: () => { const opened = mockView; return () => opened === mockView; },
    editThread: (update, _source, belongsTo) => {
      if (belongsTo !== undefined && belongsTo !== screenChat) {
        heldEdits.push({ chatId: belongsTo, update });
        return false;
      }
      thread = typeof update === "function" ? update(thread) : update;
      return true;
    },
    isOffline: false,
    onUpgrade,
    onScrollToLatest,
    newMessageCountRef,
    onFirstReply,
    t: (key) => key,
  });
  useLayoutEffect(() => {
    live = value;
  });
  return <Text>{value.phase}</Text>;
}

function fakeCall() {
  return { stop: jest.fn(), setMuted: jest.fn(), hangUp: jest.fn() };
}

beforeEach(() => {
  jest.clearAllMocks();
  thread = [];
  screenChat = "chat-1";
  ensured = "";
  mockEnsureChatId.mockImplementation(async () => (ensured === "" ? "chat-1" : ensured));
  heldEdits.length = 0;
  newMessageCountRef.current = 0;
  mockStatus.mockResolvedValue(READY);
  mockPermission.mockResolvedValue({ granted: true });
});

async function openCall() {
  await render(<Harness />);
  await act(async () => {
    await live.open();
  });
}

describe("useLiveTalk", () => {
  it("hangs up when another page opens over the chat, so no mic is left open", async () => {
    const call = fakeCall();
    mockStart.mockResolvedValue(call);
    await openCall();
    expect(live.visible).toBe(true);
    await act(async () => mockLeavePage());
    expect(call.hangUp).toHaveBeenCalledTimes(1);
    expect(live.visible).toBe(false);
  });

  it("starts no call for a page left while it was still connecting", async () => {
    const call = fakeCall();
    let connected: (value: unknown) => void = () => {};
    mockStart.mockReturnValue(new Promise((resolve) => { connected = resolve; }));
    await render(<Harness />);
    let opening: Promise<void> = Promise.resolve();
    await act(async () => { opening = live.open(); await Promise.resolve(); });
    await waitFor(() => expect(mockStart).toHaveBeenCalled());
    const { signal } = mockStart.mock.calls[0]?.[0] as { signal: AbortSignal };
    expect(signal.aborted).toBe(false);
    await act(async () => mockLeavePage());
    expect(signal.aborted).toBe(true);
    await act(async () => { connected(call); await opening; });
    expect(call.hangUp).toHaveBeenCalled();
    expect(live.visible).toBe(false);
  });

  it("shows the face at once, then starts the call with the chat's model and language", async () => {
    const call = fakeCall();
    mockStart.mockResolvedValue(call);
    await openCall();
    expect(live.visible).toBe(true);
    expect(mockCue).toHaveBeenCalledWith("start");
    const options = mockStart.mock.calls[0]?.[0] as CallOptions & { chatId: string };
    expect(options).toMatchObject({ chatId: "chat-1", model: "everyday-chat", language: "en" });
    // The call's view drives the face.
    await act(async () => options.onView({ phase: "speaking", voicePlaying: true }));
    expect(live.phase).toBe("speaking");
    expect(live.voicePlaying).toBe(true);
  });

  it.each([
    ["says so when no chat could be made", null, 1],
    ["says nothing more when the chat has said why", undefined, 0],
  ])("does not start, and %s", async (_name, chat, said) => {
    ensured = chat;
    await openCall();
    expect(live.visible).toBe(false);
    expect(mockStart).not.toHaveBeenCalled();
    expect(mockReport).toHaveBeenCalledTimes(said);
  });

  it("tells the chat it was hung up while its chat was being made", async () => {
    let made!: (id: string | null) => void;
    mockEnsureChatId.mockReturnValueOnce(new Promise((resolve) => { made = resolve; }));
    await render(<Harness />);
    await act(async () => { void live.open(); });
    const isCurrent = mockEnsureChatId.mock.lastCall![0];
    expect(isCurrent()).toBe(true);
    await act(async () => { live.close(); });
    expect(isCurrent()).toBe(false);
    await act(async () => { made("chat-1"); });
    expect(mockStart).not.toHaveBeenCalled();
  });

  it("ends quietly when another chat is opened while its own is being made", async () => {
    let made!: (id: string | null) => void;
    mockEnsureChatId.mockReturnValueOnce(new Promise((resolve) => { made = resolve; }));
    await render(<Harness />);
    await act(async () => { void live.open(); });
    mockView += 1;
    expect(mockEnsureChatId.mock.lastCall![0]()).toBe(false);
    await act(async () => { made(null); });
    expect(live.visible).toBe(false);
    expect(mockStart).not.toHaveBeenCalled();
    expect(mockReport).not.toHaveBeenCalled();
  });

  it("makes no chat for a view left while the day's minutes were checked", async () => {
    mockStatus.mockImplementationOnce(async () => { mockView += 1; return READY; });
    await openCall();
    expect(mockEnsureChatId).not.toHaveBeenCalled();
    expect(live.visible).toBe(false);
  });

  // A second open (the chat's ⋮ stays reachable above the call) would orphan the first call.
  it("opens no second call while one is up", async () => {
    mockStart.mockResolvedValue(fakeCall());
    await openCall();
    await act(async () => {
      await live.open();
    });
    expect(mockStart).toHaveBeenCalledTimes(1);
    expect(mockStatus).toHaveBeenCalledTimes(1);
  });

  it("stops and mutes through the call, and hangs it up on close", async () => {
    const call = fakeCall();
    mockStart.mockResolvedValue(call);
    await openCall();
    await act(async () => live.stop());
    expect(call.stop).toHaveBeenCalledTimes(1);
    await act(async () => live.toggleMute());
    expect(call.setMuted).toHaveBeenCalledWith(true);
    await act(async () => live.close());
    expect(call.hangUp).toHaveBeenCalledTimes(1);
    expect(live.visible).toBe(false);
    expect(mockCue).toHaveBeenCalledWith("end");
  });

  it("opens full screen every time, whatever the last call was left at", async () => {
    mockStart.mockResolvedValue(fakeCall());
    await openCall();
    expect(live.docked).toBe(false);
    await act(async () => live.toggleDocked());
    expect(live.docked).toBe(true);
    await act(async () => live.close());
    await openCall();
    expect(live.docked).toBe(false);
  });

  it("puts the turns in the thread and swaps in the saved rows", async () => {
    mockStart.mockResolvedValue(fakeCall());
    await openCall();
    const options = mockStart.mock.calls[0]?.[0] as CallOptions;
    const saved = (id: string, role: "user" | "assistant"): Message => ({
      id, role, content: id, model: null, created_at: "2026-12-15T00:00:00Z",
    });
    await act(async () => {
      options.onThread("c-1", { type: "user", text: "Hi" });
      options.onThread("c-1", { type: "assistant", text: "Hello." });
    });
    expect(thread.map((row) => row.content)).toEqual(["Hi", "Hello."]);
    await act(async () => {
      options.onThread("c-1", { type: "done", user_message: saved("u1", "user"), assistant_message: saved("a1", "assistant") });
    });
    expect(thread.map((row) => row.id)).toEqual(["u1", "a1"]);
    expect(onFirstReply).toHaveBeenCalledWith("chat-1", "u1");
    // The chat on screen counts the saved rows and scrolls to them (review of #3193).
    expect(newMessageCountRef.current).toBe(2);
    expect(onScrollToLatest).toHaveBeenCalled();
  });

  it("keeps a turn that ends after the user opened another chat out of that chat", async () => {
    const staleChats: string[] = [];
    const stopStale = onAppEvent("chatPageStale", ({ chatId }) => staleChats.push(chatId));
    mockStart.mockResolvedValue(fakeCall());
    const screen = await render(<Harness />);
    await act(async () => {
      await live.open();
    });
    const options = mockStart.mock.calls[0]?.[0] as CallOptions;
    const saved = (id: string, role: "user" | "assistant"): Message => ({
      id, role, content: id, model: null, created_at: "2026-12-15T00:00:00Z",
    });
    await act(async () => live.close());
    // Chat B is on screen when chat A's late transcript and saved turn arrive.
    screenChat = "chat-2";
    await screen.rerender(<Harness chatId="chat-2" />);
    thread = [saved("b1", "user")];
    await act(async () => {
      options.onThread("c-1", { type: "user", text: "Late question" });
      options.onThread("c-1", { type: "assistant", text: "Late answer." });
      options.onThread("c-1", { type: "done", user_message: saved("u1", "user"), assistant_message: saved("a1", "assistant") });
    });
    expect(thread.map((row) => row.id)).toEqual(["b1"]);
    // Only the saved turn waits for chat A: its live lines would double the rows its page
    // brings back (review of #3193).
    expect(heldEdits.map((edit) => edit.chatId)).toEqual(["chat-1"]);
    // Chat A's kept page lacks those lines: its next open reads the server, so a return before
    // the turn's end never paints a page without the turn (review of #3193).
    expect(staleChats).toEqual(["chat-1", "chat-1"]);
    // Chat B neither scrolls nor counts chat A's rows; chat A still hears of its first reply.
    expect(onScrollToLatest).not.toHaveBeenCalled();
    expect(newMessageCountRef.current).toBe(0);
    expect(onFirstReply).toHaveBeenCalledWith("chat-1", "u1");
    stopStale();
  });

  // Chat A's call is closed and a call opened in chat B before chat A's turn is saved: its
  // first-reply news (the title) goes to chat A, never the chat the newer call is in (review of #3193).
  it("tells chat A of its first reply when chat A's turn ends during a call in chat B", async () => {
    mockStart.mockResolvedValue(fakeCall());
    const screen = await render(<Harness />);
    await act(async () => {
      await live.open();
    });
    const first = mockStart.mock.calls[0]?.[0] as CallOptions;
    const saved = (id: string, role: "user" | "assistant"): Message => ({
      id, role, content: id, model: null, created_at: "2026-12-15T00:00:00Z",
    });
    await act(async () => live.close());
    screenChat = "chat-2";
    await screen.rerender(<Harness chatId="chat-2" />);
    await act(async () => {
      await live.open();
    });
    expect(mockStart).toHaveBeenCalledTimes(2);
    await act(async () => {
      first.onThread("c-1", { type: "done", user_message: saved("u1", "user"), assistant_message: saved("a1", "assistant") });
    });
    // Chat A is named by its own saved line, not by the chat on screen (review of #3193).
    expect(onFirstReply).toHaveBeenCalledWith("chat-1", "u1");
    expect(onFirstReply).not.toHaveBeenCalledWith("chat-2", expect.anything());
  });

  it("closes and says why when the server ends the call", async () => {
    mockStart.mockResolvedValue(fakeCall());
    await openCall();
    const options = mockStart.mock.calls[0]?.[0] as CallOptions;
    await act(async () => options.onClosed("limit"));
    expect(live.visible).toBe(false);
    expect(mockReport).toHaveBeenCalledWith("chat.live_talk_limit_body");
  });

  it("says the microphone is off, with the phone's prompt again where it still may", async () => {
    mockPermission.mockResolvedValue({ granted: false, canAskAgain: true });
    await openCall();
    expect(mockPermissionOff).toHaveBeenCalledWith(null, "microphone", expect.any(Function));
    expect(mockReport).not.toHaveBeenCalled();
    expect(mockStart).not.toHaveBeenCalled();
    expect(live.visible).toBe(false);
  });

  it("starts the call again on Allow, and not once another screen covers the chat", async () => {
    mockPermission.mockResolvedValue({ granted: false, canAskAgain: true });
    await openCall();
    const allow = mockPermissionOff.mock.calls.at(-1)?.[2] as () => void;
    const asked = mockPermission.mock.calls.length;
    mockOnTop = false;
    await act(async () => allow());
    expect(mockPermission).toHaveBeenCalledTimes(asked);
    mockOnTop = true;
    await act(async () => allow());
    expect(mockPermission).toHaveBeenCalledTimes(asked + 1);
  });

  it("asks for the microphone first and offers Settings when it was refused before", async () => {
    mockPermission.mockResolvedValue({ granted: false, canAskAgain: false });
    await openCall();
    expect(mockPermissionOff).toHaveBeenCalledWith(null, "microphone", null);
    expect(mockStatus).not.toHaveBeenCalled();
    expect(mockStart).not.toHaveBeenCalled();
    expect(live.visible).toBe(false);
  });

  it("opens the plans instead of a call on a plan without live talk", async () => {
    mockStatus.mockResolvedValue({ enabled: true, entitled: false, remaining: 0, limit: 0 });
    await openCall();
    expect(onUpgrade).toHaveBeenCalledTimes(1);
    expect(mockStart).not.toHaveBeenCalled();
  });

  it("says a call that could not connect, by its code", async () => {
    mockStart.mockRejectedValue(Object.assign(new Error("live_talk_minutes_used"), { code: "live_talk_minutes_used", status: 429 }));
    await openCall();
    expect(mockReport).toHaveBeenCalledWith("chat.live_talk_limit_body");
    expect(live.visible).toBe(false);
  });

  it("hangs up a call that connected after the user closed", async () => {
    let finish!: (call: ReturnType<typeof fakeCall>) => void;
    mockStart.mockReturnValue(new Promise((resolve) => { finish = resolve; }));
    await render(<Harness />);
    let opening!: Promise<void>;
    await act(async () => {
      opening = live.open();
    });
    await waitFor(() => expect(mockStart).toHaveBeenCalled());
    await act(async () => live.close());
    const call = fakeCall();
    await act(async () => {
      finish(call);
      await opening;
    });
    expect(call.hangUp).toHaveBeenCalledTimes(1);
  });
});
