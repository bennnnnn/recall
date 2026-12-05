import type { Message } from "@/lib/api";
import { initialChatTurnState, type ChatTurnCommand, type ChatTurnEvent, type ChatTurnState } from "@/features/chat/model/chatTurnCore";
import { reduceChatTurn } from "@/features/chat/model/chatTurnState";
import {
  awaitedReplyOf,
  droppedTurnState,
  duplicateTurnPollMs,
  knownServerIds,
  OPENED_TURN_POLLS,
  OPENED_TURN_RECENT_MS,
} from "@/features/chat/model/turnReconcile";

/**
 * The user sent, opened another chat while the reply streamed (the connection drops, the
 * server finishes and saves it), and came back before it was saved: the page read ends on
 * their question. The reply is followed with the typing bubble until it lands, quietly
 * given up when it does not.
 */
const NOW = Date.parse("2026-12-04T12:00:00Z");
const id = (n: number) => `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`;
const at = (msAgo: number) => new Date(NOW - msAgo).toISOString();
const msg = (messageId: string, role: Message["role"], createdAt = at(5_000)): Message => ({
  id: messageId, role, content: messageId, model: null, created_at: createdAt,
});
const earlier = [msg(id(1), "user", at(600_000)), msg(id(2), "assistant", at(590_000))];
const question = msg(id(3), "user");

function play(state: ChatTurnState, events: ChatTurnEvent[], start: Message[]) {
  let current = state;
  let list = start;
  const commands: ChatTurnCommand[] = [];
  for (const event of events) {
    const step = reduceChatTurn(current, event, NOW);
    current = step.state;
    for (const command of step.commands) {
      if (command.type === "messages") list = command.update(list);
      commands.push(command);
    }
  }
  return { state: current, messages: list, commands, of: <T extends ChatTurnCommand["type"]>(type: T) =>
    commands.filter((command): command is Extract<ChatTurnCommand, { type: T }> => command.type === type) };
}

const idle = (over: Partial<ChatTurnState> = {}): ChatTurnState => ({ ...initialChatTurnState("chat-1", 0), ...over });
const followOpened: ChatTurnEvent = { type: "follow_opened_turn", messageId: id(3) };

describe("awaitedReplyOf", () => {
  it("names the user's saved message that ends the page, sent moments ago", () => {
    expect(awaitedReplyOf([...earlier, question], NOW)).toBe(id(3));
  });

  it.each([
    ["an answered turn", [...earlier]],
    ["an empty page", []],
    ["a bubble this view painted (no server id)", [...earlier, msg("local-1", "user")]],
    ["a question older than the window", [...earlier, msg(id(3), "user", at(OPENED_TURN_RECENT_MS + 1))]],
    ["a row with no readable time", [...earlier, msg(id(3), "user", "t")]],
    // Review of #2838: a phone clock far behind the server's read every recent hour as now.
    ["a row from far ahead of the phone's clock", [...earlier, msg(id(3), "user", at(-(OPENED_TURN_RECENT_MS + 1)))]],
  ])("names nothing for %s", (_label, page) => {
    expect(awaitedReplyOf(page, NOW)).toBeNull();
  });
});

