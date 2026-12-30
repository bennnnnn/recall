import type { LiveTalkFrame } from "@/features/speech/model/liveTalkSocket";
import {
  liveCallFacePhase,
  liveCallReduce,
  liveCallStart,
  type LiveCallCommand,
  type LiveCallEvent,
  type LiveCallState,
} from "@/features/speech/model/liveTalkTurnState";

/** Runs events from a fresh call; returns the state and every command, in order. */
function run(events: LiveCallEvent[], from: LiveCallState = liveCallStart("c")) {
  let state = from;
  const commands: LiveCallCommand[] = [];
  for (const event of events) {
    const step = liveCallReduce(state, event);
    state = step.state;
    commands.push(...step.commands);
  }
  return { state, commands };
}

const types = (commands: LiveCallCommand[]) => commands.map((command) => command.type);
const frame = (value: LiveTalkFrame): LiveCallEvent => ({ type: "frame", frame: value });
const audio = (seq: number, text: string, turn = "c-1"): LiveCallEvent =>
  frame({ type: "audio", turn_id: turn, seq, audio_base64: "QQ==", content_type: "audio/mpeg", text });
const turnEnd = (turn = "c-1", remaining = 600): LiveCallEvent =>
  frame({ type: "turn_end", turn_id: turn, interrupted: false, user_message: null, assistant_message: null, remaining_seconds: remaining });

const SAID: LiveCallEvent[] = [{ type: "ready" }, { type: "speech_ended", endedAt: 1_000, speechMs: 2_000 }];

