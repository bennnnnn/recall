import {
  formatScrollAwayBadge,
  getScrollThresholds,
  grewFromReaderTap,
  isTap,
  opensChat,
  resolveScrollAtBottom,
  resolveListAnchor,
  shouldScrollToEndWhenPinned,
  TAP_GROWTH_MS,
  replySettling,
  REPLY_SETTLE_MS,
} from "@/features/chat/model/scrollLogic";
import type { Message } from "@/lib/api";

describe("chatScrollLogic", () => {
  it("getScrollThresholds scales with viewport and composer pad", () => {
    const small = getScrollThresholds({
      viewportHeight: 400,
      windowHeight: 800,
      listBottomPad: 0,
    });
    expect(small.hideAtBottom).toBe(64);
    expect(small.showWhenAway).toBeGreaterThanOrEqual(280);

    const padded = getScrollThresholds({
      viewportHeight: 400,
      windowHeight: 800,
      listBottomPad: 600,
    });
    expect(padded.showWhenAway).toBeGreaterThan(small.showWhenAway);
  });

  it("resolveScrollAtBottom hysteresis keeps prior state in dead zone", () => {
    expect(
      resolveScrollAtBottom({
        distanceFromBottom: 10,
        hideAtBottom: 64,
        showWhenAway: 280,
        currentlyAtBottom: false,
      }),
    ).toBe(true);
    expect(
      resolveScrollAtBottom({
        distanceFromBottom: 400,
        hideAtBottom: 64,
        showWhenAway: 280,
        currentlyAtBottom: true,
      }),
    ).toBe(false);
    expect(
      resolveScrollAtBottom({
        distanceFromBottom: 150,
        hideAtBottom: 64,
        showWhenAway: 280,
        currentlyAtBottom: true,
      }),
    ).toBe(true);
    expect(
      resolveScrollAtBottom({
        distanceFromBottom: 150,
        hideAtBottom: 64,
        showWhenAway: 280,
        currentlyAtBottom: false,
      }),
    ).toBe(false);
  });

  it("formatScrollAwayBadge caps at 9+", () => {
    expect(formatScrollAwayBadge(0)).toBeNull();
    expect(formatScrollAwayBadge(3)).toBe("3");
    expect(formatScrollAwayBadge(10)).toBe("9+");
  });

  it("shouldScrollToEndWhenPinned skips short threads that still fit", () => {
    expect(shouldScrollToEndWhenPinned(0)).toBe(false);
    expect(shouldScrollToEndWhenPinned(12)).toBe(true);
  });

  it("keeps a short thread at the top and opens a tall thread on the latest message once", () => {
    expect(
      resolveListAnchor({
        contentHeight: 420,
        viewportHeight: 700,
        scrollOffset: 180,
        atBottom: true,
        pinnedOverflow: false,
      }),
    ).toEqual({ action: "top", pinnedOverflow: false });
    expect(
      resolveListAnchor({
        contentHeight: 420,
        viewportHeight: 700,
        scrollOffset: 0,
        atBottom: true,
        pinnedOverflow: false,
      }),
    ).toEqual({ action: "none", pinnedOverflow: false });
    expect(
      resolveListAnchor({
        contentHeight: 1400,
        viewportHeight: 700,
        scrollOffset: 0,
        atBottom: true,
        pinnedOverflow: false,
      }),
    ).toEqual({ action: "end", pinnedOverflow: true });
    expect(
      resolveListAnchor({
        contentHeight: 1600,
        viewportHeight: 700,
        scrollOffset: 700,
        atBottom: true,
        pinnedOverflow: true,
      }),
    ).toEqual({ action: "none", pinnedOverflow: true });
  });

  it.each([
    ["another chat", "chat-a", "chat-b", 6, 9, false, true],
    ["a chat from home", null, "chat-b", 0, 9, false, true],
    ["the open chat's messages after its load", "chat-b", "chat-b", 0, 9, false, true],
    ["a new chat taking its id under its first message", null, "chat-c", 1, 1, false, false],
    ["a new chat's first message", null, null, 0, 1, false, false],
    ["more messages in the open chat", "chat-b", "chat-b", 9, 10, false, false],
    ["another chat while the last one's reply streams", "chat-a", "chat-b", 6, 9, true, true],
    ["the open chat's load while its own reply streams", "chat-b", "chat-b", 0, 9, true, false],
    ["a chat with no messages yet", "chat-a", "chat-b", 6, 0, false, false],
  ] as const)("opensChat: %s", (_case, previousChatId, chatId, previousCount, count, streamActive, expected) => {
    expect(opensChat({ previousChatId, chatId, previousCount, count, streamActive })).toBe(expected);
  });
});

describe("a reader's tap", () => {
  it("is a touch that lifts where it landed, either way", () => {
    expect(isTap({ x: 100, y: 300 }, { x: 104, y: 306 })).toBe(true);
    expect(isTap({ x: 100, y: 300 }, { x: 100, y: 340 })).toBe(false);
    expect(isTap({ x: 100, y: 300 }, { x: 40, y: 300 })).toBe(false);
  });

  it("owns the growth just after it, with no message added and nothing streaming", () => {
    const tap = { at: 1000, messages: 4 };
    const now = 1000 + TAP_GROWTH_MS;
    expect(grewFromReaderTap({ tap, now, messages: 4, streaming: false })).toBe(true);
    expect(grewFromReaderTap({ tap, now: now + 1, messages: 4, streaming: false })).toBe(false);
    expect(grewFromReaderTap({ tap, now, messages: 5, streaming: false })).toBe(false);
    expect(grewFromReaderTap({ tap, now, messages: 4, streaming: true })).toBe(false);
    expect(grewFromReaderTap({ tap: null, now, messages: 4, streaming: false })).toBe(false);
  });
});

describe("replySettling", () => {
  const ended = 1_000_000;
  const reply = (fields: Partial<Message> = {}): Message =>
    ({ id: "m", role: "assistant", content: "A", model: null, created_at: "t", ...fields }) as Message;

  it.each([
    ["follow-ups owed", reply(), ended + 3000, true],
    ["follow-ups came", reply({ related_prompts: ["Why?"] }), ended + 3000, false],
    ["none, said so", reply({ related_prompts: [] }), ended + 3000, false],
    ["owed past the wait", reply(), ended + REPLY_SETTLE_MS, false],
    ["photo on its way", reply({ related_prompts: [], photo_pending_until: ended + 20_000 }), ended + 15_000, true],
    ["photo's wait over", reply({ related_prompts: [], photo_pending_until: ended + 20_000 }), ended + 20_000, false],
    ["the user's own line", { ...reply(), role: "user" } as Message, ended + 1000, false],
    ["no message", undefined, ended + 1000, false],
  ])("%s", (_case, last, now, settling) => {
    expect(replySettling(last, now, ended)).toBe(settling);
  });
});
