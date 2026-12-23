import type { Message } from "@/lib/api";
import { isAbortError } from "@/lib/api/abort";
import { ApiRequestError } from "@/lib/api/errorBody";
import { refusalCode } from "@/features/chat/model/errorMessage";
import { popLastAssistantMessage, restoreAssistantMessage } from "@/features/chat/model/regenerateLogic";
import type { PendingSend } from "@/features/chat/model/sendLogic";
import {
  duplicateTurnPollMs,
  mergeReconciledPage,
  OPENED_TURN_POLLS,
  SSE_DROPPED_TURN_POLLS,
} from "@/features/chat/model/turnReconcile";
import type { ChatWsFallbackSignal, ChatWsTransport } from "@/features/chat/model/wsTransport";
import { applyFrame } from "@/features/chat/model/chatTurnFrames";
import {
  canRegenerate,
  clearStreamingBubble,
  clearUnanswered,
  markUnanswered,
  cue,
  dropUndispatchedRetry,
  endPassedCooldown,
  keepLeftSends,
  keepStreamedBubble,
  messages,
  openStream,
  preservePartialStream,
  queueUnsaved,
  recheckLeftSends,
  reportError,
  restoreRegenerateBackup,
  setRejected,
  type ChatTurnCommand,
  type ChatTurnEvent,
  type ChatTurnState,
  type ChatTurnStep,
  type Out,
} from "@/features/chat/model/chatTurnCore";

/** Stop may still have a final frame in flight; a fresh socket keeps it off the next turn. */
function leaveStoppedTurn(s: ChatTurnState, out: Out): void {
  if (!s.stoppedStreamedId) return;
  out.push({ type: "drop_socket" });
  s.stoppedStreamedId = null;
}

function onSend(s: ChatTurnState, out: Out, event: Extract<ChatTurnEvent, { type: "send" }>, now: number): void {
  const { content, options, retrying, clientMessageId } = event;
  cue(out, "reset");
  // The dots the composer raised at the tap are this send's: it takes them over.
  if (s.earlyDots !== null && s.earlyDots === s.attempt) s.earlyDots = null;
  const attempt = (s.attempt += 1);
  clearUnanswered(s);
  leaveStoppedTurn(s, out);
  // Its own bubble, or the one painted at the tap again if a reload took it away.
  const bubbleId = options?.skipUserBubble ? options.trackSendingMessageId : `local-${now}-${attempt}`;
  s.clientMessageId = clientMessageId;
  const trackedId = bubbleId ?? null;
  if (bubbleId) {
    const bubble: Message = {
      id: bubbleId,
      client_message_id: clientMessageId,
      role: "user",
      content,
      model: null,
      local_image_uri: options?.localImageUri ?? null,
      local_file_uri: options?.localFileUri ?? null,
      local_file_name: options?.localFileName ?? null,
      local_file_content_type: options?.localFileContentType ?? null,
      created_at: new Date(now).toISOString(),
    };
    messages(out, (previous) => previous.some((message) => message.id === bubbleId)
      ? previous.map((row) => row.id === bubbleId ? { ...row, client_message_id: clientMessageId } : row)
      : [...previous, bubble]);
  }
  const draft = options?.composerDraft;
  s.pending = {
    content,
    messageId: trackedId,
    retryingRejected: retrying != null,
    dispatched: false,
    // One name for every send of this message (a replay, Retry): the server runs it once.
    clientMessageId,
    sentAt: now,
    options: {
      ...options,
      skipUserBubble: false,
      trackSendingMessageId: undefined,
      attachmentIds: options?.attachmentIds?.slice(),
      composerDraft: draft ? { ...draft, attachment: draft.attachment ? { ...draft.attachment } : null } : undefined,
      clientGeo: options?.clientGeo ? { ...options.clientGeo } : options?.clientGeo,
    },
  };
  s.ttftTurnId = trackedId;
  openStream(s, out, options?.attachmentIds?.length ? "reading_files" : undefined);
}

function onRegenerateUi(s: ChatTurnState, out: Out, current: Message[]): void {
  s.attempt += 1;
  leaveStoppedTurn(s, out);
  s.clientMessageId = undefined;
  // A new reply is asked for: left mid-way, it may be followed again (review of #2838).
  clearUnanswered(s);
  s.pending = null;
  s.ttftTurnId = null;
  out.push({ type: "clear_ttft" });
  s.regenerating = true;
  s.regenerateBackup = popLastAssistantMessage(current).backup;
  out.push({ type: "pop_for_regenerate" });
  openStream(s, out);
}

