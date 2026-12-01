import { keepLeaseRenewed, LIVE_TALK_RENEW_EVERY_MS } from "@/features/speech/model/liveTalkLease";
import { liveTalkCallEnds, liveTalkCallErrorKey, type LiveTalkGate } from "@/features/speech/model/liveTalkLogic";

/** A refusal as the API client throws it: a status and the server's code. */
function refusal(status: number, code: string | null): Error {
  return Object.assign(new Error("refused"), { status, code });
}

async function flush(): Promise<void> {
  for (let i = 0; i < 10; i += 1) await Promise.resolve();
}

describe("a live talk call's lease", () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it("is renewed every minute while the call runs, and not after it stops", async () => {
    const renew = jest.fn(async () => ({ seconds_left: 150 }));
    const stop = keepLeaseRenewed(renew, jest.fn());
    jest.advanceTimersByTime(LIVE_TALK_RENEW_EVERY_MS * 3);
    await flush();
    expect(renew).toHaveBeenCalledTimes(3);
    stop();
    jest.advanceTimersByTime(LIVE_TALK_RENEW_EVERY_MS * 3);
    expect(renew).toHaveBeenCalledTimes(3);
  });

  it.each<[Error, LiveTalkGate, string]>([
    [refusal(403, "live_talk_session_ended"), "session_ended", "chat.live_talk_session_ended"],
    [refusal(429, "user_spend_cap"), "spent", "chat.user_spend_cap"],
    [refusal(429, "voice_spend_cap"), "paused", "chat.live_talk_paused"],
    [refusal(403, "not_in_plan"), "upgrade", "chat.live_talk_failed"],
  ])("ends the call once on a refusal no renewal gets past (%s)", async (error, gate, key) => {
    const renew = jest.fn(async () => {
      throw error;
    });
    const onEnded = jest.fn();
    keepLeaseRenewed(renew, onEnded);
    jest.advanceTimersByTime(LIVE_TALK_RENEW_EVERY_MS);
    await flush();
    jest.advanceTimersByTime(LIVE_TALK_RENEW_EVERY_MS * 2);
    await flush();
    expect(onEnded).toHaveBeenCalledTimes(1);
    expect(onEnded).toHaveBeenCalledWith(gate);
    expect(renew).toHaveBeenCalledTimes(1);
    // The call hangs up, in that refusal's translated words.
    const event = { type: "error" as const, fatal: true, gate };
    expect(liveTalkCallEnds(event)).toBe(true);
    expect(liveTalkCallErrorKey(event)).toBe(key);
  });

  it("keeps the call on a rate limit or a network failure: the next renewal tries again", async () => {
    const renew = jest
      .fn<Promise<unknown>, []>()
      .mockRejectedValueOnce(refusal(429, "speech_rate_limited"))
      .mockRejectedValueOnce(new TypeError("Network request failed"))
      .mockResolvedValue({ seconds_left: 150 });
    const onEnded = jest.fn();
    keepLeaseRenewed(renew, onEnded);
    for (let i = 0; i < 3; i += 1) {
      jest.advanceTimersByTime(LIVE_TALK_RENEW_EVERY_MS);
      await flush();
    }
    expect(renew).toHaveBeenCalledTimes(3);
    expect(onEnded).not.toHaveBeenCalled();
  });
});
