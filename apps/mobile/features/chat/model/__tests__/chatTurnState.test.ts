import type { Message } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { resolveChatError } from "@/features/chat/model/errorMessage";
import { initialChatTurnState, headRejectedSend, type ChatTurnCommand, type ChatTurnEvent, type ChatTurnState } from "@/features/chat/model/chatTurnCore";
import { reduceChatTurn } from "@/features/chat/model/chatTurnState";
import { popLastAssistantMessage } from "@/features/chat/model/regenerateLogic";
import type { PendingSend } from "@/features/chat/model/sendLogic";
import type { ChatSsePayload } from "@/features/chat/model/sse";
import { DUPLICATE_TURN_POLLS, duplicateTurnPollMs } from "@/features/chat/model/turnReconcile";
import { ANSWER_PHOTO_WAIT_MS } from "@/features/chat/model/wsConnect";
import type { ChatWsTransport } from "@/features/chat/model/wsTransport";

/**
 * The chat turn over recorded event sequences (code-health audit CLAR-04): each test
 * plays frames and actions through the pure reducer and reads the state, the
 * commands and the message list those commands leave.
 */
const NOW = Date.parse("2026-03-01T12:00:00Z");

function play(state: ChatTurnState, events: ChatTurnEvent[], start: Message[] = []) {
  let current = state;
  let list = start;
  const commands: ChatTurnCommand[] = [];
  for (const event of events) {
    const step = reduceChatTurn(current, event, NOW);
    current = step.state;
    for (const command of step.commands) {
      if (command.type === "messages") list = command.update(list);
      if (command.type === "pop_for_regenerate") list = popLastAssistantMessage(list).messages;
      commands.push(command);
    }
  }
  return { state: current, messages: list, commands, of: <T extends ChatTurnCommand["type"]>(type: T) =>
    commands.filter((command): command is Extract<ChatTurnCommand, { type: T }> => command.type === type) };
}

const frame = (payload: ChatSsePayload, ttftTurnId?: string | null): ChatTurnEvent => ({ type: "frame", payload, ttftTurnId });
const idle = (over: Partial<ChatTurnState> = {}): ChatTurnState => ({ ...initialChatTurnState("chat-1", 0), ...over });
const streaming = (over: Partial<ChatTurnState> = {}) => idle({ phase: "streaming", ...over });
const pending = (over: Partial<PendingSend> = {}): PendingSend => ({
  content: "hello", options: {}, messageId: "local-1", retryingRejected: false, dispatched: true, ...over,
});
const bubble: Message = { id: "streaming", role: "assistant", content: "", model: null, created_at: "t" };
const answer = (id: string, content: string): Message => ({ id, role: "assistant", content, model: null, created_at: "t" });
const cues = (commands: ChatTurnCommand[]) => commands.flatMap((command) => (command.type === "cue" ? [command.cue] : []));
const socket = {} as ChatWsTransport;

