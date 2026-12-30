import {
  liveTalkCodeGate,
  liveTalkErrorGate,
  liveTalkGate,
  liveTalkGateMessageKey,
  liveTalkMuteA11yKey,
  liveTalkStopA11yKey,
  liveTalkOrbA11yKey,
  liveTalkOrbMode,
  liveTalkPhaseA11yKey,
  liveTalkShouldAttachSession,
  liveTalkShouldCloseOnAppState,
  liveTalkShouldCloseOnChatChange,
  type LiveTalkStatus,
} from "@/features/speech/model/liveTalkLogic";

const proReady: LiveTalkStatus = { enabled: true, entitled: true, remaining: 12, limit: 30 };

describe("liveTalkGate", () => {
  it("opens upgrade when free (limit 0)", () => {
    expect(liveTalkGate({ enabled: true, entitled: false, remaining: 0, limit: 0 })).toBe("upgrade");
  });

  it("opens limit when Pro is exhausted", () => {
    expect(liveTalkGate({ enabled: true, entitled: true, remaining: 0, limit: 30 })).toBe("limit");
  });

  it("says live talk is off when the server has it switched off", () => {
    expect(liveTalkGate({ ...proReady, enabled: false, entitled: false })).toBe("off");
  });

  it("allows a remaining Pro turn", () => {
    expect(liveTalkGate(proReady)).toBe("ok");
  });

  it("says the month's minutes are used when less than the least a call needs is left", () => {
    const status: LiveTalkStatus = {
      enabled: true,
      entitled: true,
      remaining: 0,
      limit: 60,
      remaining_seconds: 30,
      limit_seconds: 3600,
      min_session_seconds: 60,
    };
    expect(liveTalkGate(status)).toBe("limit");
    expect(liveTalkGate({ ...status, remaining: 1, remaining_seconds: 90 })).toBe("ok");
  });
});

describe("the call's lifecycle checks", () => {
  it("drops a call when close or a newer open bumped the generation", () => {
    expect(liveTalkShouldAttachSession(1, 1)).toBe(true);
    expect(liveTalkShouldAttachSession(1, 2)).toBe(false);
  });

  it("closes only when the bound chat is left", () => {
    expect(liveTalkShouldCloseOnChatChange(null, "a")).toBe(false);
    expect(liveTalkShouldCloseOnChatChange("a", "a")).toBe(false);
    expect(liveTalkShouldCloseOnChatChange("a", "b")).toBe(true);
  });

  it("closes in the background, not through iOS's inactive moments", () => {
    expect(liveTalkShouldCloseOnAppState("background")).toBe(true);
    expect(liveTalkShouldCloseOnAppState("inactive")).toBe(false);
    expect(liveTalkShouldCloseOnAppState("active")).toBe(false);
  });
});

describe("liveTalkErrorGate", () => {
  it.each([
    [{ status: 403, code: "not_in_plan" }, "upgrade"],
    [{ status: 403, code: "consent_required" }, "consent"],
    [{ status: 403, code: "forbidden" }, "connect_failed"],
    [{ status: 429, code: "live_talk_minutes_used" }, "limit"],
    [{ status: 429, code: "speech_rate_limited" }, "rate_limited"],
    [{ status: 429 }, "rate_limited"],
    [{ status: 429, code: "voice_spend_cap" }, "paused"],
    [{ status: 429, code: "user_spend_cap" }, "spent"],
    [{ status: 404, code: "not_available" }, "off"],
    [{ status: 503 }, "outage"],
    [{ code: "chat_not_found" }, "no_chat"],
  ])("keys %j on its code and status", (error, gate) => {
    expect(liveTalkErrorGate(error)).toBe(gate);
  });

  it.each([
    [new TypeError("Network request failed")],
    [Object.assign(new Error("connect_timeout"), { code: "connect_timeout" })],
    [Object.assign(new Error("Request canceled"), { name: "AbortError" })],
  ])("says a failed connection %j is worth another try", (error) => {
    expect(liveTalkErrorGate(error)).toBe("connect_failed");
  });

  it("maps a microphone with no audio to its own gate and line", () => {
    expect(liveTalkErrorGate(new Error("microphone_unavailable"))).toBe("mic_unavailable");
    expect(liveTalkGateMessageKey("mic_unavailable")).toBe("chat.live_talk_mic_unavailable");
  });

  it.each([
    [{ name: "SecurityError", message: "Permission denied." }],
    [{ name: "NotAllowedError", message: "The request is not allowed" }],
  ])("maps a denied microphone %j to the mic-permission gate", (error) => {
    expect(liveTalkErrorGate(error)).toBe("mic_permission");
  });

  it("never reads an API refusal as a microphone denial", () => {
    expect(liveTalkErrorGate({ status: 403, code: "not_in_plan", message: "Live talk is not allowed on your plan" })).toBe(
      "upgrade",
    );
  });

  it("keys a socket's error code on the same gates, an unknown one as a failed connection", () => {
    expect(liveTalkCodeGate("live_talk_minutes_used")).toBe("limit");
    expect(liveTalkCodeGate("unavailable")).toBe("outage");
    expect(liveTalkCodeGate("unauthorized")).toBe("connect_failed");
  });

  it("has a line for every gate it says", () => {
    expect(liveTalkGateMessageKey("limit")).toBe("chat.live_talk_limit_body");
    expect(liveTalkGateMessageKey("connect_failed")).toBe("chat.live_talk_connect_failed");
    expect(liveTalkGateMessageKey("outage")).toBe("common.service_unavailable");
    // A chat deleted elsewhere: the plain failure, never the "update the app" line.
    expect(liveTalkGateMessageKey("no_chat")).toBe("chat.live_talk_failed");
  });
});

describe("Live Talk screen-reader labels (S7.13)", () => {
  it("gives listening, thinking and speaking distinct labels, and idle the feature name", () => {
    const keys = (["recording", "thinking", "speaking"] as const).map(liveTalkOrbA11yKey);
    expect(new Set(keys).size).toBe(3);
    expect(liveTalkOrbA11yKey("idle")).toBe("chat.live_talk_a11y");
  });

  it("announces every phase but idle, and says what stop does while thinking or speaking", () => {
    expect(liveTalkPhaseA11yKey("idle")).toBeNull();
    expect(liveTalkPhaseA11yKey("thinking")).toBe("chat.live_talk_thinking_a11y");
    expect(liveTalkStopA11yKey("thinking")).toBe("chat.live_talk_cancel_a11y");
    expect(liveTalkStopA11yKey("speaking")).toBe("chat.live_talk_interrupt_a11y");
    expect(liveTalkStopA11yKey("recording")).toBeNull();
  });

  it("labels mute by what a tap does", () => {
    expect(liveTalkMuteA11yKey(false)).toBe("chat.live_talk_mute_a11y");
    expect(liveTalkMuteA11yKey(true)).toBe("chat.live_talk_unmute_a11y");
  });
});

describe("liveTalkOrbMode", () => {
  it("maps listen vs speak without using on-screen copy", () => {
    expect(liveTalkOrbMode("recording")).toBe("listen");
    expect(liveTalkOrbMode("speaking")).toBe("speak");
    expect(liveTalkOrbMode("thinking")).toBe("think");
    expect(liveTalkOrbMode("connecting")).toBe("think");
    expect(liveTalkOrbMode("idle")).toBe("idle");
  });
});