function onStop(s: ChatTurnState, out: Out, now: number): void {
  if (s.openedFollow) {
    endOpenedFollow(s, out);
    return;
  }
  if (s.phase !== "idle") markUnanswered(s);
  else if (s.chatId) setRejected(s, s.chatId, []);
  cue(out, "stopped");
  out.push({ type: "outcome", outcome: "report", completion: "stopped" });
  s.attempt += 1;
  s.earlyDots = null;
  // A turn still waiting to go out (for its chat's page, or the socket) never will: its
  // bubble goes now, and its sender returns the draft unless the page read already took it.
  const unsent = s.pending?.dispatched === false ? s.pending : null;
  out.push({ type: "withdraw_unsent", chatId: s.chatId, pending: s.pending });
  if (unsent) messages(out, (previous) => previous.filter((message) => message.id !== unsent.messageId));
  s.pending = null;
  s.authFallback = null;
  s.regenerating = false;
  out.push({ type: "clear_ttft", turnId: s.ttftTurnId });
  s.ttftTurnId = null;
  const streamedChars = s.draft ? s.retracted.length + s.draft.content.length : undefined;
  out.push({ type: "stop_sse", streamedChars });
  out.push({ type: "cancel_socket", streamedChars });
  s.phase = "idle";
  s.sendingMessageId = null;
  const draft = s.draft;
  const retracted = s.retracted;
  s.buffer = "";
  s.retracted = "";
  s.draft = null;
  // The server keeps the previous answer until it commits a replacement:
  // a stop with no replacement tokens restores that answer.
  const backup = s.regenerateBackup;
  s.regenerateBackup = null;
  const stoppedId = `streamed-${now}`;
  messages(out, (previous) => {
    const streamingMsg = previous.find((m) => m.id === "streaming");
    if (!streamingMsg) return previous;
    const content = draft?.content ?? streamingMsg.content;
    if (content.trim()) return keepStreamedBubble(previous, stoppedId, content, draft);
    // Nothing came in place of a reply the server took back to search: it saves that one.
    if (retracted.trim()) return keepStreamedBubble(previous, stoppedId, retracted, draft);
    return restoreAssistantMessage(previous, backup);
  });
  // The server's late `done` reconciles this bubble instead of appending a duplicate.
  s.stoppedStreamedId = stoppedId;
}

function onViewChanged(s: ChatTurnState, out: Out, chatId: string | null, session: number, now: number): void {
  s.authFallback = null;
  s.openedFollow = false;
  if (session === s.session) keepLeftSends(s, out); // Never replayed on navigation.
  s.checking = new Map();
  s.following = null;
  s.clientMessageId = undefined;
  s.attempt += 1;
  dropUndispatchedRetry(s, out);
  s.pending = null;
  // Rejected sends and held edits wait across chats and newer sends, never into another account.
  if (session !== s.session) {
    s.rejected = new Map();
    s.heldEdits = new Map();
    s.unanswered = new Set();
  }
  s.session = session;
  s.chatId = chatId;
  if (chatId) recheckLeftSends(s, chatId, now);
  const held = chatId ? s.heldEdits.get(chatId) : undefined;
  if (chatId && held) {
    const rest = new Map(s.heldEdits);
    rest.delete(chatId);
    s.heldEdits = rest;
    for (const update of held) messages(out, update);
  }
  s.buffer = "";
  s.firstReply = false;
  s.regenerateBackup = null;
  s.stoppedStreamedId = null;
  s.regenerating = false;
  s.ttftTurnId = null;
  out.push({ type: "clear_ttft" });
  s.draft = null;
  s.phase = "idle";
  s.sendingMessageId = null;
  s.earlyDots = null;
}

/** An edit naming its chat changes the list only while that chat is on screen. */
export function editLands(s: ChatTurnState, chatId: string | undefined): boolean {
  return chatId === undefined || chatId === s.chatId;
}

/**
 * The turn itself is unchanged; edits reach the list in the order they arrive. One made for
 * another chat waits for that chat (onViewChanged): a picture that finished after the user
 * left, or before its new chat's id reached the screen (a render later), or while a reopened
 * chat's page read was out.
 */