describe("frames", () => {
  it("start opens the stream and keeps the local status; after Stop it is ignored", () => {
    const stopped = play(idle({ draft: { content: "", status: "searching" } }), [frame({ type: "start" })]);
    expect(stopped.commands).toEqual([]);

    const run = play(streaming({ buffer: "stale", draft: { content: "", status: "searching", statusDetail: "cats" }, sendingMessageId: "local-1" }),
      [frame({ type: "start" })]);
    expect(cues(run.commands)).toEqual(["activity"]);
    expect(run.state).toMatchObject({ phase: "streaming", buffer: "", sendingMessageId: null, authFallback: null });
    expect(run.state.draft).toEqual({ content: "", status: "searching", statusDetail: "cats" });
    expect(run.messages).toEqual([expect.objectContaining({ id: "streaming" })]);
  });

  it("start marks the send taken by the server and keeps it for a later error", () => {
    const run = play(streaming({ pending: pending() }), [frame({ type: "start" })]);
    expect(run.state.pending).toMatchObject({ messageId: "local-1", accepted: true });
  });

  it("status shows the phase and its detail, and needs a string phase", () => {
    const sources = [{ title: "a", url: "u", snippet: "s" }];
    const run = play(streaming({ buffer: "so far", draft: { content: "", search_sources: sources } }), [
      frame({ type: "status", phase: "searching", detail: "weather" }),
    ]);
    expect(run.state.draft).toEqual({
      content: "so far", search_sources: sources, status: "searching", statusDetail: "weather", statusStartedAt: NOW,
      phases: ["searching"],
    });
    const blank = play(run.state, [frame({ type: "status", phase: "thinking", detail: "" }), frame({ type: "status" })]);
    expect(blank.state.draft).toMatchObject({ status: "thinking", statusDetail: undefined });
    expect(cues(blank.commands)).toEqual(["activity", "activity"]);
  });

  it("keeps every step of the turn on the draft, after a later step or the first token replaced it", () => {
    // The store publishes once a frame: a maths step the composing one replaced in the same
    // frame still tells the chat the reply may draw a figure (useWarmRenderers).
    const run = play(streaming({ draft: { content: "", status: "preparing", phases: ["preparing"] } }), [
      frame({ type: "start" }),
      frame({ type: "status", phase: "calculating" }),
      frame({ type: "status", phase: "composing" }),
      frame({ type: "status", phase: "calculating" }),
      frame({ type: "token", content: "x = 2" }),
    ]);
    expect(run.state.draft).toMatchObject({ status: undefined, phases: ["preparing", "calculating", "composing"] });
  });

  it("a composing status that says the reply takes no emoji holds for the turn's draft", () => {
    // The server tells the phone, so the draft streams without emoji as the saved reply reads.
    const run = play(streaming(), [
      frame({ type: "status", phase: "composing", emoji: "none" }),
      frame({ type: "token", content: "## 🔥 Heat" }),
      frame({ type: "status", phase: "checking" }),
      frame({ type: "token", content: "\nmore" }),
      frame({ type: "stream_end" }),
    ]);
    expect(run.state.draft).toMatchObject({ content: "## 🔥 Heat\nmore", noEmoji: true });
    const plain = play(streaming(), [frame({ type: "status", phase: "composing" }), frame({ type: "token", content: "hi" })]);
    expect(plain.state.draft?.noEmoji).toBeFalsy();
    // A new turn starts with the setting again.
    const next = play(run.state, [frame({ type: "start" })]);
    expect(next.state.draft?.noEmoji).toBeUndefined();
  });

  it("a step keeps its start when sent again, and starts as long ago as the server says", () => {
    const thinking = play(streaming(), [frame({ type: "status", phase: "thinking", elapsed_ms: 4_000 })]);
    expect(thinking.state.draft?.statusStartedAt).toBe(NOW - 4_000);
    const again = play(thinking.state, [frame({ type: "status", phase: "thinking", elapsed_ms: 9_000 })]);
    expect(again.state.draft?.statusStartedAt).toBe(NOW - 4_000);
    const next = play(again.state, [frame({ type: "status", phase: "searching" })]);
    expect(next.state.draft?.statusStartedAt).toBe(NOW);
  });

  it("tokens build the reply, clear the status and mark the first token", () => {
    const run = play(streaming({ pending: pending(), draft: { content: "", status: "searching" } }), [
      frame({ type: "token", content: "Hel" }, "turn-9"),
      frame({ type: "token" }),
      frame({ type: "token", content: "lo" }),
    ]);
    expect(run.state.pending).toBeNull();
    expect(run.of("first_token")[0]).toEqual({ type: "first_token", turnId: "turn-9", frame: "token" });
    expect(run.state.buffer).toBe("Hello");
    expect(run.state.draft).toEqual({ content: "Hello", search_sources: undefined, status: undefined, statusDetail: undefined });
  });

  it("reasoning and unknown frames change nothing", () => {
    const start = streaming();
    const run = play(start, ["reasoning", "pong", "constructor", "toString", "__proto__"].map((type) => frame({ type })), [bubble]);
    expect(run.commands).toEqual([]);
    expect(run.state).toEqual(start);
  });

  it("stream_end starts finalizing and names the resolved model", () => {
    const run = play(streaming({ pending: pending() }), [frame({ type: "stream_end" }), frame({ type: "stream_end", resolved_model: "smart-chat" })], [bubble]);
    expect(run.state).toMatchObject({ phase: "finalizing", pending: null });
    expect(run.messages[0].model).toBe("smart-chat");
  });

  it("stream_end drops a label left over from the reply's last step", () => {
    const run = play(streaming({ buffer: "Done", draft: { content: "Done", status: "checking", statusStartedAt: NOW } }), [
      frame({ type: "stream_end" }),
    ]);
    expect(run.state.phase).toBe("finalizing");
    expect(run.state.draft).toEqual({ content: "Done", search_sources: undefined });
    expect(run.of("outcome")).toEqual([{ type: "outcome", outcome: "send_ready" }]);
  });

  it("done settles the turn, merges the reply and announces the first reply once", () => {
    const run = play(streaming({
      phase: "finalizing", buffer: "Hello there", draft: { content: "Hello there" }, pending: pending(),
      regenerateBackup: bubble, regenerating: true, ttftTurnId: "local-1", sendingMessageId: "local-1",
    }), [
      frame({ type: "done", message_id: "m-1", final_content: "Hello there!", resolved_model: "smart-chat" }),
    ], [bubble]);
    expect(run.state).toMatchObject({
      phase: "idle", pending: null, regenerating: false, regenerateBackup: null, ttftTurnId: null,
      sendingMessageId: null, buffer: "", draft: null, firstReply: true,
    });
    expect(cues(run.commands)).toEqual(["complete"]);
    expect(run.of("announce")).toEqual([{ type: "announce", key: "chat.reply_ready" }]);
    expect(run.messages).toEqual([expect.objectContaining({ id: "m-1", content: "Hello there!", model: "smart-chat" })]);
    expect(run.of("first_reply")).toHaveLength(1);
    expect(play(run.state, [frame({ type: "done", message_id: "m-2", final_content: "again" })]).of("first_reply")).toEqual([]);
  });

  it("done after Stop reconciles the kept bubble without the reply cue", () => {
    const kept = answer("streamed-1", "Hel");
    const run = play(idle({ stoppedStreamedId: "streamed-1" }), [
      frame({ type: "done", message_id: "m-1", final_content: "Hello", completion: "user_stop" }),
    ], [kept]);
    expect(run.state.stoppedStreamedId).toBeNull();
    expect(cues(run.commands)).toEqual([]);
    expect(run.of("announce")).toEqual([]);
    expect(run.messages).toEqual([expect.objectContaining({ id: "m-1", content: "Hello", generationStopped: true })]);
  });

  it("updates the quota for a charged Stop without claiming the reply was saved", () => {
    const usage = { used_tokens: 81_000, daily_limit: 100_000, messages_used: 10, daily_messages: 10 };
    const run = play(idle({ stoppedStreamedId: "streamed-1" }), [
      frame({ type: "done", completion: "user_stop", usage }),
    ]);
    expect(run.of("usage")).toEqual([{ type: "usage", usage }]);
    expect(run.of("reply_saved")).toEqual([]);
    expect(run.of("first_reply")).toEqual([]);
  });

  it("done reports the day's usage", () => {
    const usage = { used_tokens: 81_000, daily_limit: 100_000 };
    const run = play(streaming(), [frame({ type: "done", message_id: "m-1", final_content: "Hello", usage })], [bubble]);
    expect(run.of("usage")).toEqual([{ type: "usage", usage }]);
  });

  it("related_prompts attaches follow-ups to their message only", () => {
    const reply = answer("m-1", "Hi");
    const run = play(idle(), [frame({ type: "related_prompts", message_id: "m-1", prompts: ["One?", " ", 3, "Two?", "Three?", "Four?"] })], [reply]);
    expect(run.messages[0].related_prompts).toEqual(["One?", "Two?", "Three?"]);
    const lost = play(idle(), [frame({ type: "related_prompts", prompts: ["Lost?"] })]);
    expect(lost.commands).toEqual([]);
    // None for this reply: recorded, so the reply no longer waits for them (`replySettling`).
    const none = play(idle(), [frame({ type: "related_prompts", message_id: "m-1", prompts: [] })], [reply]);
    expect(none.messages[0].related_prompts).toEqual([]);
  });

  // 2026-11-09: "where is Ethiopia" showed "finding a photo", then a reply with no photo.
  it("a photo still on its way at done keeps its placeholder until the photo comes", () => {
    const text = "Ethiopia lies in the Horn of Africa.";
    const run = play(streaming({ buffer: text, draft: { content: text } }), [
      frame({ type: "done", message_id: "m-1", final_content: text, photo_pending: true }),
    ], [bubble]);
    expect(run.messages).toEqual([
      expect.objectContaining({ id: "m-1", content: text, photo_pending_until: NOW + ANSWER_PHOTO_WAIT_MS }),
    ]);
    const photo = `[Image: /attachments/p-1/file]\n\n${text}`;
    const landed = play(run.state, [frame({ type: "answer_photo", message_id: "m-1", content: photo })], run.messages);
    expect(landed.messages).toEqual([expect.objectContaining({ id: "m-1", content: photo })]);
    expect(landed.messages[0].photo_pending_until).toBeUndefined();
  });

  it("no photo came: the placeholder goes and the reply stays as it was", () => {
    const reply: Message = { ...answer("m-1", "Ethiopia lies in the Horn of Africa."), photo_pending_until: NOW + 5_000 };
    const run = play(idle(), [frame({ type: "answer_photo", message_id: "m-1", content: null })], [reply]);
    expect(run.messages).toEqual([expect.objectContaining({ id: "m-1", content: reply.content })]);
    expect(run.messages[0].photo_pending_until).toBeUndefined();
    // A photo for a reply no longer on screen changes nothing.
    const gone = play(idle(), [frame({ type: "answer_photo", message_id: "m-9", content: "[Image: x]" })], [reply]);
    expect(gone.messages).toEqual([reply]);
  });

  it("a done with no photo on its way leaves no placeholder", () => {
    const run = play(streaming(), [frame({ type: "done", message_id: "m-1", final_content: "Hi" })], [bubble]);
    expect(run.messages[0]).not.toHaveProperty("photo_pending_until");
  });
});

