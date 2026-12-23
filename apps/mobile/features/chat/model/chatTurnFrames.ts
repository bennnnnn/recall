import { CONSENT_REQUIRED_CODE } from "@/lib/api/consentRefusal";
import { phaseStartedAt } from "@/lib/streamStatusLabel";
import { withStreamingPlaceholder } from "@/features/chat/model/partialStream";
import type { PendingSend, RejectedSend } from "@/features/chat/model/sendLogic";
import type { ChatSsePayload } from "@/features/chat/model/sse";
import type { StreamingDraft } from "@/features/chat/model/streamingDraftStore";
import {
  applyAnswerPhoto,
  applyRelatedPrompts,
  applyStreamEndModel,
  buildDoneMergeInput,
  markPhotoPending,
  mergeDoneIntoMessages,
  pendingSaveIdOf,
  relatedPromptsFromEvent,
  shouldIgnoreStoppedStreamEvent,
} from "@/features/chat/model/socketReduce";
import { ANSWER_PHOTO_WAIT_MS } from "@/features/chat/model/wsConnect";
import { refusalCode } from "@/features/chat/model/errorMessage";
import { completionFromDone } from "@/features/chat/model/turnOutcome";
import { DUPLICATE_TURN_POLLS, duplicateTurnPollMs } from "@/features/chat/model/turnReconcile";
import {
  clearStreamingBubble,
  cue,
  headRejectedSend,
  keepStreamedBubble,
  markUnanswered,
  messages,
  queueUnsaved,
  reportError,
  restoreRegenerateBackup,
  type ChatTurnState,
  type Out,
} from "@/features/chat/model/chatTurnCore";

/**
 * Errors whose own action (upgrade, wait for tomorrow, change model, reword) stands in for
 * Retry: a resend is refused the same way. The day's limits and spend caps, a picture's cap
 * and a picture refused for its wording were offered as "wait a moment, then retry" forever
 * (review, 2026-12-04).
 */
const OWN_RECOVERY_CODES = new Set([
  "quota_exceeded", "model_unavailable", "unknown_model",
  "user_spend_cap", "spend_cap", "daily_limit", "content_blocked",
]);

/** A refusal Retry cannot mend, of a message the server did not save: the bubble goes and its
 * text returns to the composer, so nothing looks sent that never was and nothing is retyped. */
function returnsDraft(payload: ChatSsePayload): boolean {
  // A picture's cap is "try again later": its request stays, offered again (review of #2835:
  // returned, its Retry redid the last saved answer instead).
  if (isPictureCap(payload)) return false;
  return payload.user_message_saved === false && OWN_RECOVERY_CODES.has(payload.code ?? "");
}

/** Why a failed send can be offered again: the server says its message is not in the chat. */
function unsavedReason(payload: ChatSsePayload): RejectedSend["reason"] | null {
  if (payload.code === "attachment_rejected") return "attachment_rejected";
  if (payload.code === "busy") return "send_rejected";
  const ownRecovery = OWN_RECOVERY_CODES.has(payload.code ?? "") && !isPictureCap(payload);
  return payload.user_message_saved === false && !ownRecovery ? "send_rejected" : null;
}

function isPictureCap(payload: ChatSsePayload): boolean {
  return refusalCode(payload.code, payload.feature) === "image_spend_cap";
}

function returnUnsaved(out: Out, pending: PendingSend): void {
  const id = pending.messageId;
  if (id) messages(out, (previous) => previous.filter((message) => message.id !== id || message.role !== "user"));
  // A tapped line was never typed: only its bubble goes (as `useRestoreFailedSend`'s).
  if (pending.options.leavesComposer) return;
  out.push({ type: "return_draft", draft: pending.options.composerDraft ?? { text: pending.content, attachment: null } });
}

