import { isSendEcho, SEND_ECHO_MS } from "../composerSendEcho";

const SENT = { text: "I’m in indianapolis", at: 1_000 };

describe("isSendEcho", () => {
  it.each([
    // Seen in the Simulator: the whole message, its last word corrected, came back.
    "I'm in Indianapolis",
    // And the half the keyboard remembered, then sent with the next message.
    "I'm in ",
    "I’m in indianapolis",
    "i'm",
  ])("drops the keyboard giving back %p", (text) => {
    expect(isSendEcho(SENT, text, SENT.at + 200)).toBe(true);
  });

  it("drops a whole message with a word autocorrect fixed", () => {
    const sent = { text: "thx for teh help", at: 0 };
    expect(isSendEcho(sent, "thx for the help", 100)).toBe(true);
  });

  // Review of #3154: a one- or two-word message could never pass with a word corrected
  // (60% of 1 or 2 is all of them), so its fix was sent again with the next message.
  it.each([
    ["thanx", "Thanks"],
    ["thx teh", "thx the"],
    ["teh", "The"],
    ["recieve", "receive"],
    ["im here", "I'm here"],
  ])("drops a short message %p given back fixed as %p", (sent, text) => {
    expect(isSendEcho({ text: sent, at: 0 }, text, 100)).toBe(true);
  });

  it.each([
    ["ok", "yes"],
    ["thanks", "hello"],
    ["see you", "see ya later"],
    ["see you", "call me"],
    ["hi", "ok"],
  ])("keeps a short message %p followed by a new one %p", (sent, text) => {
    expect(isSendEcho({ text: sent, at: 0 }, text, 100)).toBe(false);
  });

  it.each([
    ["once the moment has passed", "I'm in Indianapolis", SEND_ECHO_MS + 1],
    ["a new message", "hello there", 200],
    ["more than was sent", "I'm in indianapolis and it's raining", 200],
    ["a different message of the same length", "what about tomorrow then", 200],
    ["an empty field", "", 200],
  ])("keeps %s", (_label, text, after) => {
    expect(isSendEcho(SENT, text, SENT.at + after)).toBe(false);
  });

  // Review of 2026-12-20: a part of the sent message's first word was taken for its echo,
  // so the first letter of the next message vanished ("I mean" became " mean").
  it.each(["i", "I", "I’", "I'm i"])("keeps a part of a word, which is the user typing (%p)", (text) => {
    expect(isSendEcho(SENT, text, SENT.at + 200)).toBe(false);
  });

  // Review of #3160: after a one-word send, its first letter typed again read as a fix.
  it.each([
    ["hey", "h"],
    ["ok", "o"],
    ["thx teh", "thx t"],
  ])("keeps the first letter of a sent word typed again (%p, then %p)", (sent, text) => {
    expect(isSendEcho({ text: sent, at: 0 }, text, 100)).toBe(false);
  });

  // Review of #3160: a fix that cuts a word down to its start ("yess" → "Yes") is the
  // keyboard's; only a one-letter start can be the user's (each kept key ends the window).
  it.each([
    ["yess", "Yes"],
    ["okk", "Ok"],
    ["thankss", "Thanks"],
    ["helloo", "Hello"],
    ["yes", "ye"],
  ])("drops a fix that cuts a sent word to its start (%p, then %p)", (sent, text) => {
    expect(isSendEcho({ text: sent, at: 0 }, text, 100)).toBe(true);
  });

  // Review of #3160: the edit distance ran on whole tokens; a 32,000-letter one took over a
  // minute on the JS thread. A word past any a keyboard corrects is never measured.
  it("never measures a token longer than a corrected word", () => {
    const sent = `${"a".repeat(31_997)}b`;
    const echo = `${"a".repeat(31_997)}c`;
    expect(isSendEcho({ text: sent, at: 0 }, echo, 100)).toBe(false);
  });

  it("keeps everything when nothing was cleared", () => {
    expect(isSendEcho(null, "I'm in Indianapolis", 0)).toBe(false);
  });
});