describe("errors", () => {
  it("a busy turn queues the unsaved send under Retry and reports its reason", () => {
    const turn = pending();
    const user: Message = { id: "local-1", role: "user", content: "hello", model: null, created_at: "t" };
    const run = play(streaming({ pending: turn, ttftTurnId: "local-1", regenerating: true }), [
      frame({ type: "error", code: "busy", message: "Busy" }, null),
    ], [user, bubble]);
    expect(cues(run.commands)).toEqual(["error"]);
    expect(run.of("clear_ttft")).toEqual([{ type: "clear_ttft", turnId: "local-1" }]);
    expect(headRejectedSend(run.state)).toMatchObject({ messageId: "local-1", reason: "send_rejected" });
    expect(run.state).toMatchObject({ pending: null, ttftTurnId: null, regenerating: false, phase: "idle" });
    expect(run.messages).toEqual([]);
    expect(run.of("report_error")).toEqual([{ type: "report_error", message: "Busy", key: "chat.error_generic", code: "send_rejected" }]);
  });

  // Pre-launch review 2026-11-27: a send to a chat deleted on another device said only
  // "wasn't sent"; the server's not_found rides with it so the screen can ask about the chat.
  it("an unsaved send refused as not found keeps the server's code beside its Retry", () => {
    const run = play(streaming({ pending: pending() }), [
      frame({ type: "error", code: "not_found", message: "Chat not found.", user_message_saved: false }, "turn-1"),
    ], [bubble]);
    expect(headRejectedSend(run.state)?.reason).toBe("send_rejected");
    expect(run.of("report_error")[0]).toMatchObject({ code: "send_rejected", cause: "not_found" });
  });

  // Audit 2026-12-04: a send tapped as the socket connected, refused before any turn read it
  // (its sign-in, its connect limit, Redis down, a frame it could not read), stayed as sent with
  // the server's English, and the banner's Retry answered the previous message again.
  it.each([
    ["unavailable", "Service temporarily unavailable. Please retry shortly."],
    ["rate_limited", "Too many requests. Try again shortly."],
    ["auth_timeout", "Auth timeout"],
    ["missing_token", "Missing token"],
    ["invalid", "Invalid JSON"],
  ])("a send refused at connect with %s waits as Retry, in the phone's words", (code, english) => {
    const user: Message = { id: "local-1", role: "user", content: "hello", model: null, created_at: "t" };
    const run = play(streaming({ pending: pending() }), [
      frame({ type: "error", code, message: english, user_message_saved: false }, "local-1"),
    ], [user, bubble]);
    expect(headRejectedSend(run.state)).toMatchObject({ messageId: "local-1", reason: "send_rejected" });
    expect(run.messages).toEqual([]);
    const lines = run.of("report_error").map((report) =>
      resolveChatError({ message: report.message ?? report.key, code: report.code, isPaid: false, t: (key) => key }));
    // Retry resends this message (`send_rejected`); it never regenerates the last answer.
    expect(lines).toEqual([{ kind: "send_rejected", message: "chat.send_rejected" }]);
  });

  it("a rejected attachment waits under its own reason", () => {
    const run = play(streaming({ pending: pending() }), [frame({ type: "error", code: "attachment_rejected", message: "Too big" }, "turn-1")], [bubble]);
    expect(run.of("clear_ttft")).toEqual([{ type: "clear_ttft", turnId: "turn-1" }]);
    expect(headRejectedSend(run.state)?.reason).toBe("attachment_rejected");
    expect(run.of("report_error")[0]).toMatchObject({ message: "Too big", code: "attachment_rejected" });
  });

  it.each<[{ code?: string; message: string }, boolean, "send_rejected" | null]>([
    // Regression: every code-less error offered Regenerate, which re-answered the
    // previous message when this one was never saved.
    [{ message: "Redis down" }, false, "send_rejected"],
    [{ code: "unavailable", message: "Restarting" }, false, "send_rejected"],
    [{ message: "Failed to save the response. Please retry." }, true, null],
    [{ code: "quota_exceeded", message: "Out of quota" }, false, null],
    [{ code: "model_unavailable", message: "Down" }, false, null],
    // A model the plan does not offer: choosing another is the way out, not Retry.
    [{ code: "unknown_model", message: "That model isn't available." }, false, null],
  ])("error %o with user_message_saved=%s queues a resend: %s", (payload, saved, reason) => {
    const run = play(streaming({ pending: pending() }), [frame({ type: "error", user_message_saved: saved, ...payload })], [bubble]);
    expect(headRejectedSend(run.state)?.reason ?? null).toBe(reason);
    expect(run.of("report_error")[0]).toMatchObject({ message: payload.message, code: reason ?? payload.code });
  });

  it("a picture's daily limit is reported as the picture's, not the chat quota", () => {
    const run = play(streaming({ pending: pending() }), [frame({ type: "error", code: "daily_limit", feature: "image_generation", user_message_saved: true, message: "No more pictures" })], [bubble]);
    expect(run.of("report_error")[0]).toMatchObject({ message: "No more pictures", code: "image_daily_limit" });
  });

  // Review 2026-12-04: a send refused for the day stayed as a bubble with no reply and its text
  // was gone; a spend cap or a picture's cap was offered as "wait, then retry" forever.
  it.each(["quota_exceeded", "user_spend_cap", "spend_cap", "daily_limit", "content_blocked", "model_unavailable", "unknown_model"])(
    "an unsaved send refused with %s leaves the thread and its text returns to the composer",
    (code) => {
      const user: Message = { id: "local-1", role: "user", content: "hello", model: null, created_at: "t" };
      const draft = { text: "hello", attachment: null };
      const run = play(
        streaming({ pending: pending({ options: { composerDraft: draft } }) }),
        [frame({ type: "error", code, user_message_saved: false, message: "No" })],
        [user, bubble],
      );
      expect(headRejectedSend(run.state)).toBeNull();
      expect(run.messages).toEqual([]);
      expect(run.of("return_draft")).toEqual([{ type: "return_draft", draft }]);
      expect(run.of("report_error")[0]).toMatchObject({ code });
    },
  );

  // Review of #2835: returned, a picture's spend cap offered Retry, which redid the last answer.
  it("a picture refused at its spend cap keeps its request, offered again", () => {
    const user: Message = { id: "local-1", role: "user", content: "draw a cat", model: null, created_at: "t" };
    const draft = { text: "draw a cat", attachment: null };
    const run = play(
      streaming({ pending: pending({ options: { composerDraft: draft } }) }),
      [frame({ type: "error", code: "spend_cap", feature: "image_generation", user_message_saved: false, message: "No" })],
      [user, bubble],
    );
    expect(run.of("return_draft")).toEqual([]);
    expect(headRejectedSend(run.state)?.reason).toBe("send_rejected");
  });

  it("a refused tapped line leaves the thread and puts nothing in the composer: it was never typed", () => {
    const user: Message = { id: "local-1", role: "user", content: "Tell me more", model: null, created_at: "t" };
    const draft = { text: "Tell me more", attachment: null };
    const run = play(
      streaming({ pending: pending({ options: { composerDraft: draft, leavesComposer: true } }) }),
      [frame({ type: "error", code: "quota_exceeded", user_message_saved: false, message: "No" })],
      [user, bubble],
    );
    expect(run.messages).toEqual([]);
    expect(run.of("return_draft")).toEqual([]);
  });

  it("a refusal of a saved message keeps its bubble and returns nothing", () => {
    const user: Message = { id: "local-1", role: "user", content: "hello", model: null, created_at: "t" };
    const run = play(streaming({ pending: pending() }), [
      frame({ type: "error", code: "quota_exceeded", user_message_saved: true, message: "No" }),
    ], [user, bubble]);
    expect(run.messages).toEqual([user]);
    expect(run.of("return_draft")).toEqual([]);
  });

  it("consent_required opens the consent screen and keeps the message to resend", () => {
    const run = play(streaming({ pending: pending() }), [frame({ type: "error", code: "consent_required", user_message_saved: false, message: "Agree first" })], [bubble]);
    expect(run.of("consent_required")).toHaveLength(1);
    expect(headRejectedSend(run.state)?.reason).toBe("send_rejected");
  });

  it("keeps a partial reply as a stopped bubble that a late done reconciles", () => {
    const sources = [{ title: "a", url: "u", snippet: "s" }];
    const run = play(streaming({ draft: { content: "Half an ans", search_sources: sources } }), [frame({ type: "error", code: "unavailable" })], [bubble]);
    expect(run.messages).toEqual([expect.objectContaining({
      id: `streamed-${NOW}`, content: "Half an ans", search_sources: sources, generationStopped: true,
    })]);
    expect(run.state).toMatchObject({ stoppedStreamedId: `streamed-${NOW}`, draft: null });
    expect(run.of("report_error")[0]).toMatchObject({ key: "chat.error_generic", code: "unavailable" });
  });

  it("an error during Regenerate brings the previous answer back", () => {
    const old = answer("old", "old answer");
    const run = play(streaming({ draft: { content: "partial" }, regenerateBackup: old, regenerating: true }), [frame({ type: "error", message: "Nope" })], [bubble]);
    expect(run.messages).toEqual([old]);
    expect(run.state).toMatchObject({ regenerateBackup: null, regenerating: false, phase: "idle", draft: null });
    expect(run.of("report_error")[0]).toMatchObject({ message: "Nope", code: undefined });
  });
});