function onDone(s: ChatTurnState, out: Out, payload: ChatSsePayload, now: number): void {
  s.pending = null;
  s.regenerating = false;
  s.authFallback = null;
  s.regenerateBackup = null;
  s.ttftTurnId = null;
  s.sendingMessageId = null;
  const stoppedId = s.stoppedStreamedId;
  s.stoppedStreamedId = null;
  if (!stoppedId) {
    cue(out, "complete");
    out.push({ type: "announce", key: "chat.reply_ready" });
    // A stopped turn was reported when the user tapped Stop.
    out.push({ type: "outcome", outcome: "report", completion: completionFromDone(payload.completion) });
  }
  s.phase = "idle";
  s.buffer = "";
  const draft = s.draft;
  s.draft = null;
  const done = buildDoneMergeInput(payload, draft, now, stoppedId);
  done.clientMessageId = s.clientMessageId;
  // The reply's photo still on its way: a placeholder holds its place (`answer_photo`).
  const photoUntil = payload.photo_pending ? now + ANSWER_PHOTO_WAIT_MS : undefined;
  messages(out, (previous) => markPhotoPending(mergeDoneIntoMessages(previous, done), done.messageId, photoUntil));
  // The server can charge an undrawn Stop even when no reply is saved.
  if (payload.usage) out.push({ type: "usage", usage: payload.usage });
  // Still saving: the reload that confirms it (`onCommitConfirmed`) waits for the title.
  if (!done.messageId) {
    if (payload.title_due === true) s.titleDue = pendingSaveIdOf(done);
    return;
  }
  // The view's first reply, or a later one the server is naming the chat from ("hi", then a
  // question): the title is waited for either way, over SSE too, which sends no title frame.
  if (!s.firstReply || payload.title_due === true) {
    s.firstReply = true;
    out.push({
      type: "first_reply",
      reply: { titleOnStream: payload.title_pending === true, ...(payload.title_due === true ? { titleDue: true } : {}) },
    });
  }
  out.push({ type: "reply_saved" });
}

function onError(s: ChatTurnState, out: Out, payload: ChatSsePayload, ttftTurnId: string | null | undefined, now: number): void {
  // After `stream_end` only the save was left: the reply came whole and failed to save.
  const saveFailed = s.phase === "finalizing";
  cue(out, "error");
  const frameCode = typeof payload.code === "string" ? payload.code : undefined;
  const code = frameCode === undefined ? undefined : refusalCode(frameCode, payload.feature);
  // The event counts the server's own code: a picture's `daily_limit`, not the phone's wording.
  out.push({ type: "outcome", outcome: "report", completion: "error", code: frameCode });
  // The server ended this turn: a page that ends on its question has no reply coming.
  markUnanswered(s);
  // No consent to outside AI: the consent screen opens, the unsaved message waits as Retry.
  if (payload.code === CONSENT_REQUIRED_CODE) out.push({ type: "consent_required" });
  // Only an unsaved message is offered as Retry (resend); a saved one keeps Regenerate.
  const pending = s.pending;
  s.pending = null;
  out.push({ type: "clear_ttft", turnId: ttftTurnId ?? pending?.messageId });
  s.ttftTurnId = null;
  const reason = unsavedReason(payload);
  if (pending && reason) queueUnsaved(s, out, pending, reason);
  else if (pending && returnsDraft(payload)) returnUnsaved(out, pending);
  s.regenerating = false;
  s.authFallback = null;
  s.stoppedStreamedId = null;
  s.sendingMessageId = null;
  s.phase = "idle";
  const draft = s.draft;
  const partial = (draft?.content ?? s.buffer).trim();
  s.buffer = "";
  if (s.regenerateBackup) {
    restoreRegenerateBackup(s, out);
  } else if (partial) {
    // Keep what the user already saw (as Stop and a dropped connection do), said on the
    // reply itself when it came whole, where it outlasts the banner the next turn clears.
    const keptId = `streamed-${now}`;
    s.draft = null;
    messages(out, (previous) => (previous.some((m) => m.id === "streaming")
      ? keepStreamedBubble(previous, keptId, partial, draft, saveFailed)
      : previous));
    s.stoppedStreamedId = keptId;
  } else {
    clearStreamingBubble(s, out);
  }
  const queuedReason = pending && reason ? headRejectedSend(s)?.reason : undefined;
  reportError(out, {
    message: payload.message, key: "chat.error_generic", code: queuedReason ?? code,
    // A send refused because its chat is gone: the screen asks whether the chat is (chatGone.ts).
    ...(queuedReason && frameCode === "not_found" ? { cause: frameCode } : {}),
  });
}

/**
 * `duplicate`: an earlier send of this message reached the server, which runs that
 * turn. Follow the original request. A retry keeps its identity.
 */
function onDuplicate(s: ChatTurnState, out: Out): void {
  if (s.phase === "idle") return;
  const pending = s.pending;
  s.pending = null;
  s.authFallback = null;
  out.push({
    type: "follow_dropped_turn",
    follow: { via: "duplicate", pending },
    polls: DUPLICATE_TURN_POLLS,
    pollMs: duplicateTurnPollMs,
  });
}

/**
 * What a turn's draft keeps from frame to frame: its search sources, and the server's word
 * that the reply takes no emoji (the `composing` status's `emoji: "none"`).
 */