function onThreadEdit(s: ChatTurnState, out: Out, event: Extract<ChatTurnEvent, { type: "thread_edit" }>): void {
  const { update, chatId } = event;
  const apply = typeof update === "function" ? update : () => update;
  if (editLands(s, chatId)) messages(out, apply);
  else if (chatId) s.heldEdits = new Map(s.heldEdits).set(chatId, [...(s.heldEdits.get(chatId) ?? []), apply]);
}

/** The server took this send (`start`, or a token shown): a dropped connection is not a rejection. */
function serverTookSend(s: ChatTurnState, pending: PendingSend | null): boolean {
  return !s.regenerateBackup && (s.phase === "finalizing" || Boolean(pending?.accepted) || s.buffer.trim().length > 0);
}

function settleWithServerPage(s: ChatTurnState, out: Out, page: Message[]): void {
  out.push({ type: "clear_ttft", turnId: s.ttftTurnId });
  s.ttftTurnId = null;
  s.sendingMessageId = null;
  s.phase = "idle";
  s.buffer = "";
  s.draft = null;
  messages(out, (previous) => mergeReconciledPage(previous, page));
  cue(out, "complete");
  onCommitConfirmed(s, out);
}

function onCommitConfirmed(s: ChatTurnState, out: Out) {
  if (!s.firstReply) {
    s.firstReply = true;
    // The reply came with a reload, not its stream: no title follows it.
    out.push({ type: "first_reply", reply: { titleOnStream: false } });
  }
  out.push({ type: "reply_saved" });
}

function settleDroppedSocketTurn(s: ChatTurnState, out: Out, pending: PendingSend | null, messageSaved: boolean, now: number): void {
  if (s.phase === "idle") return;
  s.phase = "idle";
  const hadContent = s.buffer.trim().length > 0;
  const draft = s.draft;
  const failedBackup = s.regenerateBackup;
  s.regenerateBackup = null;
  s.buffer = "";
  s.draft = null;
  s.sendingMessageId = null;
  if (!hadContent) {
    out.push({ type: "clear_ttft", turnId: s.ttftTurnId ?? pending?.messageId });
    s.ttftTurnId = null;
  }
  const keptId = `streamed-${now}`;
  messages(out, (previous) => {
    if (!previous.some((m) => m.id === "streaming")) return previous;
    if (hadContent) return keepStreamedBubble(previous, keptId, draft?.content, draft);
    return restoreAssistantMessage(previous, failedBackup);
  });
  cue(out, "error");
  if (hadContent) {
    reportError(out, { key: "chat.error_connection_lost" });
  } else if (!failedBackup) {
    if (pending && !messageSaved) {
      queueUnsaved(s, out, pending, "send_rejected");
      reportError(out, { key: "common.unreachable", code: pending.uncertain ? "send_uncertain" : "send_rejected" });
    } else {
      reportError(out, { key: "chat.error_connection_lost" });
    }
  }
}

/**
 * What a refused SSE stream said (its `ApiRequestError`), reported as the socket's error frame
 * is: a 503 `unavailable` says Recall is unavailable, where it said "Couldn't reach the server".
 */
function refusalReport(error: unknown): { message?: string; code?: string } {
  if (!(error instanceof ApiRequestError) || !error.code) return {};
  return { message: error.detail || undefined, code: refusalCode(error.code, error.fields.feature) };
}

function settleFailedSend(
  s: ChatTurnState,
  out: Out,
  failure: { error: unknown; ttftTurnId: string | null; pending: PendingSend | null; messageSaved: boolean },
  now: number,
): void {
  const { error, ttftTurnId, pending, messageSaved } = failure;
  out.push({ type: "clear_ttft", turnId: ttftTurnId ?? pending?.messageId });
  s.ttftTurnId = null;
  s.sendingMessageId = null;
  s.phase = "idle";
  if (!preservePartialStream(s, out, now)) {
    clearStreamingBubble(s, out);
    if (pending && !messageSaved && (!isAbortError(error) || pending.clientMessageId)) {
      if (error instanceof ApiRequestError && error.retryAfterMs) {
        const retryNotice = error.status === 429 ? "common.rate_limited" : "common.service_unavailable";
        return queueUnsaved(s, out, { ...pending, retryAt: now + error.retryAfterMs, retryNotice }, "send_rejected");
      }
      queueUnsaved(s, out, pending, "send_rejected");
      reportError(out, { key: "common.unreachable", code: pending.uncertain ? "send_uncertain" : "send_rejected" });
      return;
    }
  }
  reportError(out, { key: "common.unreachable", ...refusalReport(error) });
}