describe("a turn from send to the end", () => {
  const send = (content: string, extra: Partial<Extract<ChatTurnEvent, { type: "send" }>> = {}): ChatTurnEvent =>
    ({ type: "send", content, clientMessageId: "name-1", ...extra });

  it("sends, streams and lands the reply", () => {
    const run = play(idle(), [
      send("hi"),
      { type: "send_dispatched" },
      frame({ type: "start" }),
      frame({ type: "token", content: "Hey" }, `local-${NOW}-1`),
      frame({ type: "stream_end" }),
      frame({ type: "done", message_id: "m-1", final_content: "Hey!" }),
    ]);
    expect(run.messages.map((m) => [m.id, m.content])).toEqual([[`local-${NOW}-1`, "hi"], ["m-1", "Hey!"]]);
    expect(run.state).toMatchObject({ phase: "idle", pending: null, attempt: 1, ttftTurnId: null });
    // Each frame asks for the activity cue; the cue gate plays it once a turn.
    expect(cues(run.commands)).toEqual(["reset", "activity", "activity", "complete"]);
  });

  it("shows reading files at once for a send with attachments", () => {
    const run = play(idle(), [send("look", { options: { attachmentIds: ["a1"] } })]);
    expect(run.state.draft).toEqual({ content: "", status: "reading_files" });
  });

  it("a retract status empties the bubble, and a Stop still counts what was drawn", () => {
    // The server took back "I can't check live rankings" to search and answer again.
    const denial = "I can't check live rankings.";
    const run = play(idle(), [
      send("Top 5 universities in Ethiopia"),
      frame({ type: "start" }),
      frame({ type: "token", content: denial }),
      frame({ type: "status", phase: "retract" }),
    ]);
    expect(run.state.draft).toEqual({ content: "" });
    expect(run.state.buffer).toBe("");
    const stopped = play(run.state, [frame({ type: "token", content: "1. Addis" }), { type: "stop" }]);
    expect(stopped.of("cancel_socket")).toEqual([
      { type: "cancel_socket", streamedChars: denial.length + "1. Addis".length },
    ]);
  });

  describe("a reply the server took back, with nothing in its place", () => {
    // The server keeps the reply it took back when a Stop or a failure leaves nothing in
    // its place (`StreamAccum.restore_retracted`): the bubble shows what it saves.
    const denial = "I can't check live rankings.";
    const retracted: ChatTurnEvent[] = [
      frame({ type: "start" }),
      frame({ type: "token", content: denial }),
      frame({ type: "status", phase: "retract" }),
      // The retry's search was still running when the user tapped Stop.
      frame({ type: "status", phase: "searching", detail: "Ethiopia university rankings" }),
    ];

    it("a Stop puts it back, over the socket or SSE, and the late done names it", () => {
      const run = play(idle(), [send("Top 5 universities in Ethiopia"), ...retracted, { type: "stop" }]);
      expect(run.of("cancel_socket")).toEqual([{ type: "cancel_socket", streamedChars: denial.length }]);
      expect(run.of("stop_sse")).toEqual([{ type: "stop_sse", streamedChars: denial.length }]);
      expect(run.messages.at(-1)).toMatchObject({ id: `streamed-${NOW}`, content: denial, generationStopped: true });
      const done = play(run.state, [
        frame({ type: "done", message_id: "m-1", final_content: denial, completion: "user_stop" }),
      ], run.messages);
      expect(done.messages.at(-1)).toMatchObject({ id: "m-1", content: denial, generationStopped: true });
    });

    it("a Stop during Regenerate keeps it, not the old answer the server replaced", () => {
      const old = answer("old", "old answer");
      const run = play(idle(), [
        { type: "regenerate_ui", messages: [old] }, { type: "regenerate", messages: [old] }, ...retracted, { type: "stop" },
      ], [old]);
      expect(run.messages).toEqual([expect.objectContaining({ content: denial, generationStopped: true })]);
    });

    it("a failed retry's done brings it back", () => {
      const run = play(idle(), [
        send("Top 5 universities in Ethiopia"), ...retracted,
        frame({ type: "done", message_id: "m-1", final_content: denial, completion: "interrupted" }),
      ]);
      expect(run.messages.at(-1)).toMatchObject({ id: "m-1", content: denial, generationStopped: true });
    });

    it("the next turn's Stop never puts it back", () => {
      const run = play(idle(), [
        send("Top 5 universities in Ethiopia"), ...retracted,
        frame({ type: "done", message_id: "m-1", final_content: "1. Addis Ababa University" }),
        send("and in Kenya?"), { type: "send_dispatched" }, { type: "stop" },
      ]);
      expect(run.messages.map((m) => m.content)).toEqual(["Top 5 universities in Ethiopia", "1. Addis Ababa University", "and in Kenya?"]);
    });
  });

  it("Stop keeps what streamed, ignores late deltas, and a late done names the kept bubble", () => {
    const run = play(idle(), [
      send("hi"),
      frame({ type: "start" }),
      frame({ type: "token", content: "Partial" }),
      { type: "stop" },
      frame({ type: "token", content: " more" }),
      frame({ type: "done", message_id: "m-1", final_content: "Partial more and more", completion: "user_stop" }),
    ]);
    // Over SSE the Stop is said to the server: a stream that only closes is a drop it saves.
    expect(run.of("stop_sse")).toEqual([{ type: "stop_sse", streamedChars: 7 }]);
    expect(run.of("abort_sse")).toEqual([]);
    expect(run.of("cancel_socket")).toEqual([{ type: "cancel_socket", streamedChars: 7 }]);
    expect(run.messages.at(-1)).toMatchObject({ id: "m-1", content: "Partial more and more", generationStopped: true });
    expect(run.state.stoppedStreamedId).toBeNull();
  });

  it.each([
    ["Regenerate's start", [{ type: "regenerate_ui", messages: [bubble] }]],
    ["the regenerate itself", [{ type: "regenerate", messages: [bubble] }]],
    ["both, in order", [{ type: "regenerate_ui", messages: [bubble] }, { type: "regenerate", messages: [bubble] }]],
  ] as [string, ChatTurnEvent[]][])("refuses %s while a reply streams, leaving that reply alone", (_label, events) => {
    const run = play(streaming({ buffer: "Half an answer", attempt: 4 }), events, [bubble]);
    expect(run.commands).toEqual([]);
    expect(run.messages).toEqual([bubble]);
    expect(run.state).toMatchObject({ phase: "streaming", buffer: "Half an answer", attempt: 4, regenerating: false });
  });

  it("runs the regenerate its start opened", () => {
    const old = answer("old", "old answer");
    const run = play(idle(), [{ type: "regenerate_ui", messages: [old] }, { type: "regenerate", messages: [old] }], [old]);
    expect(run.state).toMatchObject({ phase: "streaming", regenerating: true });
    expect(run.of("pop_for_regenerate")).toHaveLength(1);
  });

  it("Stop with nothing streamed during Regenerate restores the old answer", () => {
    const old = answer("old", "old answer");
    const run = play(idle(), [{ type: "regenerate_ui", messages: [old] }, { type: "stop" }], [old]);
    expect(run.messages).toEqual([old]);
    expect(run.state).toMatchObject({ phase: "idle", regenerating: false, regenerateBackup: null });
  });

  it("a send after Stop drops the socket that may still carry the stopped turn", () => {
    const run = play(idle({ stoppedStreamedId: "streamed-1" }), [send("again")]);
    expect(run.of("drop_socket")).toHaveLength(1);
    expect(run.state.stoppedStreamedId).toBeNull();
  });

  it("Retry uses up the rejected send only once sending begins", () => {
    const rejectedFirst = play(streaming({ pending: pending() }), [frame({ type: "error", code: "busy" })], [bubble]);
    const rejected = headRejectedSend(rejectedFirst.state)!;
    const retrying = play(rejectedFirst.state, [send(rejected.content, { retrying: rejected })]);
    expect(headRejectedSend(retrying.state)).toBe(rejected);
    const dispatched = play(retrying.state, [{ type: "send_dispatched", retrying: rejected }]);
    expect(headRejectedSend(dispatched.state)).toBeNull();
    expect(dispatched.state.pending).toMatchObject({ retryingRejected: true, dispatched: true });
  });

  // Review of #3190: a refused send that became the head after its cooldown ended never had a
  // timer, and hid Retry behind the cooldown line for a render.
  it("offers the next refused send at once when its cooldown ended while it waited", () => {
    const refused = (id: string) => ({ ...pending({ clientMessageId: id }), reason: "send_rejected" as const, retryAt: NOW - 1000 });
    const first = refused("a");
    const state = idle({ rejected: new Map([["chat-1", [first, refused("b")]]]) });
    const retrying = play(state, [send(first.content, { retrying: first, clientMessageId: "a" }), { type: "send_dispatched", retrying: first }]);
    expect(headRejectedSend(retrying.state)).toMatchObject({ clientMessageId: "b" });
    expect(headRejectedSend(retrying.state)?.retryAt).toBeUndefined();
  });

  it("a new chat or account resets the turn; only an account change drops Retry", () => {
    const rejected = play(streaming({ pending: pending() }), [frame({ type: "error", code: "busy" })], [bubble]).state;
    const otherChat = play(rejected, [{ type: "view_changed", chatId: "chat-2", session: 0 }]);
    expect(otherChat.state).toMatchObject({ chatId: "chat-2", phase: "idle", firstReply: false });
    expect(otherChat.state.rejected.get("chat-1")).toHaveLength(1);
    const otherAccount = play(otherChat.state, [{ type: "view_changed", chatId: "chat-1", session: 1 }]);
    expect(headRejectedSend(otherAccount.state)).toBeNull();
  });

  // Opening chat B can restore B's send before the view says B is open: it is B's Retry, never A's.
  it("files a restored send under the chat it names, not the one still open", () => {
    const restore: ChatTurnEvent = { type: "restore_outgoing", chatId: "chat-2", id: "b-send", text: "For B" };
    const restored = play(idle(), [restore, restore]);
    expect(restored.state.rejected.get("chat-1")).toBeUndefined();
    expect(restored.state.rejected.get("chat-2")).toEqual([
      expect.objectContaining({ clientMessageId: "b-send", content: "For B", reason: "send_rejected" }),
    ]);
    const opened = play(restored.state, [{ type: "view_changed", chatId: "chat-2", session: 0 }]);
    expect(headRejectedSend(opened.state)).toMatchObject({ clientMessageId: "b-send" });
  });

  it("rewords a restored send a later check found surely unsent, keeping its one entry", () => {
    const restore = (uncertain: boolean): ChatTurnEvent =>
      ({ type: "restore_outgoing", chatId: "chat-2", id: "b-send", text: "For B", uncertain });
    const first = play(idle(), [restore(true)]).state.rejected.get("chat-2");
    const settled = play(idle(), [restore(true), restore(false)]).state.rejected.get("chat-2");
    expect(settled).toHaveLength(1);
    expect(settled?.[0]).toEqual({ ...first?.[0], uncertain: false });
  });
});