function turnDraft(draft: StreamingDraft | null): Pick<StreamingDraft, "search_sources" | "noEmoji" | "phases"> {
  return { search_sources: draft?.search_sources, noEmoji: draft?.noEmoji, phases: draft?.phases };
}

/** The turn's steps so far, with `phase` once. */
function withPhase(phases: readonly string[] | undefined, phase: string): readonly string[] {
  return phases?.includes(phase) ? phases : [...(phases ?? []), phase];
}

/** Applies one socket or SSE frame; late deltas after Stop and unknown types change nothing. */
export function applyFrame(
  s: ChatTurnState,
  out: Out,
  payload: ChatSsePayload,
  ttftTurnId: string | null | undefined,
  now: number,
): void {
  if (shouldIgnoreStoppedStreamEvent(payload.type, s.phase !== "idle")) return;
  switch (payload.type) {
    case "start":
      cue(out, "activity");
      out.push({ type: "outcome", outcome: "begin" });
      // The server took the turn: from here a drop is reconciled, never sent twice.
      if (s.pending) s.pending = { ...s.pending, accepted: true };
      s.authFallback = null;
      s.sendingMessageId = null;
      s.phase = "streaming";
      s.buffer = "";
      s.retracted = "";
      // Keep the instant local status instead of blanking it until the first status frame.
      s.draft = {
        content: "",
        status: s.draft?.status,
        statusDetail: s.draft?.statusDetail,
        statusStartedAt: s.draft?.statusStartedAt,
        phases: s.draft?.phases,
      };
      messages(out, (previous) => withStreamingPlaceholder(previous));
      return;
    case "status":
      cue(out, "activity");
      if (typeof payload.phase !== "string") return;
      if (payload.phase === "retract") {
        // The server took back what streamed (a reply that said it couldn't check live
        // facts): the bubble empties for the answer that replaces it.
        s.retracted += s.buffer;
        s.buffer = "";
        s.draft = { ...turnDraft(s.draft), content: "" };
        return;
      }
      out.push({ type: "outcome", outcome: "activity", phase: payload.phase });
      s.draft = {
        content: s.buffer,
        search_sources: s.draft?.search_sources,
        status: payload.phase,
        statusDetail: typeof payload.detail === "string" && payload.detail ? payload.detail : undefined,
        statusStartedAt: phaseStartedAt(s.draft, payload.phase, payload.elapsed_ms, now),
        // The server's word that this reply takes no emoji holds for the rest of the turn.
        noEmoji: payload.emoji === "none" || s.draft?.noEmoji || undefined,
        phases: withPhase(s.draft?.phases, payload.phase),
      };
      return;
    case "token":
      cue(out, "activity");
      s.pending = null;
      out.push({ type: "first_token", turnId: ttftTurnId, frame: payload.type });
      out.push({ type: "outcome", outcome: "token" });
      s.buffer += payload.content ?? "";
      s.draft = { ...turnDraft(s.draft), content: s.buffer, status: undefined, statusDetail: undefined };
      return;
    case "stream_end": {
      s.pending = null;
      out.push({ type: "outcome", outcome: "send_ready" });
      s.phase = "finalizing";
      // The reply is whole: a label from its last step must not outlive it.
      if (s.draft?.status !== undefined) s.draft = { ...turnDraft(s.draft), content: s.draft.content };
      const model = payload.resolved_model;
      if (typeof model === "string" && model) messages(out, (previous) => applyStreamEndModel(previous, model));
      return;
    }
    case "done":
      onDone(s, out, payload, now);
      return;
    case "related_prompts": {
      if (typeof payload.message_id !== "string") return;
      const messageId = payload.message_id;
      const prompts = relatedPromptsFromEvent(payload) ?? [];
      messages(out, (previous) => applyRelatedPrompts(previous, messageId, prompts));
      return;
    }
    case "answer_photo": {
      if (typeof payload.message_id !== "string") return;
      const messageId = payload.message_id;
      const content = typeof payload.content === "string" && payload.content.trim() ? payload.content : null;
      messages(out, (previous) => applyAnswerPhoto(previous, messageId, content));
      return;
    }
    case "title":
      out.push({ type: "title", chatId: s.chatId, title: typeof payload.title === "string" && payload.title.trim() ? payload.title : null });
      return;
    case "error":
      onError(s, out, payload, ttftTurnId, now);
      return;
    case "duplicate":
      onDuplicate(s, out);
      return;
    // `reasoning` is not the answer; the `thinking` status says the model is working.
  }
}
