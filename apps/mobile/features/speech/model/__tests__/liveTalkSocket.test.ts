import { connectLiveTalk, type LiveTalkFrame } from "@/features/speech/model/liveTalkSocket";

jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

jest.mock("@/lib/api/connectivity", () => ({
  liveTalkWebSocketUrl: (chatId: string) => `wss://api.test/ws/live-talk/${chatId}`,
}));

class FakeSocket {
  static last: FakeSocket | null = null;
  readyState = 0;
  sent: Record<string, unknown>[] = [];
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data?: unknown }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(readonly url: string) {
    FakeSocket.last = this;
  }
  send(data: string) {
    this.sent.push(JSON.parse(data) as Record<string, unknown>);
  }
  close() {
    this.closed = true;
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  receive(frame: Record<string, unknown>) {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }
}

function connect(overrides: Partial<Parameters<typeof connectLiveTalk>[0]> = {}) {
  const frames: LiveTalkFrame[] = [];
  const onDropped = jest.fn();
  const pending = connectLiveTalk({
    chatId: "chat-1",
    token: "tok",
    clientTimezone: "Europe/London",
    language: "am",
    model: "everyday-chat",
    onFrame: (frame) => frames.push(frame),
    onDropped,
    createSocket: (url) => new FakeSocket(url) as unknown as WebSocket,
    ...overrides,
  });
  const socket = FakeSocket.last as FakeSocket;
  return { pending, socket, frames, onDropped };
}