describe("dropped connections", () => {
  const signal = (reason: "disconnect" | "closed_unread" | "first_event_timeout" | "unresponsive", duringTurn = true) =>
    ({ reason, duringTurn }) as Extract<ChatTurnEvent, { type: "socket_fallback" }>["signal"];
  const dropped = (s: Extract<ChatTurnEvent, { type: "socket_fallback" }>["signal"]): ChatTurnEvent =>
    ({ type: "socket_fallback", transport: socket, signal: s });

  it("replays a send the server closed unread, once, while the fallback is armed", async () => {
    const retry = jest.fn(async () => undefined);
    const run = play(streaming({ authFallback: { transport: socket, retry } }), [dropped(signal("closed_unread"))]);
    expect(run.of("retry_fallback")).toHaveLength(1);
    expect(run.state.authFallback).toBeNull();
  });

  it("replays over SSE when the server refuses the socket's auth, else applies the refusal", () => {
    const retry = jest.fn(async () => undefined);
    const armed = play(streaming({ authFallback: { transport: socket, retry } }), [
      { type: "socket_fallback", transport: socket, signal: { reason: "unauthorized", duringTurn: true, payload: { type: "error" } } },
    ]);
    expect(armed.of("retry_fallback")).toHaveLength(1);
    const refusal = play(streaming({ pending: pending() }), [
      { type: "socket_fallback", transport: socket, signal: { reason: "unauthorized", duringTurn: true, payload: { type: "error", code: "unauthorized", message: "Sign in" } } },
    ], [bubble]);
    expect(refusal.of("report_error")[0]).toMatchObject({ message: "Sign in" });
    expect(refusal.state.phase).toBe("idle");
  });

  it("keeps the bubble when no event came, and never replays that uncertain turn", () => {
    const run = play(streaming({ pending: pending(), ttftTurnId: "local-1" }), [dropped(signal("first_event_timeout"))], [bubble]);
    expect(run.of("retry_fallback")).toEqual([]);
    expect(headRejectedSend(run.state)).toBeNull();
    expect(run.state).toMatchObject({ phase: "idle", pending: null });
    expect(run.of("report_error")[0]).toMatchObject({ key: "common.unreachable" });
  });

  it("follows a named send the first-event deadline cut off, carrying whether the server took it", () => {
    const follow = (accepted: boolean) => play(
      streaming({ pending: pending({ clientMessageId: "c-1", accepted }), ttftTurnId: "local-1" }),
      [dropped(signal("first_event_timeout"))], [bubble],
    ).of("follow_dropped_turn")[0];
    expect(follow(true)).toMatchObject({ follow: { via: "socket" }, claimed: true });
    expect(follow(false)).toMatchObject({ follow: { via: "socket" }, claimed: false });
  });

  it("replays a named message when a probe finds its socket dead before start", () => {
    const retry = jest.fn(async () => undefined);
    const run = play(streaming({ pending: pending(), authFallback: { transport: socket, retry, idempotent: true } }),
      [dropped(signal("unresponsive"))], [bubble]);
    expect(run.of("retry_fallback")).toHaveLength(1);
    expect(run.of("report_error")).toEqual([]);
  });

  it("gives up an unnamed send, a regenerate, on a dead socket instead of replaying it", () => {
    const retry = jest.fn(async () => undefined);
    const old = answer("m-1", "Old answer");
    const run = play(streaming({ regenerateBackup: old, authFallback: { transport: socket, retry } }),
      [dropped(signal("unresponsive"))], [bubble]);
    expect(run.of("retry_fallback")).toEqual([]);
    expect(run.messages).toEqual([old]);
    expect(run.of("report_error")[0]).toMatchObject({ key: "common.unreachable" });
  });

  it("follows the earlier send on duplicate, for minutes, instead of asking for a second turn", () => {
    const run = play(streaming({ pending: pending({ clientMessageId: "c-1" }) }), [frame({ type: "duplicate" })], [bubble]);
    const [follow] = run.of("follow_dropped_turn");
    expect(follow.follow).toMatchObject({ via: "duplicate", pending: expect.objectContaining({ messageId: "local-1" }) });
    expect(follow.polls).toBe(DUPLICATE_TURN_POLLS);
    expect(follow.pollMs?.(0)).toBe(duplicateTurnPollMs(0));
    expect(run.state.pending).toBeNull();
  });

  it("ignores a duplicate that arrives after Stop", () => {
    const run = play(idle({ pending: pending() }), [frame({ type: "duplicate" })]);
    expect(run.of("follow_dropped_turn")).toEqual([]);
  });

  it("follows a turn the server took until the reply lands", () => {
    const followed = play(streaming({ pending: pending({ accepted: true }) }), [dropped(signal("disconnect"))], [bubble]);
    const [follow] = followed.of("follow_dropped_turn");
    expect(follow.follow).toMatchObject({ via: "socket" });
    const page = [answer("m-1", "Landed")];
    const landed = play(followed.state, [{ type: "dropped_turn", follow: follow.follow, result: { state: "answered", page } }], [bubble]);
    expect(landed.messages).toEqual(page);
    expect(cues(landed.commands)).toEqual(["complete"]);
    expect(landed.of("first_reply")).toHaveLength(1);
  });

  it("returns the captured send to the deletion listener when the chat disappeared", () => {
    const sent = pending({ accepted: true });
    const followed = play(streaming({ pending: sent }), [dropped(signal("disconnect"))], [bubble]);
    const [{ follow }] = followed.of("follow_dropped_turn");
    const gone = play(followed.state, [{ type: "dropped_turn", follow, result: { state: "gone", page: null } }], [bubble]);
    expect(headRejectedSend(gone.state)).toMatchObject(sent);
    expect(gone.of("report_error")).toHaveLength(0);
  });

  // Review of #3190: a question the server saved is no unsent draft, and an opened follow has
  // no send of its own to give back.
  it("gives no saved question back when the chat disappeared, and an opened follow's gone ends quietly", () => {
    const followed = play(streaming({ pending: pending({ accepted: true }) }), [dropped(signal("disconnect"))], [bubble]);
    const [{ follow }] = followed.of("follow_dropped_turn");
    expect(followed.state.following).toMatchObject({ accepted: true });
    const saved = play(followed.state, [{ type: "dropped_turn", follow, result: { state: "gone", page: null, questionSaved: true } }], [bubble]);
    expect(headRejectedSend(saved.state)).toBeNull();
    expect(saved.state.following).toBeNull();
    const opened = play(streaming({ openedFollow: true }), [
      { type: "dropped_turn", follow: { via: "opened", messageId: "m" }, result: { state: "gone", page: null } },
    ], [bubble]);
    expect(headRejectedSend(opened.state)).toBeNull();
    expect(opened.state.phase).toBe("idle");
  });

  // Review of #3190: the SSE failure cleared the send before its follow asked whether the
  // server took it, so a taken send counted as not taken.
  // Review of #3190: an accepted send is not a saved one (the server says `start` before saving);
  // one sent from the offline wait has no other owner in this run; and one the server has not
  // answered yet is detached by leaving, its failure never heard.
  const lost: ChatTurnEvent = { type: "send_failed", error: new TypeError("Network request failed"), ttftTurnId: null };
  it.each<[string, { accepted?: boolean; offlineId?: string }, ChatTurnEvent[]]>([
    ["an unacknowledged SSE send", {}, [lost]],
    ["an accepted SSE send", { accepted: true }, [lost]],
    ["an accepted socket send", { accepted: true }, [dropped(signal("disconnect"))]],
    ["a send from the offline wait", { offlineId: "w-1" }, [lost]],
    ["a send the server has not answered", {}, []],
    ["a send the server accepted, then nothing", { accepted: true }, []],
  ])("keeps %s on its own chat when leaving during recovery", (_name, { accepted, offlineId }, failure) => {
    const options = { attachmentIds: ["file-1"], composerDraft: { text: "hello", attachment: null }, ...(offlineId ? { offlineId } : {}) };
    const run = play(streaming({ pending: pending({ options, clientMessageId: "c-1", accepted }) }), failure, [bubble]);
    const away = play(run.state, [{ type: "view_changed", chatId: "chat-2", session: 0 }]);
    expect(headRejectedSend(away.state)).toBeNull();
    const back = play(away.state, [{ type: "view_changed", chatId: "chat-1", session: 0 }]);
    // Back in the chat, its page has a moment to show it saved before Retry is offered, no notice meanwhile.
    expect(headRejectedSend(back.state)).toMatchObject({ clientMessageId: "c-1", options, uncertain: true, leftUnconfirmed: true });
    expect(headRejectedSend(back.state)?.retryNotice).toBeUndefined();
    expect(headRejectedSend(back.state)?.retryAt).toBeGreaterThan(0);
    const saved = play(back.state, [{ type: "confirmed", ids: new Set(["c-1"]) }]);
    expect(headRejectedSend(saved.state)).toBeNull();
  });

  it("carries that the server took an SSE send on its follow", () => {
    const run = play(streaming({ pending: pending({ accepted: true }) }), [
      { type: "send_failed", error: new TypeError("Network request failed"), ttftTurnId: null },
    ], [bubble]);
    expect(run.of("follow_dropped_turn")[0]?.claimed).toBe(true);
  });

  it("puts a followed and a checked send under Retry, unsent, when the open chat is deleted", () => {
    const followed = play(streaming({ pending: pending({ accepted: true, clientMessageId: "f" }) }), [dropped(signal("disconnect"))], [bubble]);
    const checked = pending({ clientMessageId: "c", messageId: "local-2" });
    const gone = play({ ...followed.state, checking: new Map([["c", checked]]) }, [{ type: "chat_gone" }], [bubble]);
    expect(gone.state.rejected.get("chat-1")?.map((item) => [item.clientMessageId, item.uncertain])).toEqual([["f", false], ["c", false]]);
    expect(gone.state.following).toBeNull();
    expect(gone.state.checking.size).toBe(0);
  });

  // Review of #3190: a send still out when its chat was deleted had no owner the deletion asked.
  it("gives a live send back once when its chat is deleted, never queuing it again", () => {
    const live = streaming({ pending: pending({ dispatched: true, clientMessageId: "l" }) });
    const gone = play(live, [{ type: "chat_gone" }], [bubble]);
    expect(gone.state.rejected.get("chat-1")?.map((item) => item.clientMessageId)).toEqual(["l"]);
    const dropped = play(gone.state, [{ type: "rejected_dropped", chatId: "chat-1" }, lost, { type: "view_changed", chatId: null, session: 0 }], [bubble]);
    expect([...dropped.state.rejected.values()].flat()).toEqual([]);
  });

  // Review of #3190: a deletion took the followed send, then the follow's own read found the chat
  // gone and queued it again: New chat got its words twice.
  it("queues a followed send once when its chat is deleted before its follow ends", () => {
    const followed = play(streaming({ pending: pending({ accepted: true, clientMessageId: "f" }) }), [dropped(signal("disconnect"))], [bubble]);
    const [{ follow }] = followed.of("follow_dropped_turn");
    const gone = play(followed.state, [{ type: "chat_gone" }, { type: "rejected_dropped", chatId: "chat-1" },
      { type: "dropped_turn", follow, result: { state: "gone", page: null } }], [bubble]);
    expect(gone.state.rejected.get("chat-1") ?? []).toEqual([]);
  });

  // Review of #3190: Stop ended the follow with no settle, and a later deletion gave its question
  // (which the server may have saved) back to New chat.
  it("follows a send no more once Stop ends its follow or its question is confirmed saved", () => {
    const followed = play(streaming({ pending: pending({ accepted: true, clientMessageId: "f" }) }), [dropped(signal("disconnect"))], [bubble]);
    expect(followed.state.following).toMatchObject({ clientMessageId: "f" });
    const stopped = play(followed.state, [{ type: "stop" }, { type: "chat_gone" }], [bubble]);
    expect(stopped.state.following).toBeNull();
    expect(stopped.state.rejected.get("chat-1") ?? []).toEqual([]);
    const confirmed = play(followed.state, [{ type: "confirmed", ids: new Set(["f"]) }, { type: "chat_gone" }], [bubble]);
    expect(confirmed.state.following).toBeNull();
    expect(confirmed.state.rejected.get("chat-1") ?? []).toEqual([]);
    const other = play(followed.state, [{ type: "confirmed", ids: new Set(["x"]) }]);
    expect(other.state.following).toMatchObject({ clientMessageId: "f" });
  });

  it("offers Retry for a send a reload shows is not in the chat", () => {
    const followed = play(streaming({ pending: pending({ accepted: true }) }), [dropped(signal("disconnect"))], [bubble]);
    const [follow] = followed.of("follow_dropped_turn");
    const missing = play(followed.state, [{ type: "dropped_turn", follow: follow.follow, result: { state: "missing", page: null } }], [bubble]);
    expect(headRejectedSend(missing.state)?.reason).toBe("send_rejected");
    expect(missing.of("report_error")[0]).toMatchObject({ key: "common.unreachable", code: "send_rejected" });
  });

  it("keeps a partial reply when a socket drops before the server took the send", () => {
    const run = play(streaming({ buffer: "Half", draft: { content: "Half" } }), [dropped(signal("disconnect"))], [bubble]);
    // Streamed text means the server took it: the turn is followed, not settled.
    expect(run.of("follow_dropped_turn")).toHaveLength(1);
    const lost = play(streaming(), [dropped(signal("disconnect"))], [bubble]);
    expect(lost.messages).toEqual([]);
    expect(lost.of("report_error")[0]).toMatchObject({ key: "chat.error_connection_lost" });
  });

  it("an SSE failure keeps what streamed; a cancelled one stays out of Retry", () => {
    const partial = play(streaming({ draft: { content: "So far" }, pending: pending() }), [
      { type: "send_failed", error: new Error("network"), ttftTurnId: "local-1" },
    ], [bubble]);
    expect(partial.messages).toEqual([expect.objectContaining({ id: `streamed-${NOW}`, content: "So far" })]);
    const aborted = Object.assign(new Error("aborted"), { name: "AbortError" });
    const cancelled = play(streaming({ pending: pending() }), [{ type: "send_failed", error: aborted, ttftTurnId: null }], [bubble]);
    expect(headRejectedSend(cancelled.state)).toBeNull();
    const unsent = play(streaming({ pending: pending() }), [{ type: "send_failed", error: new Error("offline"), ttftTurnId: null }], [bubble]);
    expect(headRejectedSend(unsent.state)?.reason).toBe("send_rejected");
  });

  it.each([
    ["unavailable", "Service temporarily unavailable."],
    ["consent_required", "Agree first"],
  ])("an SSE refusal coded %s says what the socket's error frame says", (code, words) => {
    const old = answer("old", "old answer");
    const refused = new ApiRequestError(503, JSON.stringify({ detail: { code, message: words } }));
    const refusal = frame({ type: "error", code, message: words, user_message_saved: false });
    /** The line the chat shows (useChatErrorHandlers). */
    const line = (run: ReturnType<typeof play>) => run.of("report_error").map((report) =>
      resolveChatError({ message: report.message ?? report.key, code: report.code, isPaid: false, t: (key) => key }).message);
    const regenerate = (event: ChatTurnEvent) => play(streaming({ regenerateBackup: old, regenerating: true }), [event], [bubble]);
    const send = (event: ChatTurnEvent) => play(streaming({ pending: pending() }), [event], [bubble]);

    expect(line(regenerate({ type: "regenerate_failed", error: refused }))).toEqual(line(regenerate(refusal)));
    expect(line(send({ type: "send_failed", error: refused, ttftTurnId: null }))).toEqual(line(send(refusal)));
    // A coded refusal never shows the server's English (consent_required shows no banner at all).
    expect(line(regenerate(refusal))).toEqual([code === "unavailable" ? "common.service_unavailable" : "chat.error_generic"]);
    expect(line(regenerate(refusal)).join(" ")).not.toContain(words);
  });

  // The request limiter's 429, the chat stream's own and the socket's limit frame: each
  // named no code, and said "Couldn't reach the server" or showed the server's English.
  const limited = (message: string) => new ApiRequestError(429, JSON.stringify({ detail: { code: "rate_limited", message } }));
  it.each<[string, ChatTurnEvent]>([
    ["the request limiter", { type: "regenerate_failed", error: limited("Too many requests. Please slow down.") }],
    ["the chat stream's limit", { type: "regenerate_failed", error: limited("Too many chat requests. Try again shortly.") }],
    ["the socket's limit", frame({ type: "error", code: "rate_limited", message: "Too many requests. Try again shortly.", user_message_saved: false })],
  ])("a Regenerate refused by %s says so, not that the server was unreachable", (_name, event) => {
    const old = answer("old", "old answer");
    const run = play(streaming({ regenerateBackup: old, regenerating: true }), [event], [bubble]);
    const lines = run.of("report_error").map((report) =>
      resolveChatError({ message: report.message ?? report.key, code: report.code, isPaid: false, t: (key) => key }).message);
    expect(lines).toEqual(["common.rate_limited"]);
    expect(run.messages).toEqual([old]);
  });

  // Review of #3190: the SSE route's 429 waited out its Retry-After; the socket's limit frame
  // offered Retry at once, to be refused again.
  it.each<[string, ChatTurnEvent]>([
    ["SSE", { type: "send_failed", error: new ApiRequestError(429, "", 60_000), ttftTurnId: null }],
    ["the socket", frame({ type: "error", code: "rate_limited", message: "Too many requests. Try again shortly.", user_message_saved: false })],
  ])("a send the chat limit refused over %s waits out its minute", (_name, event) => {
    const run = play(streaming({ pending: pending({ clientMessageId: "c-1" }) }), [event], [bubble]);
    expect(headRejectedSend(run.state)).toMatchObject({ clientMessageId: "c-1", retryAt: NOW + 60_000, retryNotice: "common.rate_limited" });
  });

  it("a failed Regenerate keeps what streamed, or brings the old answer back", () => {
    const old = answer("old", "old answer");
    const restored = play(streaming({ regenerateBackup: old, regenerating: true }), [{ type: "regenerate_failed" }], [bubble]);
    expect(restored.messages).toEqual([old]);
    const kept = play(streaming({ regenerateBackup: old, draft: { content: "New" } }), [{ type: "regenerate_failed" }], [bubble]);
    expect(kept.state.regenerateBackup).toBeNull();
    expect(kept.messages).toEqual([expect.objectContaining({ content: "New" })]);
  });
});

