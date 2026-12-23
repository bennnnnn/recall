import { isPadMathDraft, notePadMathDraft } from "@/features/chat/model/padMathDrafts";
import {
  COMPOSER_NEW_THREAD_KEY,
  adoptNewComposerThread,
  clearAllComposerDrafts,
  composerThreadKey,
  takeThreadDraft,
  shouldRestoreFailedSend,
  stashFailedSendDraft,
  joinWaitingWords,
} from "@/features/chat/model/composerThreadDraft";

describe("composerThreadKey", () => {
  it("uses the route chat id when present", () => {
    expect(composerThreadKey("chat-1")).toBe("chat-1");
  });

  it("uses the New Chat slot when the route has no chat", () => {
    expect(composerThreadKey(undefined)).toBe(COMPOSER_NEW_THREAD_KEY);
    expect(composerThreadKey(null)).toBe(COMPOSER_NEW_THREAD_KEY);
    expect(composerThreadKey("")).toBe(COMPOSER_NEW_THREAD_KEY);
  });
});

describe("takeThreadDraft", () => {
  it("is a no-op when the thread did not change", () => {
    const drafts = new Map<string, string>();
    expect(takeThreadDraft(drafts, "a", "a", "hello")).toBe("hello");
    expect(drafts.size).toBe(0);
  });

  it("retains only the 50 most recent nonempty drafts and can open the oldest at capacity", () => {
    const drafts = new Map<string, string>();
    for (let i = 0; i < 500; i++) takeThreadDraft(drafts, String(i), "other", "");
    expect(drafts.size).toBe(0);
    for (let i = 0; i < 100; i++) takeThreadDraft(drafts, String(i), "other", String(i));
    expect(drafts.size).toBe(50);
    expect(takeThreadDraft(drafts, "next", "50", "more")).toBe("50");
    expect(drafts.size).toBe(50);
  });

  it("saves the leaving draft and restores the next thread", () => {
    const drafts = new Map<string, string>([["b", "from b"]]);
    expect(takeThreadDraft(drafts, "a", "b", "from a")).toBe("from b");
    expect(drafts.get("a")).toBe("from a");
  });

  it("restores empty when the next thread has no saved draft", () => {
    const drafts = new Map<string, string>();
    expect(takeThreadDraft(drafts, "a", "b", "from a")).toBe("");
    expect(drafts.get("a")).toBe("from a");
  });

  // The file keeps the newest fifty in this order: a rewrite kept its first place, and left first.
  it("moves the thread it writes to the end, the most recently written", () => {
    const drafts = new Map<string, string>([["a", "first"], ["b", "second"]]);
    takeThreadDraft(drafts, "a", "c", "first, again");
    stashFailedSendDraft(drafts, "b", "second");
    expect([...drafts.keys()]).toEqual(["a", "b"]);
    takeThreadDraft(drafts, "a", "b", "first, once more");
    expect([...drafts.keys()]).toEqual(["b", "a"]);
  });
});

describe("adoptNewComposerThread", () => {
  it("moves New Chat onto the created id without swapping the visible text", () => {
    const drafts = new Map<string, string>();
    expect(
      adoptNewComposerThread(drafts, COMPOSER_NEW_THREAD_KEY, "created", "follow-up"),
    ).toBe("created");
    expect(drafts.has(COMPOSER_NEW_THREAD_KEY)).toBe(false);
    expect(drafts.get("created")).toBe("follow-up");
  });

  it("does not steal another thread if the user left New Chat during create", () => {
    const drafts = new Map<string, string>([["other", "keep me"]]);
    expect(
      adoptNewComposerThread(drafts, "other", "created", "typed on other"),
    ).toBe("other");
    expect(drafts.get("created")).toBeUndefined();
    expect(drafts.get("other")).toBe("keep me");
  });
});

describe("shouldRestoreFailedSend", () => {
  it("restores into an empty composer", () => {
    expect(shouldRestoreFailedSend("", "hello")).toBe(true);
    expect(shouldRestoreFailedSend("   ", "hello")).toBe(true);
  });

  it("restores when the composer still shows the sent text", () => {
    expect(shouldRestoreFailedSend("hello", "hello")).toBe(true);
  });

  it("does not replace a newer draft", () => {
    expect(shouldRestoreFailedSend("follow-up", "hello")).toBe(false);
  });
});

describe("stashFailedSendDraft", () => {
  it("writes the failed text when the thread slot is empty", () => {
    const drafts = new Map<string, string>();
    stashFailedSendDraft(drafts, "a", "hello");
    expect(drafts.get("a")).toBe("hello");
  });

  it("does not overwrite a newer draft on that thread", () => {
    const drafts = new Map<string, string>([["a", "follow-up"]]);
    stashFailedSendDraft(drafts, "a", "hello");
    expect(drafts.get("a")).toBe("follow-up");
  });

  // Review 1 of #3132: a message that waited offline, its chat left while the next was typed,
  // was dropped behind that newer draft. Its words exist nowhere else: both are kept.
  it("joins words that exist nowhere else to a newer draft, once", () => {
    const drafts = new Map<string, string>([["a", "follow-up"]]);
    stashFailedSendDraft(drafts, "a", "hello", true);
    expect(drafts.get("a")).toBe("hello\n\nfollow-up");
    stashFailedSendDraft(drafts, "a", "hello", true);
    expect(drafts.get("a")).toBe("hello\n\nfollow-up");
  });
});

describe("clearAllComposerDrafts", () => {
  it("drops every thread slot including New Chat", () => {
    const drafts = new Map<string, string>([
      [COMPOSER_NEW_THREAD_KEY, "account A secret"],
      ["chat-1", "other thread"],
    ]);
    clearAllComposerDrafts(drafts);
    expect(drafts.size).toBe(0);
  });
});


it("preserves keyboard maths when a cancelled wait joins newer text here or in another chat", () => {
  const math = "x^{12}";
  notePadMathDraft(math);
  expect(isPadMathDraft(joinWaitingWords("Here", math))).toBe(true);
  const drafts = new Map([["b", "There"]]);
  stashFailedSendDraft(drafts, "b", math, true);
  expect(drafts.get("b")).toBe("x^{12}\n\nThere");
  expect(isPadMathDraft(drafts.get("b")!)).toBe(true);
});