describe("liveTalkSocket", () => {
  afterEach(() => jest.useRealTimers());

  it("opens the chat's live talk socket, authenticates first and waits for ready", async () => {
    const { pending, socket } = connect();
    expect(socket.url).toContain("wss://api.test/ws/live-talk/chat-1");
    socket.open();
    expect(socket.sent[0]).toEqual({
      type: "auth", token: "tok", client_timezone: "Europe/London", language: "am", model: "everyday-chat",
    });
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    await expect(pending).resolves.toMatchObject({ ready: { remaining_seconds: 600 } });
  });

  it("sends a turn, an interrupt, the first audio heard and the hang-up", async () => {
    const { pending, socket } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const { connection } = await pending;
    connection.sendTurn({ turnId: "c-1", audioBase64: "QQ==", filename: "a.m4a", leadMs: 18_540.3, speechMs: 1234.4, endedMsAgo: 80.6 });
    connection.interrupt();
    connection.heard("c-1", 1700.2);
    connection.end();
    expect(socket.sent.slice(1)).toEqual([
      // The clip's silence before speech goes with it, so it is not charged (voice review, 2026-12-21).
      { type: "turn", turn_id: "c-1", audio_base64: "QQ==", filename: "a.m4a", lead_ms: 18_540, speech_ms: 1234, ended_ms_ago: 81 },
      { type: "interrupt" },
      { type: "heard", turn_id: "c-1", first_audio_ms: 1700 },
      { type: "end" },
    ]);
  });

  it("sends what was said at a pause, and the turn that names it", async () => {
    const { pending, socket } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const { connection } = await pending;
    connection.sendEarly({ id: "e-1", sampleRate: 16_000, audioBase64: "QQ==", more: true });
    connection.sendEarly({ id: "e-1", sampleRate: 16_000, audioBase64: "QUE=" });
    connection.sendTurn({ turnId: "c-1", early: "e-1", leadMs: 550.4, speechMs: 900, endedMsAgo: 550 });
    expect(socket.sent.slice(1)).toEqual([
      { type: "early", id: "e-1", sample_rate: 16_000, audio_base64: "QQ==", more: true },
      { type: "early", id: "e-1", sample_rate: 16_000, audio_base64: "QUE=" },
      { type: "turn", turn_id: "c-1", early: "e-1", lead_ms: 550, speech_ms: 900, ended_ms_ago: 550 },
    ]);
  });

  it("hands every frame after ready on, and says when the socket drops", async () => {
    const { pending, socket, frames, onDropped } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    await pending;
    socket.receive({ type: "transcript", turn_id: "c-1", text: "hi" });
    socket.receive({ type: "nonsense" });
    expect(frames).toEqual([{ type: "transcript", turn_id: "c-1", text: "hi" }]);
    socket.onclose?.();
    expect(onDropped).toHaveBeenCalledTimes(1);
  });

  it("after a hang-up, keeps the socket for a turn still saving until the server's status", async () => {
    jest.useFakeTimers();
    const { pending, socket, frames } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const { connection } = await pending;
    connection.end();
    // The server gives a turn still saving up to 20 s before its `turn_end`.
    jest.advanceTimersByTime(15_000);
    expect(socket.closed).toBe(false);
    socket.receive({ type: "turn_end", turn_id: "c-1", interrupted: true, remaining_seconds: 500 });
    expect(frames.map((frame) => frame.type)).toEqual(["turn_end"]);
    socket.receive({ type: "status", remaining_seconds: 500, limit_seconds: 3600 });
    expect(socket.closed).toBe(true);
  });

  it("closes a hung-up socket the server never closes, once its waits are over", async () => {
    jest.useFakeTimers();
    const { pending, socket } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const { connection } = await pending;
    connection.end();
    jest.advanceTimersByTime(44_000);
    expect(socket.closed).toBe(false);
    jest.advanceTimersByTime(1_000);
    expect(socket.closed).toBe(true);
  });

  it("does not call a hang-up a drop", async () => {
    const { pending, socket, onDropped } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const { connection } = await pending;
    connection.end();
    socket.onclose?.();
    expect(onDropped).not.toHaveBeenCalled();
  });

  it("refuses the call with the server's code, the gate it maps to", async () => {
    const { pending, socket } = connect();
    socket.open();
    socket.receive({ type: "error", code: "live_talk_minutes_used", message: "used", ends_call: true });
    await expect(pending).rejects.toMatchObject({ code: "live_talk_minutes_used" });
    expect(socket.closed).toBe(true);
  });

  it("never calls a refusal before ready a dropped call", async () => {
    const { pending, socket, onDropped } = connect();
    socket.open();
    socket.receive({ type: "error", code: "consent_required", message: "consent", ends_call: true });
    await expect(pending).rejects.toMatchObject({ code: "consent_required" });
    socket.onclose?.();
    expect(onDropped).not.toHaveBeenCalled();
  });

  it("stops at once on a hang-up made before it connects", async () => {
    const hangUp = new AbortController();
    hangUp.abort();
    const { pending, socket } = connect({ signal: hangUp.signal });
    await expect(pending).rejects.toMatchObject({ code: "aborted" });
    expect(socket.closed).toBe(true);
  });

  it("gives up on a socket that never says ready", async () => {
    jest.useFakeTimers();
    const { pending, socket } = connect();
    socket.open();
    jest.advanceTimersByTime(10_000);
    await expect(pending).rejects.toMatchObject({ code: "connect_timeout" });
  });

  it("stops connecting on a hang-up", async () => {
    const hangUp = new AbortController();
    const { pending } = connect({ signal: hangUp.signal });
    hangUp.abort();
    await expect(pending).rejects.toMatchObject({ code: "aborted" });
  });

  it("reads only the frames it knows", async () => {
    const { pending, socket, frames } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    await pending;
    socket.onmessage?.({ data: "not json" });
    socket.onmessage?.({ data: 42 });
    socket.receive({ type: "pong" });
    socket.receive({ type: "status", remaining_seconds: 500, limit_seconds: 3600 });
    expect(frames).toEqual([{ type: "status", remaining_seconds: 500, limit_seconds: 3600 }]);
  });

  it("sends a turn the transcriber wrote as its words, not a clip", async () => {
    const { pending, socket } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const { connection } = await pending;
    connection.sendTurn({ turnId: "c-1", text: "hello there", speechMs: 900, endedMsAgo: 10 });
    expect(socket.sent[1]).toEqual({ type: "turn", turn_id: "c-1", text: "hello there", speech_ms: 900, ended_ms_ago: 10 });
  });

  it("trades the transcriber's offer for the server's answer, off the frames the call reads", async () => {
    const { pending, socket, frames } = connect();
    socket.open();
    socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const { connection } = await pending;
    const answer = connection.listen("v=0 offer");
    expect(socket.sent[1]).toEqual({ type: "listen_offer", sdp: "v=0 offer" });
    socket.receive({ type: "listen_answer", sdp: "v=0 answer" });
    await expect(answer).resolves.toBe("v=0 answer");
    expect(frames).toEqual([]);
    // One transcriber a call.
    await expect(connection.listen("v=0 again")).rejects.toThrow("listen_failed");
  });

  it("rejects the offer the server could not open, and one the socket dropped", async () => {
    const first = connect();
    first.socket.open();
    first.socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const refused = (await first.pending).connection.listen("v=0 offer");
    first.socket.receive({ type: "listen_failed" });
    await expect(refused).rejects.toThrow("listen_failed");

    const second = connect();
    second.socket.open();
    second.socket.receive({ type: "ready", remaining_seconds: 600, limit_seconds: 3600 });
    const dropped = (await second.pending).connection.listen("v=0 offer");
    second.socket.onclose?.();
    await expect(dropped).rejects.toThrow("listen_failed");
  });
});