function onSocketFallback(s: ChatTurnState, out: Out, transport: ChatWsTransport, signal: ChatWsFallbackSignal, now: number): void {
  if (signal.reason === "unauthorized") {
    // The server refuses auth before it takes the turn: only this refusal is safe to replay over SSE.
    const fallback = s.authFallback;
    if (!fallback && signal.duringTurn) {
      applyFrame(s, out, signal.payload, s.ttftTurnId, now);
      return;
    }
    s.authFallback = null;
    if (fallback?.transport === transport) out.push({ type: "retry_fallback", fallback });
    return;
  }
  if (signal.reason === "closed_unread" && signal.duringTurn) {
    // Closed (idle, or over the socket cap) without reading this send: replay it, unseen.
    const fallback = s.authFallback;
    if (fallback?.transport === transport) {
      s.authFallback = null;
      out.push({ type: "retry_fallback", fallback });
      return;
    }
  }
  // A probe found the socket dead before `start`: the send may or may not have arrived.
  // A message carries its name, so the server runs a replay of it once.
  const armed = s.authFallback;
  const unacknowledged = signal.reason === "unresponsive" && signal.duringTurn && armed?.transport === transport;
  if (unacknowledged && armed?.idempotent) {
    s.authFallback = null;
    out.push({ type: "retry_fallback", fallback: armed });
    return;
  }
  if (signal.reason === "first_event_timeout" && s.pending?.clientMessageId) {
    const pending = s.pending;
    s.pending = null;
    s.authFallback = null;
    out.push({ type: "follow_dropped_turn", follow: { via: "socket", pending }, claimed: serverTookSend(s, pending) });
    return;
  }
  if (signal.reason === "first_event_timeout" || unacknowledged) {
    // No event does not prove the server missed the request: keep the bubble, never replay.
    s.authFallback = null;
    s.pending = null;
    out.push({ type: "clear_ttft", turnId: s.ttftTurnId });
    s.ttftTurnId = null;
    s.sendingMessageId = null;
    s.buffer = "";
    restoreRegenerateBackup(s, out);
    reportError(out, { key: "common.unreachable" });
    cue(out, "error");
    return;
  }
  if (!signal.duringTurn) return;
  const pending = s.pending;
  s.pending = null;
  if (serverTookSend(s, pending) && s.phase !== "idle") {
    // The server finishes a turn whose socket dropped (and saves it on a deploy).
    out.push({ type: "follow_dropped_turn", follow: { via: "socket", pending }, claimed: true });
    return;
  }
  settleDroppedSocketTurn(s, out, pending, false, now);
}

function onSendFailed(s: ChatTurnState, out: Out, error: unknown, ttftTurnId: string | null, now: number): void {
  const pending = s.pending;
  s.pending = null;
  // Explicit Stop is consumed by useChatTransport. An internal abort or EOF before
  // acknowledgement leaves the original request in doubt.
  const uncertain = pending?.clientMessageId && !(error instanceof ApiRequestError);
  if ((uncertain || serverTookSend(s, pending)) && s.phase !== "idle") {
    // Named SSE and socket producers both finish on the server after a drop.
    out.push({
      type: "follow_dropped_turn", follow: { via: "sse", pending, error, ttftTurnId },
      claimed: serverTookSend(s, pending), polls: SSE_DROPPED_TURN_POLLS,
    });
    return;
  }
  settleFailedSend(s, out, { error, ttftTurnId, pending, messageSaved: false }, now);
}

function onRegenerateFailed(s: ChatTurnState, out: Out, error: unknown, now: number): void {
  s.phase = "idle";
  if (preservePartialStream(s, out, now)) s.regenerateBackup = null;
  else restoreRegenerateBackup(s, out);
  reportError(out, { key: "common.unreachable", ...refusalReport(error) });
}

