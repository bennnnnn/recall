import { liveTalkFromMenu } from "@/features/chat/model/liveTalkFromMenu";

describe("the ⋮ menu's Live talk", () => {
  const open = jest.fn();
  const offlineTap = jest.fn();
  const idle = { busy: false, voiceActive: false, offline: false };

  it("opens a call in an idle chat", () => {
    expect(liveTalkFromMenu(open, offlineTap, idle)).toBe(open);
  });

  it("says why offline instead of opening a call", () => {
    expect(liveTalkFromMenu(open, offlineTap, { ...idle, offline: true })).toBe(offlineTap);
  });

  // A reply streaming, a send under way or a call already open: no second thing over it.
  it("is not offered while the chat is busy", () => {
    expect(liveTalkFromMenu(open, offlineTap, { ...idle, busy: true })).toBeUndefined();
    expect(liveTalkFromMenu(open, offlineTap, { ...idle, busy: true, offline: true })).toBeUndefined();
  });

  // The call would hide the take's Send and ✕ and leave its mic running.
  it("is not offered during a mic take", () => {
    expect(liveTalkFromMenu(open, offlineTap, { ...idle, voiceActive: true })).toBeUndefined();
  });
});