describe("follow_opened_turn", () => {
  it("shows the typing bubble and follows the reply for about a minute", () => {
    const run = play(idle(), [followOpened], [...earlier, question]);
    expect(run.state.phase).toBe("streaming");
    expect(run.messages.at(-1)).toMatchObject({ id: "streaming", role: "assistant", content: "" });
    const [follow] = run.of("follow_dropped_turn");
    expect(follow.follow).toEqual({ via: "opened", messageId: id(3) });
    expect(follow.polls).toBe(OPENED_TURN_POLLS);
    const total = Array.from({ length: OPENED_TURN_POLLS }, (_, poll) => follow.pollMs?.(poll) ?? 0).reduce((a, b) => a + b, 0);
    expect(total).toBeGreaterThanOrEqual(30_000);
    expect(total).toBeLessThanOrEqual(90_000);
    expect(follow.pollMs?.(0)).toBe(duplicateTurnPollMs(0));
  });

  it("is ignored while a turn of this view is under way", () => {
    const run = play(idle({ phase: "streaming" }), [followOpened], [...earlier, question]);
    expect(run.of("follow_dropped_turn")).toEqual([]);
    expect(run.messages).toEqual([...earlier, question]);
  });

  it("settles with the server's page when the reply lands", () => {
    const followed = play(idle(), [followOpened], [...earlier, question]);
    const [follow] = followed.of("follow_dropped_turn");
    const page = [...earlier, question, msg(id(4), "assistant")];
    const landed = play(followed.state, [{ type: "dropped_turn", follow: follow.follow, result: { state: "answered", page } }], followed.messages);
    expect(landed.state.phase).toBe("idle");
    expect(landed.messages).toEqual(page);
    expect(landed.of("report_error")).toEqual([]);
  });

  it.each(["saved", "missing", "unknown"] as const)("polls that run out (%s) leave the thread as it was, with no error", (state) => {
    const followed = play(idle(), [followOpened], [...earlier, question]);
    const [follow] = followed.of("follow_dropped_turn");
    const gaveUp = play(followed.state, [{ type: "dropped_turn", follow: follow.follow, result: { state, page: null } }], followed.messages);
    expect(gaveUp.state.phase).toBe("idle");
    expect(gaveUp.messages).toEqual([...earlier, question]);
    expect(gaveUp.of("report_error")).toEqual([]);
    expect(gaveUp.of("cue")).toEqual([]);
    expect(gaveUp.state.rejected.size).toBe(0);
  });

  it("Stop ends the wait: the bubble goes and no error is said", () => {
    const followed = play(idle(), [followOpened], [...earlier, question]);
    const stopped = play(followed.state, [{ type: "stop" }], followed.messages);
    expect(stopped.state.phase).toBe("idle");
    expect(stopped.messages).toEqual([...earlier, question]);
    expect(stopped.state.attempt).toBeGreaterThan(followed.state.attempt);
    expect(stopped.of("report_error")).toEqual([]);
    // Review of #2838: this view sent nothing, so nothing of a live turn's Stop runs.
    expect(stopped.of("cue")).toEqual([]);
    expect(stopped.of("outcome")).toEqual([]);
    expect(stopped.of("cancel_socket")).toEqual([]);
    expect(stopped.of("stop_sse")).toEqual([]);
    expect(stopped.state.stoppedStreamedId).toBeNull();
    expect(stopped.state.openedFollow).toBe(false);
  });

  // Review of #2838: a question this view stopped, or the server refused, has no reply coming;
  // reopened, it showed a typing bubble and Stop for a minute.
  it.each([
    ["stopped", { type: "stop" } as ChatTurnEvent],
    ["ended by an error frame", { type: "frame", payload: { type: "error", code: "failed", message: "x" }, ttftTurnId: null } as ChatTurnEvent],
  ])("follows nothing for a question this view %s", (_label, ending) => {
    const ended = play(idle({ phase: "streaming" }), [ending], [...earlier, question]);
    expect(ended.state.unanswered.has("chat-1")).toBe(true);
    const reopened = play(ended.state, [{ type: "view_changed", chatId: "chat-2", session: 0 }, { type: "view_changed", chatId: "chat-1", session: 0 }, followOpened], [...earlier, question]);
    expect(reopened.of("follow_dropped_turn")).toEqual([]);
    expect(reopened.state.phase).toBe("idle");
  });

  // Review of #2838, round 2.
  it("follows again after a regenerate in that chat", () => {
    const ended = play(idle({ phase: "streaming" }), [{ type: "stop" }], [...earlier, question]);
    const regenerated = play(ended.state, [{ type: "regenerate_ui", messages: [...earlier, question] }], [...earlier, question]);
    expect(regenerated.state.unanswered.has("chat-1")).toBe(false);
  });

  it("a late answer of a follow Stop ended leaves the next send's turn alone", () => {
    const followed = play(idle(), [followOpened], [...earlier, question]);
    const [follow] = followed.of("follow_dropped_turn");
    const next = play(followed.state, [{ type: "stop" }, { type: "send", content: "again", clientMessageId: "c-3" }], followed.messages);
    expect(next.state.phase).not.toBe("idle");
    const late = play(next.state, [{ type: "dropped_turn", follow: follow.follow, result: { state: "saved", page: null } }], next.messages);
    expect(late.state.phase).toBe(next.state.phase);
    expect(late.messages).toEqual(next.messages);
  });

  it("a real turn's Stop after a settled follow cancels it on the server", () => {
    const followed = play(idle(), [followOpened], [...earlier, question]);
    const [follow] = followed.of("follow_dropped_turn");
    const page = [...earlier, question, msg(id(4), "assistant")];
    const landed = play(followed.state, [{ type: "dropped_turn", follow: follow.follow, result: { state: "answered", page } }], followed.messages);
    const stopped = play(landed.state, [{ type: "send", content: "next", clientMessageId: "c-4" }, { type: "stop" }], landed.messages);
    expect(stopped.of("cancel_socket")).toHaveLength(1);
  });

  it("follows again after this view's next send in that chat", () => {
    const ended = play(idle({ phase: "streaming" }), [{ type: "stop" }], [...earlier, question]);
    const sent = play(ended.state, [{ type: "send", content: "again", clientMessageId: "c-2" }], [...earlier, question]);
    expect(sent.state.unanswered.has("chat-1")).toBe(false);
  });

  it("reads the question on screen as the one awaited, so its reply counts as answered", () => {
    // Every server row on screen is known, but the awaited question is taken back out of that set.
    const known = knownServerIds([...earlier, question]);
    expect(droppedTurnState([...earlier, question, msg(id(4), "assistant")], known)).toBe("missing");
    known.delete(id(3));
    expect(droppedTurnState([...earlier, question, msg(id(4), "assistant")], known)).toBe("answered");
    expect(droppedTurnState([...earlier, question], known)).toBe("saved");
  });
});
