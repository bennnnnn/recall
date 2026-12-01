import React from "react";
import { act, render } from "@testing-library/react-native";

import { useLiveTalk } from "@/features/speech/hooks/useLiveTalk";
import { api } from "@/lib/api";
import { createRealtimeVoiceSession } from "@/features/speech/model/realtimeVoice";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { offerSettings } from "@/ui/overlay/dialogs";

jest.mock("@/contexts/DrawerContext", () => ({
  useDrawerControls: () => ({ open: jest.fn(), close: jest.fn(), isOpenNow: () => false }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/lib/reportRecoverableError", () => ({ reportRecoverableError: jest.fn() }));
jest.mock("@/ui/overlay/dialogs", () => ({ offerSettings: jest.fn(async () => true) }));
const mockCues: string[] = [];
jest.mock("@/features/speech/model/liveTalkSfx", () => ({
  playLiveTalkCue: jest.fn(async (kind: string) => {
    mockCues.push(kind);
  }),
}));
jest.mock("@/features/speech/model/realtimeVoice", () => ({
  createRealtimeVoiceSession: jest.fn(),
  isRealtimeVoiceAvailable: () => true,
}));
jest.mock("@/lib/api", () => ({
  api: {
    liveTalkStatus: jest.fn(),
    endRealtimeSession: jest.fn(async () => ({})),
    persistRealtimeLiveTalkTurn: jest.fn(),
  },
}));

const STATUS = {
  enabled: true,
  entitled: true,
  remaining: 30,
  limit: 60,
  remaining_seconds: 1800,
  min_session_seconds: 60,
};

type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void; reject: (error: unknown) => void };
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function callSession() {
  return { callId: "call-1", maxDurationSeconds: 600, setMuted: jest.fn(), cancelResponse: jest.fn(), close: jest.fn() };
}

let live!: ReturnType<typeof useLiveTalk>;
const onUpgrade = jest.fn();
let chatIdAnswer: Deferred<string | null>;

function Probe() {
  const value = useLiveTalk({
    token: "tok",
    chatId: null,
    ensureChatId: () => chatIdAnswer.promise,
    editThread: jest.fn(),
    isOffline: false,
    onUpgrade,
    onScrollToLatest: jest.fn(),
    newMessageCountRef: { current: 0 },
    onFirstReply: jest.fn(),
    t: (key: string) => key,
  });
  React.useLayoutEffect(() => {
    live = value;
  });
  return null;
}

/**
 * The tap, as the composer's button makes it: nothing awaited, one commit after it. The open
 * comes back wrapped: an async function returning it bare would wait for the whole connect.
 */
async function tap(): Promise<{ opening: Promise<void> }> {
  let opening!: Promise<void>;
  await act(async () => {
    opening = live.open();
  });
  return { opening };
}

beforeEach(() => {
  jest.clearAllMocks();
  mockCues.length = 0;
  chatIdAnswer = deferred();
});

describe("useLiveTalk opens the call's screen on the tap", () => {
  // The quota check and a new chat were awaited before the face showed: a tap waited
  // two server round trips (and, in a dev build, Metro's first load of the call's code).
  it("shows the face connecting before the status, the chat and the connect answer", async () => {
    const status = deferred<typeof STATUS>();
    const connect = deferred<ReturnType<typeof callSession>>();
    jest.mocked(api.liveTalkStatus).mockReturnValueOnce(status.promise as never);
    jest.mocked(createRealtimeVoiceSession).mockReturnValueOnce(connect.promise as never);
    await render(<Probe />);

    const { opening } = await tap();
    expect(live.visible).toBe(true);
    expect(live.phase).toBe("thinking");
    expect(api.liveTalkStatus).toHaveBeenCalledTimes(1);

    await act(async () => {
      status.resolve(STATUS);
    });
    expect(live.visible).toBe(true);
    expect(createRealtimeVoiceSession).not.toHaveBeenCalled();
    // A tap on the face while it connects cancels no reply and leaves it connecting.
    await act(async () => {
      await live.toggle();
    });
    expect(live.phase).toBe("thinking");

    await act(async () => {
      chatIdAnswer.resolve("chat-9");
    });
    expect(live.visible).toBe(true);
    expect(live.phase).toBe("thinking");
    expect(mockCues).toEqual(["start"]);
    expect(createRealtimeVoiceSession).toHaveBeenCalledWith(expect.objectContaining({ chatId: "chat-9" }));

    await act(async () => {
      connect.resolve(callSession());
      await opening;
    });
    expect(live.visible).toBe(true);
    expect(live.phase).toBe("recording");
  });

  it("leaves the screen for the plans when the plan has no live talk", async () => {
    jest.mocked(api.liveTalkStatus).mockResolvedValueOnce({ ...STATUS, entitled: false } as never);
    await render(<Probe />);

    const { opening } = await tap();
    await act(async () => {
      await opening;
    });

    expect(live.visible).toBe(false);
    expect(live.phase).toBe("idle");
    expect(onUpgrade).toHaveBeenCalledTimes(1);
    expect(createRealtimeVoiceSession).not.toHaveBeenCalled();
    // No call started, so no chime for its end either.
    expect(mockCues).toEqual([]);
  });

  it("leaves the screen and says so when no chat can be made", async () => {
    jest.mocked(api.liveTalkStatus).mockResolvedValueOnce(STATUS as never);
    await render(<Probe />);

    const { opening } = await tap();
    expect(live.visible).toBe(true);
    await act(async () => {
      chatIdAnswer.resolve(null);
      await opening;
    });

    expect(live.visible).toBe(false);
    expect(jest.mocked(reportRecoverableError).mock.calls).toEqual([[null, "chat.live_talk_no_chat"]]);
    expect(createRealtimeVoiceSession).not.toHaveBeenCalled();
  });

  it("leaves the screen for Settings when the microphone is refused", async () => {
    jest.mocked(api.liveTalkStatus).mockResolvedValueOnce(STATUS as never);
    jest.mocked(createRealtimeVoiceSession).mockRejectedValueOnce({ name: "SecurityError", message: "Permission denied." });
    await render(<Probe />);

    const { opening } = await tap();
    expect(live.visible).toBe(true);
    await act(async () => {
      chatIdAnswer.resolve("chat-9");
      await opening;
    });

    expect(live.visible).toBe(false);
    expect(offerSettings).toHaveBeenCalledWith("microphone");
    expect(reportRecoverableError).not.toHaveBeenCalled();
    // The call never connected: a later close (another chat opened, say) plays no end chime.
    await act(async () => {
      live.close();
    });
    expect(mockCues).toEqual(["start"]);
  });

  it("closed before the status answers, starts nothing and says nothing", async () => {
    const status = deferred<typeof STATUS>();
    jest.mocked(api.liveTalkStatus).mockReturnValueOnce(status.promise as never);
    await render(<Probe />);

    const { opening } = await tap();
    expect(live.visible).toBe(true);
    await act(async () => {
      live.close();
    });
    expect(live.visible).toBe(false);

    await act(async () => {
      status.resolve(STATUS);
      chatIdAnswer.resolve("chat-9");
      await opening;
    });
    expect(live.visible).toBe(false);
    expect(createRealtimeVoiceSession).not.toHaveBeenCalled();
    expect(reportRecoverableError).not.toHaveBeenCalled();
    expect(onUpgrade).not.toHaveBeenCalled();
    // The start chime never played, so neither does the end one.
    expect(mockCues).toEqual([]);
  });
});