/** Typing dots under the bubble the composer just painted, before its send goes out. */
function onDotsBegin(s: ChatTurnState, out: Out): void {
  if (s.phase !== "idle") return;
  s.attempt += 1;
  s.clientMessageId = undefined;
  s.earlyDots = s.attempt;
  leaveStoppedTurn(s, out);
  openStream(s, out);
}

/** The early dots come down: the send went to image generation, or nowhere. */
function onDotsCancelled(s: ChatTurnState, out: Out, attempt: number): void {
  if (s.earlyDots === attempt) s.earlyDots = null;
  // Not this send's any more: a Stop, another turn or another view took them down.
  if (s.attempt !== attempt) return;
  s.attempt += 1;
  clearStreamingBubble(s, out);
  s.phase = "idle";
}

/**
 * A reply past `stream_end` whose `done` never came (its connection gone quiet): the
 * server has the turn, so leave that connection and reload the chat until the saved
 * reply lands, as after a drop. A regenerated reply has no new message to find there;
 * it settles as a dropped one at once.
 */
function onUnconfirmedReply(s: ChatTurnState, out: Out, now: number): void {
  if (s.phase !== "finalizing") return;
  // A late `done` then reaches nothing: the socket and stream it would come on are closed.
  out.push({ type: "abort_sse" });
  out.push({ type: "drop_socket" });
  if (s.regenerateBackup) {
    settleDroppedSocketTurn(s, out, null, true, now);
    return;
  }
  out.push({ type: "follow_dropped_turn", follow: { via: "socket", pending: null }, claimed: true });
}

/**
 * A page just read ends on the user's own message, sent moments ago, with no turn in this
 * view: the user left the chat mid-reply, and the server is still writing it. The typing
 * bubble shows while the chat is read again until the reply lands; Stop or another chat
 * ends the wait (the composer shows Stop, so no send can), and polls that run out leave the thread as it was, with no error.
 */
function onFollowOpenedTurn(s: ChatTurnState, out: Out, messageId: string, clientMessageId?: string): void {
  if (s.phase !== "idle" || s.pending) return;
  // The question is this view's own, stopped or refused: no reply is coming.
  if (s.chatId && s.unanswered.has(s.chatId)) return;
  s.attempt += 1;
  s.openedFollow = true;
  s.clientMessageId = clientMessageId;
  leaveStoppedTurn(s, out);
  openStream(s, out);
  out.push({
    type: "follow_dropped_turn",
    follow: { via: "opened", messageId },
    claimed: true, // Its question is saved and the server is still writing its reply.
    polls: OPENED_TURN_POLLS,
    pollMs: duplicateTurnPollMs,
  });
}

/** Stop while an opened chat's reply is followed: only the wait ends. This view sent nothing, so
 * no stop is reported, no connection cancelled and no stopped bubble kept (review of #2838). */
function endOpenedFollow(s: ChatTurnState, out: Out): void {
  s.openedFollow = false;
  s.attempt += 1;
  clearStreamingBubble(s, out);
  s.phase = "idle";
}

/** The follow of a turn this view lost sight of has its answer: the reply, or how it ended. */
function onDroppedTurn(s: ChatTurnState, out: Out, event: Extract<ChatTurnEvent, { type: "dropped_turn" }>, now: number): void {
  const { follow, result } = event;
  // A late answer of a follow that already ended (Stop, another chat), or one this view's
  // opened follow outlived: neither touches the turn on screen now (review of #2838).
  if ((follow.via === "opened") !== s.openedFollow) return;
  // Still this follow's own: a deletion (onChatGone) or a confirmation may have taken it already.
  const owned = follow.via !== "opened" && follow.pending !== undefined && s.following === follow.pending;
  if (follow.via === "opened") s.openedFollow = false;
  else s.following = null;
  if (result.state === "gone") {
    if (owned && follow.pending && !result.questionSaved) {
      queueUnsaved(s, out, follow.pending, "send_rejected");
    }
    clearStreamingBubble(s, out);
    s.phase = "idle";
    return;
  }
  if (result.state === "answered" && result.page) {
    settleWithServerPage(s, out, result.page);
    return;
  }
  if (result.state === "processing" && s.clientMessageId) {
    const id = s.clientMessageId;
    if (owned && follow.pending && !result.questionSaved) {
      s.checking = new Map(s.checking).set(id, follow.pending);
    }
    const draft = s.draft;
    s.pending = null;
    s.phase = "idle";
    s.buffer = "";
    s.draft = null;
    s.sendingMessageId = null;
    out.push({ type: "clear_ttft", turnId: s.ttftTurnId });
    s.ttftTurnId = null;
    messages(out, (previous) => previous.map((row) => row.id === "streaming"
      ? { ...row, id: `streamed-${now}`, content: draft?.content ?? "", client_message_id: id, pendingSaveId: id }
      : row));
    return;
  }
  if (follow.via === "opened") {
    // Nothing was this view's to lose: the typing bubble goes, quietly.
    clearStreamingBubble(s, out);
    s.phase = "idle";
    return;
  }
  // An inconclusive lookup keeps the same ID and gets distinct wording on Retry.
  const messageSaved = result.state !== "missing" && !(result.state === "unknown" && follow.pending?.clientMessageId);
  const pending = follow.pending && result.state === "unknown" ? { ...follow.pending, uncertain: true } : follow.pending;
  if (follow.via === "duplicate" || follow.via === "socket") settleDroppedSocketTurn(s, out, pending, messageSaved, now);
  else settleFailedSend(s, out, { error: follow.error, ttftTurnId: follow.ttftTurnId, pending, messageSaved }, now);
}

