import { liveTalkFromMenu } from "@/features/chat/model/liveTalkFromMenu";

describe("the ⋮ menu's Live talk", () => {
  const open = jest.fn();
  const offlineTap = jest.fn();
  const idle = {
    streaming: false, callUp: false, historyPending: false, sendPhase: "idle", attachPicking: false,
    voiceRecording: false, voiceTranscribing: false, offline: false,
  };

  it("opens a call in an idle chat", () => {
    expect(liveTalkFromMenu(open, offlineTap, idle)).toEqual({ onPress: open, disabled: false });
  });

  it("goes to the offline card offline instead of opening a call", () => {
    expect(liveTalkFromMenu(open, offlineTap, { ...idle, offline: true })).toEqual({ onPress: offlineTap, disabled: false });
  });

  it.each([
    ["a reply streams", { streaming: true }],
    ["a call is up", { callUp: true }],
    ["the page loads", { historyPending: true }],
    ["a send is under way", { sendPhase: "uploading" }],
    ["a file is being picked", { attachPicking: true }],
    ["a take records", { voiceRecording: true }],
    ["a take is written out", { voiceTranscribing: true }],
  ])("waits while %s, online or not", (_case, busy) => {
    expect(liveTalkFromMenu(open, offlineTap, { ...idle, ...busy }).disabled).toBe(true);
    expect(liveTalkFromMenu(open, offlineTap, { ...idle, ...busy, offline: true }).disabled).toBe(true);
  });
});