describe("liveTalkTurnState", () => {
  it("listens once ready, and sends the utterance when the ear hears it end", () => {
    const { state, commands } = run(SAID);
    expect(commands).toEqual([
      { type: "listen", mode: "listening" },
      { type: "upload", turnId: "c-1", speechMs: 2_000, endedAt: 1_000 },
    ]);
    expect(liveCallFacePhase(state)).toBe("thinking");
  });

  it("shows the transcript, queues the voice in order and speaks from the first clip", () => {
    const { state, commands } = run([
      ...SAID,
      frame({ type: "transcript", turn_id: "c-1", text: "How fast is it?" }),
      audio(0, "It goes 45 kilometres per hour."),
      audio(1, "That is quick."),
      { type: "clip_started", turnId: "c-1", first: true, at: 1_800 },
    ]);
    expect(types(commands)).toEqual(["listen", "upload", "thread", "enqueue", "thread", "enqueue", "thread", "heard", "listen"]);
    expect(commands).toContainEqual({ type: "thread", turnId: "c-1", event: { type: "user", text: "How fast is it?" } });
    expect(commands).toContainEqual({
      type: "thread", turnId: "c-1", event: { type: "assistant", text: "It goes 45 kilometres per hour. That is quick." },
    });
    // End of speech to first audio heard, from the ear's own end time.
    expect(commands).toContainEqual({ type: "heard", turnId: "c-1", ms: 800 });
    expect(liveCallFacePhase(state)).toBe("speaking");
  });

  it("reports the first audio heard only once a turn", () => {
    const { commands } = run([
      ...SAID,
      { type: "clip_started", turnId: "c-1", first: true, at: 1_500 },
      { type: "clip_started", turnId: "c-1", first: true, at: 2_500 },
    ]);
    expect(types(commands).filter((type) => type === "heard")).toHaveLength(1);
  });

  it("listens again once the turn's last clip has played after its turn_end", () => {
    const spoken = run([...SAID, audio(0, "Hi."), { type: "clip_started", turnId: "c-1", first: true, at: 1_500 }]).state;
    const early = run([{ type: "drained", turnId: "c-1" }], spoken);
    expect(early.commands).toEqual([]);
    const { state, commands } = run([turnEnd(), { type: "drained", turnId: "c-1" }], spoken);
    expect(types(commands)).toEqual(["thread", "finish_playback", "stop_listening", "listen"]);
    expect(liveCallFacePhase(state)).toBe("recording");
  });

  it("says the rest is in the chat when the server could not voice a sentence", () => {
    const spoken = run([...SAID, audio(0, "Step one."), { type: "clip_started", turnId: "c-1", first: true, at: 1_500 }]).state;
    const cut = frame({
      type: "turn_end", turn_id: "c-1", interrupted: false, user_message: null, assistant_message: null,
      remaining_seconds: 600, voice_cut_short: true,
    });
    const { commands } = run([cut], spoken);
    expect(commands).toContainEqual({ type: "say", key: "chat.live_talk_voice_cut_short" });
    expect(types(run([turnEnd()], spoken).commands)).not.toContain("say");
  });

  it("interrupts a reply on a tap: the voice stops, the server is told, and the ear listens again", () => {
    const spoken = run([...SAID, audio(0, "Long answer."), { type: "clip_started", turnId: "c-1", first: true, at: 1_500 }]).state;
    const { state, commands } = run([{ type: "stop" }], spoken);
    expect(types(commands)).toEqual(["stop_playback", "stop_listening", "interrupt", "listen"]);
    expect(state.phase).toBe("listening");
    // The interrupted turn's late voice plays nothing; its saved rows still reach the thread.
    const late = run([audio(1, "More."), turnEnd()], state);
    expect(types(late.commands)).toEqual(["thread"]);
  });

  it("stops a wait, the same way", () => {
    const { commands } = run([...SAID, { type: "stop" }]);
    expect(types(commands).slice(2)).toEqual(["stop_playback", "stop_listening", "interrupt", "listen"]);
  });

  it("has nothing to stop while listening or connecting", () => {
    expect(run([{ type: "ready" }, { type: "stop" }]).commands).toEqual([{ type: "listen", mode: "listening" }]);
    expect(run([{ type: "stop" }]).commands).toEqual([]);
  });

  describe("the user's words while they speak", () => {
    const pause = (id = "e1"): LiveCallEvent => ({ type: "said_so_far", id });
    const words = (text: string, id = "e1"): LiveCallEvent => frame({ type: "words", id, text });
    const line = (text: string, turnId = "c-1") => ({ type: "thread", turnId, event: { type: "user", text } });
    const gone = (turnId = "c-1") => ({ type: "thread", turnId, event: { type: "unsaid" } });
    const speaking: LiveCallEvent[] = [{ type: "ready" }, pause(), words("How fast")];
    const ended: LiveCallEvent = { type: "speech_ended", endedAt: 1_000, speechMs: 2_000 };

    it("show at each pause as the line of the turn they become", () => {
      const { commands } = run([...speaking, words("How fast is it?"), ended, frame({ type: "transcript", turn_id: "c-1", text: "How fast is it?" })]);
      expect(commands.filter((command) => command.type === "thread")).toEqual([line("How fast"), line("How fast is it?"), line("How fast is it?")]);
      expect(commands).toContainEqual({ type: "upload", turnId: "c-1", speechMs: 2_000, endedAt: 1_000 });
    });

    it("show no more once the turn is sent, nor another utterance's", () => {
      expect(run([...speaking, ended, words("late")]).commands).not.toContainEqual(line("late"));
      const next = run([...speaking, ended, { type: "stop" }, words("late")]);
      expect(next.commands).not.toContainEqual(line("late", "c-2"));
      expect(run([pause("e2"), words("late"), words("New", "e2")], next.state).commands).toEqual([line("New", "c-2")]);
    });

    it.each<[string, LiveCallEvent[]]>([
      ["muted mid-sentence", [{ type: "mute", muted: true }]],
      ["hung up mid-sentence", [{ type: "hang_up" }]],
      ["cut off with the connection", [{ type: "dropped" }]],
      ["lost with a microphone that failed", [{ type: "no_speech" }]],
      ["found to hold no words", [ended, frame({ type: "no_speech", turn_id: "c-1" })]],
      ["stopped before they were read", [ended, { type: "stop" }]],
      ["refused", [ended, frame({ type: "error", turn_id: "c-1", code: "transcription_failed", ends_call: false })]],
      ["ended with no line saved", [ended, turnEnd()]],
    ])("go when they are %s", (_how, events) => {
      const { state, commands } = run([...speaking, ...events]);
      expect(commands.filter((command) => command.type === "thread" && command.event.type === "unsaid")).toEqual([gone()]);
      expect(state.draft).toBe(false);
    });

    it("stay once the server has the turn's own words, whatever comes of the reply", () => {
      const said = [...speaking, ended, frame({ type: "transcript", turn_id: "c-1", text: "How fast?" })];
      for (const after of [turnEnd(), frame({ type: "error", turn_id: "c-1", code: "failed", ends_call: false }), { type: "stop" }] as LiveCallEvent[]) {
        expect(run([...said, after]).commands).not.toContainEqual(gone());
      }
    });
  });

  it("listens over Raylem's voice from its first clip, and a barge-in keeps that recording as the turn", () => {
    const { state, commands } = run([...SAID, audio(0, "Hi."), { type: "clip_started", turnId: "c-1", first: true, at: 1_500 }]);
    expect(commands).toContainEqual({ type: "listen", mode: "over_playback" });
    const barged = run([{ type: "barge_in" }], state);
    expect(types(barged.commands)).toEqual(["stop_playback", "interrupt", "keep_listening"]);
    expect(barged.state.phase).toBe("listening");
    // The next utterance is a new turn.
    expect(run([{ type: "speech_ended", endedAt: 3_000, speechMs: 900 }], barged.state).commands).toEqual([
      { type: "upload", turnId: "c-2", speechMs: 900, endedAt: 3_000 },
    ]);
  });

  it("listens again when the clip held no words", () => {
    const { state, commands } = run([...SAID, frame({ type: "no_speech", turn_id: "c-1" })]);
    expect(commands.at(-1)).toEqual({ type: "listen", mode: "listening" });
    expect(state.phase).toBe("listening");
  });

  it("says a turn that failed and listens again; the call goes on", () => {
    const { state, commands } = run([...SAID, frame({ type: "error", turn_id: "c-1", code: "reply_failed", ends_call: false })]);
    expect(commands).toContainEqual({ type: "say", key: "chat.live_talk_turn_failed" });
    expect(state.phase).toBe("listening");
  });

  it("hangs up on an error that ends the call, in its gate", () => {
    const { state, commands } = run([...SAID, frame({ type: "error", code: "live_talk_minutes_used", ends_call: true })]);
    expect(commands.at(-1)).toEqual({ type: "close", gate: "limit" });
    expect(state.phase).toBe("closed");
    expect(run([{ type: "stop" }], state).commands).toEqual([]);
  });

  it("still writes a turn's user line that arrives after the hang-up", () => {
    const closedCall = run([...SAID, { type: "hang_up" }]).state;
    const { commands } = run([frame({ type: "transcript", turn_id: "c-1", text: "ok thanks, bye" })], closedCall);
    expect(commands).toEqual([{ type: "thread", turnId: "c-1", event: { type: "user", text: "ok thanks, bye" } }]);
  });

  it("closes a call the server ended for ten quiet minutes as a hang-up, with no error", () => {
    const { state, commands } = run([...SAID, frame({ type: "error", code: "idle", ends_call: true })]);
    expect(commands.at(-1)).toEqual({ type: "close", gate: null });
    expect(state.phase).toBe("closed");
  });

  it("lets the last reply finish when the month's minutes ran out with it, then hangs up", () => {
    const spoken = run([...SAID, audio(0, "Bye."), { type: "clip_started", turnId: "c-1", first: true, at: 1_500 }]).state;
    const { commands } = run([turnEnd("c-1", 0), { type: "drained", turnId: "c-1" }], spoken);
    expect(commands.at(-1)).toEqual({ type: "close", gate: "limit" });
  });

  it("stops listening on mute and starts again on unmute", () => {
    const listening = run([{ type: "ready" }]).state;
    const muted = run([{ type: "mute", muted: true }], listening);
    expect(muted.commands).toEqual([{ type: "stop_listening" }]);
    // Muted, a turn's end listens to nothing.
    expect(run([{ type: "no_speech" }], muted.state).commands).toEqual([]);
    expect(run([{ type: "mute", muted: false }], muted.state).commands).toEqual([{ type: "listen", mode: "listening" }]);
  });

  it("ends the call with the connection's line when the socket drops, and quietly on a hang-up", () => {
    expect(run([{ type: "ready" }, { type: "dropped" }]).commands.at(-1)).toEqual({ type: "close", gate: "connect_failed" });
    expect(run([{ type: "ready" }, { type: "hang_up" }]).commands.at(-1)).toEqual({ type: "close", gate: null });
  });

  it("names each call's turns apart", () => {
    expect(run(SAID, liveCallStart("a")).state.turnId).not.toBe(run(SAID, liveCallStart("b")).state.turnId);
  });
});