describe("thread edits", () => {
  const older = answer("older", "older answer");

  it.each([
    ["at rest", idle()],
    ["while a reply streams", streaming({ draft: { content: "Hal" } })],
    ["while it finalizes", idle({ phase: "finalizing" })],
  ])("an edit %s changes the list only, in the order edits arrive", (_name, state) => {
    const run = play(state, [
      { type: "thread_edit", source: "older_page", update: (rows) => [older, ...rows] },
      { type: "thread_edit", source: "feedback", update: (rows) => rows.map((row) => ({ ...row, feedback: "up" as const })) },
    ], [bubble]);
    expect(run.messages).toEqual([{ ...older, feedback: "up" }, { ...bubble, feedback: "up" }]);
    expect(run.state).toEqual(state);
    expect(run.commands.map((command) => command.type)).toEqual(["messages", "messages"]);
  });

  it("a new list replaces the thread as it is", () => {
    const run = play(idle(), [{ type: "thread_edit", source: "view_cleared", update: [] }], [bubble, older]);
    expect(run.messages).toEqual([]);
  });

  // 2026-11-01: a picture that finished after the user opened another chat landed in that chat.
  const picture = answer("saved-image", "image");
  const pictureFor = (chatId: string): ChatTurnEvent =>
    ({ type: "thread_edit", source: "image_turn", update: (rows) => [...rows, picture], chatId });
  const viewOf = (chatId: string | null, session = 0): ChatTurnEvent => ({ type: "view_changed", chatId, session });

  it.each([
    ["another chat", [viewOf("chat-2")]],
    ["a new chat", [viewOf(null)]],
    ["another chat, then a new one", [viewOf("chat-2"), viewOf(null)]],
  ])("an edit for a chat the user left waits for it, in %s", (_name, moves) => {
    const run = play(idle(), [...moves, pictureFor("chat-1")], [older]);
    expect(run.messages).toEqual([older]);
    expect(run.of("messages")).toHaveLength(0);
    // Back in its chat (its page painted first), the edit lands once.
    const back = play(run.state, [{ type: "thread_edit", source: "cached_paint", update: [bubble] }, viewOf("chat-1"), viewOf("chat-2"), viewOf("chat-1")]);
    expect(back.messages).toEqual([bubble, picture]);
    expect(back.state.heldEdits.size).toBe(0);
  });

  it("an edit for the chat on screen lands at once", () => {
    expect(play(idle(), [pictureFor("chat-1")]).messages).toEqual([picture]);
  });

  it("an edit for the chat a new view is becoming lands when the view names it", () => {
    // The new chat's id reaches the turn a render after the picture learns it.
    const run = play(idle({ chatId: null }), [pictureFor("new-1"), viewOf("new-1")]);
    expect(run.messages).toEqual([picture]);
  });

  it("held edits never reach another account", () => {
    const run = play(idle(), [viewOf("chat-2"), pictureFor("chat-1"), viewOf("chat-1", 1)]);
    expect(run.messages).toEqual([]);
  });
});

// Review of #3190: a checked send that timed out keeps the delivery's doubt in its Retry entry:
// uncertain reads "Couldn't confirm delivery", certain "wasn't sent".
it.each([true, false])("queues a timed-out checked send as uncertain: %s", (uncertain) => {
  const checked = pending({ clientMessageId: "c1" });
  const run = play(idle({ checking: new Map([["c1", checked]]) }), [{ type: "delivery_timeout", id: "c1", uncertain }]);
  expect(run.state.checking.size).toBe(0);
  expect(headRejectedSend(run.state)).toMatchObject({ clientMessageId: "c1", uncertain });
});