/**
 * A send from before launch that the server never saved, back as Retry in its own chat's queue:
 * the chat it names, not the open one, since a restore may run before the view says which is open.
 */
function restoreOutgoing(s: ChatTurnState, event: Extract<ChatTurnEvent, { type: "restore_outgoing" }>) {
  // One entry per message, kept whole (its file too): a later verdict (surely unsent after
  // uncertain) changes only its wording (review of #3190).
  const queue = s.rejected.get(event.chatId) ?? [];
  const kept = queue.find((item) => item.clientMessageId === event.id);
  if (kept) {
    if (kept.uncertain !== event.uncertain) {
      setRejected(s, event.chatId, queue.map((item) => item === kept ? { ...item, uncertain: event.uncertain } : item));
    }
    return;
  }
  const composerDraft = { text: event.text, attachment: null, offlineId: event.id };
  setRejected(s, event.chatId, [...queue, {
    uncertain: event.uncertain, content: event.text, options: { offlineId: event.id, composerDraft }, messageId: null,
    retryingRejected: false, dispatched: true, clientMessageId: event.id, reason: "send_rejected",
  }]);
}

/**
 * The open chat was deleted (here, on another device, found by any read): every send it still
 * checks (a dropped connection's, one handed to its pending reply) goes under Retry, unsent,
 * before the deletion's give-back takes the chat's Retry queue to New chat. Each reader used
 * to queue its own before forgetting the chat, and another reader's 404 lost it (review of #3190).
 */
function onChatGone(s: ChatTurnState, out: Out): void {
  const live = s.pending && !s.pending.takenBack ? [s.pending] : [];
  const unconfirmed = [...(s.following ? [s.following] : []), ...s.checking.values(), ...live];
  s.following = null;
  s.checking = new Map();
  for (const pending of unconfirmed) queueUnsaved(s, out, { ...pending, uncertain: false }, "send_rejected");
  // Given back once. The mark lives on the send its sender holds, as Stop's does: one still
  // connecting returns no draft of its own to the deleted chat.
  if (s.pending && live.length) s.pending.takenBack = "page";
}

/** Retire retry entries proven saved, or queue a checked send that timed out. */
function reconcileDelivery(
  s: ChatTurnState, out: Out, event: Extract<ChatTurnEvent, { type: "confirmed" | "delivery_timeout" }>,
) {
  if (!s.chatId) return;
  const queue = s.rejected.get(s.chatId) ?? [];
  if (event.type === "delivery_timeout") {
    const pending = s.checking.get(event.id);
    if (pending) {
      queueUnsaved(s, out, { ...pending, uncertain: event.uncertain }, "send_rejected");
      s.checking = new Map([...s.checking].filter(([id]) => id !== event.id));
    }
    return;
  }
  if (event.type === "confirmed") {
    if (s.checking.size) s.checking = new Map([...s.checking].filter(([id]) => !event.ids.has(id)));
    // Its question saved: a deletion has nothing of it to give back.
    if (s.following?.clientMessageId && event.ids.has(s.following.clientMessageId)) s.following = null;
    const kept = queue.filter((item) => !item.clientMessageId || !event.ids.has(item.clientMessageId));
    if (kept.length !== queue.length) setRejected(s, s.chatId, kept);
  }
}

