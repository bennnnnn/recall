import type { Message } from "@/lib/api/types";
import { applyLiveTalkChatEvent } from "@/features/speech/model/liveTalkEvents";

describe("liveTalkEvents", () => {
  it("reconciles an old turn without moving it below the next utterance", () => {
    let rows: Message[] = [];
    for (const id of ["old", "new"]) {
      rows = applyLiveTalkChatEvent(rows, id, { type: "user", text: id });
      rows = applyLiveTalkChatEvent(rows, id, { type: "assistant", text: `${id} reply` });
    }
    const next = applyLiveTalkChatEvent(rows, "old", {
      type: "done",
      user_message: { ...rows[0], id: "saved-user" },
      assistant_message: { ...rows[1], id: "saved-assistant" },
    });
    expect(next.map((row) => row.id)).toEqual([
      "saved-user", "saved-assistant", "local-live-user-new", "local-live-assistant-new",
    ]);
    expect(applyLiveTalkChatEvent([], "old", { type: "done",
      user_message: next[0], assistant_message: next[1] })).toEqual([]);
  });
  // Back in the chat before its turn ends: the page brought the saved question, and the live
  // line stood beside it. The saved turn leaves one of each (review of #3193).
  it("leaves one copy of a saved row the page already brought", () => {
    const saved = (id: string, role: "user" | "assistant"): Message => ({
      id, role, content: id, model: null, created_at: "2026-12-15T00:00:00Z",
    });
    let rows: Message[] = [saved("u0", "user"), saved("a0", "assistant"), saved("u1", "user")];
    rows = applyLiveTalkChatEvent(rows, "t1", { type: "user", text: "u1" });
    rows = applyLiveTalkChatEvent(rows, "t1", { type: "done",
      user_message: saved("u1", "user"), assistant_message: saved("a1", "assistant") });
    expect(rows.map((row) => row.id)).toEqual(["u0", "a0", "u1", "a1"]);
  });

  // The user's line is transcribed beside the reply and often lands after it began.
  it("puts a line that lands after its reply above that reply, not below it", () => {
    let rows: Message[] = [];
    rows = applyLiveTalkChatEvent(rows, "old", { type: "user", text: "Hi" });
    rows = applyLiveTalkChatEvent(rows, "old", { type: "assistant", text: "Hello" });
    rows = applyLiveTalkChatEvent(rows, "t1", { type: "assistant", text: "Paris." });
    rows = applyLiveTalkChatEvent(rows, "t1", { type: "user", text: "What is the capital of France?" });
    expect(rows.map((row) => row.content)).toEqual(["Hi", "Hello", "What is the capital of France?", "Paris."]);
  });

  it("upserts local bubbles then swaps in persisted messages", () => {
    const user: Message = {
      id: "u1",
      role: "user",
      content: "Hi",
      model: null,
      created_at: "2026-01-01T00:00:00Z",
    };
    const assistant: Message = {
      id: "a1",
      role: "assistant",
      content: "Hello",
      model: "everyday-chat",
      created_at: "2026-01-01T00:00:01Z",
    };
    let messages: Message[] = [];
    messages = applyLiveTalkChatEvent(messages, "t1", { type: "user", text: "Hi" });
    messages = applyLiveTalkChatEvent(messages, "t1", { type: "assistant", text: "Hel" });
    messages = applyLiveTalkChatEvent(messages, "t1", { type: "assistant", text: "Hello" });
    expect(messages).toHaveLength(2);
    expect(messages[1]?.content).toBe("Hello");
    messages = applyLiveTalkChatEvent(messages, "t1", {
      type: "done",
      user_message: user,
      assistant_message: assistant,
    });
    expect(messages.map((row) => row.id)).toEqual(["u1", "a1"]);
  });
  it("keeps a turn's local lines when the server saved no rows for it", () => {
    let rows: Message[] = [];
    rows = applyLiveTalkChatEvent(rows, "t1", { type: "user", text: "Hi" });
    rows = applyLiveTalkChatEvent(rows, "t1", { type: "done", user_message: null, assistant_message: null });
    expect(rows.map((row) => row.content)).toEqual(["Hi"]);
  });

  it("adds a saved reply no voice was sent for, right after its user line", () => {
    const shown = applyLiveTalkChatEvent([], "t1", { type: "user", text: "hi" });
    const user = { id: "u1", role: "user" as const, content: "hi", model: null, created_at: "2026-12-17T00:00:00Z" };
    const reply = { id: "a1", role: "assistant" as const, content: "Hello!", model: null, created_at: "2026-12-17T00:00:01Z" };
    const after = applyLiveTalkChatEvent(shown, "t1", { type: "done", user_message: user, assistant_message: reply });
    expect(after.map((row) => row.id)).toEqual(["u1", "a1"]);
  });

  it("takes back words that were never sent, and only those", () => {
    const said = applyLiveTalkChatEvent([], "c-1", { type: "user", text: "How fast is it?" });
    const both = applyLiveTalkChatEvent(said, "c-2", { type: "user", text: "And how" });
    expect(applyLiveTalkChatEvent(both, "c-2", { type: "unsaid" })).toEqual(said);
    expect(applyLiveTalkChatEvent(said, "c-2", { type: "unsaid" })).toBe(said);
  });
});