/**
 * A step that starts following a dropped turn: its send is the one followed, and its bubble
 * recovers. A step that moved to a new attempt (Stop, a new send) ended the follow before it
 * without a settle: its send is followed no more (review of #3190: a deletion gave a stopped
 * question back to New chat).
 */
function noteFollow(s: ChatTurnState, out: Out, attemptBefore: number): void {
  if (s.attempt !== attemptBefore) s.following = null;
  const follow = out.find((command) => command.type === "follow_dropped_turn");
  if (follow?.type !== "follow_dropped_turn") return;
  if (follow.follow.via !== "opened") s.following = follow.follow.pending ?? null;
  if (s.draft) s.draft = { ...s.draft, status: "recovering", statusDetail: undefined };
}

/** One step of the chat turn at `now`: the next state and what useChat must do, in order. */
export function reduceChatTurn(state: ChatTurnState, event: ChatTurnEvent, now: number): ChatTurnStep {
  const s = { ...state };
  const out: ChatTurnCommand[] = [];
  switch (event.type) {
    case "view_changed":
      onViewChanged(s, out, event.chatId, event.session, now);
      break;
    case "send":
      onSend(s, out, event, now);
      break;
    case "send_dispatched": {
      // Retry stays offered while the handshake runs; it is used up only when sending begins.
      if (event.retrying && s.chatId) setRejected(s, s.chatId, (s.rejected.get(s.chatId) ?? []).filter((item) => item !== event.retrying));
      if (s.pending) s.pending = { ...s.pending, dispatched: true };
      break;
    }
    case "fallback_armed":
      s.authFallback = event.fallback;
      break;
    case "regenerate_ui":
      // Only from rest: during a reply it would cut that reply and start a second
      // stream (the button is hidden then, not refused).
      if (s.phase === "idle") onRegenerateUi(s, out, event.messages);
      break;
    case "regenerate_backup":
      s.regenerateBackup = event.backup;
      break;
    case "regenerate":
      if (!canRegenerate(s)) break;
      cue(out, "reset");
      if (s.stoppedStreamedId) {
        out.push({ type: "drop_socket" });
        s.stoppedStreamedId = null;
      }
      if (!s.regenerating) onRegenerateUi(s, out, event.messages);
      s.attempt += 1;
      break;
    case "regenerate_cancelled":
      restoreRegenerateBackup(s, out);
      break;
    case "stop":
      onStop(s, out, now);
      break;
    case "frame":
      applyFrame(s, out, event.payload, event.ttftTurnId, now);
      break;
    case "socket_fallback":
      onSocketFallback(s, out, event.transport, event.signal, now);
      break;
    case "send_failed":
      onSendFailed(s, out, event.error, event.ttftTurnId, now);
      break;
    case "regenerate_failed":
      onRegenerateFailed(s, out, event.error, now);
      break;
    case "dropped_turn":
      onDroppedTurn(s, out, event, now);
      break;
    case "commit_confirmed":
      onCommitConfirmed(s, out);
      break;
    case "restore_outgoing":
      restoreOutgoing(s, event);
      break;
    case "delivery_timeout":
    case "confirmed":
      reconcileDelivery(s, out, event);
      break;
    case "rejected_draft_restored":
      if (s.chatId) setRejected(s, s.chatId, (s.rejected.get(s.chatId) ?? []).slice(1));
      break;
    case "rejected_dropped":
      setRejected(s, event.chatId, []);
      break;
    case "chat_gone":
      onChatGone(s, out);
      break;
    case "dots_begin":
      onDotsBegin(s, out);
      break;
    case "dots_cancelled":
      onDotsCancelled(s, out, event.attempt);
      break;
    case "send_waiting":
      s.sendingMessageId = event.messageId;
      break;
    case "unconfirmed_reply":
      onUnconfirmedReply(s, out, now);
      break;
    case "follow_opened_turn":
      onFollowOpenedTurn(s, out, event.messageId, event.clientMessageId);
      break;
    case "thread_edit":
      onThreadEdit(s, out, event);
      break;
  }
  noteFollow(s, out, state.attempt);
  endPassedCooldown(s, now);
  return { state: s, commands: out };
}
