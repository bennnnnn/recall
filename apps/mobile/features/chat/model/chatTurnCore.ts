import type { Message } from "@/lib/api";
import type { StreamingDraft } from "@/features/chat/model/streamingDraftStore";
import { restoreAssistantMessage } from "@/features/chat/model/regenerateLogic";
import { replaceStreamingMessageWithPartial, withStreamingPlaceholder } from "@/features/chat/model/partialStream";
import type { ComposerSendDraft, PendingSend, RejectedSend, SendMessageOptions } from "@/features/chat/model/sendLogic";
import type { ChatSsePayload } from "@/features/chat/model/sse";
import type { TurnUsage } from "@/features/chat/model/socketReduce";
import type { ChatTurnOutcomeProperties } from "@/features/chat/model/latencyReporter";
import type { DroppedTurnResult } from "@/features/chat/model/turnReconcile";
import type { ChatWsFallbackSignal, ChatWsTransport, WsSendFallback } from "@/features/chat/model/wsTransport";
import type { ThreadEditSource, ThreadUpdate } from "@/features/chat/model/threadEdit";

/**
 * The chat turn as one state machine (code-health audit CLAR-04): a send or regenerate
 * opens a turn, socket and SSE frames move it, Stop, a failure or a new view closes it.
 * `reduceChatTurn` (chatTurnState.ts) is pure; useChat holds the state and runs the
 * commands it returns. The state lives outside React render state on purpose: every
 * token changes it, and a re-render per token is what the streaming draft store avoids.
 */
type ChatTurnPhase = "idle" | "streaming" | "finalizing";

/** A WebSocket send the server may still refuse before `start`; replayed over SSE then. */
type AuthFallback = WsSendFallback;

export type ChatTurnState = {
  /** The chat on screen, in which sign-in session; rejected sends are kept per chat. */
  chatId: string | null;
  session: number;
  /**
   * Edits made for a chat while another was on screen (a picture that finished after the
   * user left its chat, or before its new chat reached the screen), applied in order when
   * that chat is shown.
   */
  heldEdits: ReadonlyMap<string, readonly ((previous: Message[]) => Message[])[]>;
  phase: ChatTurnPhase;
  /** The optimistic user bubble still showing "Sending". */
  sendingMessageId: string | null;
  /** Bumped by each send, regenerate, Stop and new view; an older attempt's result is stale. */
  attempt: number;
  /** The send in flight until the server answers it. */
  pending: PendingSend | null;
  /** Survives the first token, until this turn settles. */
  clientMessageId?: string;
  /** Sends the server never saved, per chat, kept until retried or stopped. */
  rejected: ReadonlyMap<string, readonly RejectedSend[]>;
  /** Still awaiting proof of delivery after the foreground wait ended. */
  checking: ReadonlyMap<string, PendingSend>;
  /** The send a dropped connection's follow is checking (`follow_dropped_turn`), until it settles. */
  following: PendingSend | null;
  /** The reply streamed so far, and the streaming bubble's draft. */
  buffer: string;
  draft: StreamingDraft | null;
  /**
   * What this turn drew and the server then took back (a `retract` status). A Stop reports
   * it with what is on screen, as the server counts everything it sent; with nothing on
   * screen in its place, Stop puts it back, as the server then saves it.
   */
  retracted: string;
  /** The bubble Stop or an error committed; a late `done` reconciles it in place. */
  stoppedStreamedId: string | null;
  /** Regenerate shows; `regenerateBackup` is the answer it replaces until a new one lands. */
  regenerating: boolean;
  regenerateBackup: Message | null;
  /** The optimistic user message, for the first-token latency sample. */
  ttftTurnId: string | null;
  /** This view announced its first reply. */
  firstReply: boolean;
  authFallback: AuthFallback | null;
  /** The attempt whose typing dots went up at the tap, before its send was dispatched. */
  earlyDots: number | null;
  /**
   * Chats where this view's own last turn ended with no reply (a Stop, an error frame): a
   * page there that ends on its question is no turn still running (`follow_opened_turn`).
   */
  unanswered: ReadonlySet<string>;
  /** The turn on screen is a chat opened mid-reply (`follow_opened_turn`): nothing this view sent. */
  openedFollow: boolean;
};

/** What to do when a turn the server took is not found after its connection dropped. */
export type DroppedTurnFollow =
  | { via: "socket"; pending: PendingSend | null }
  /** The server answered `duplicate`: an earlier send of this message took the turn. */
  | { via: "duplicate"; pending: PendingSend | null }
  | { via: "sse"; pending: PendingSend | null; error: unknown; ttftTurnId: string | null }
  /** A chat opened while its turn still ran on the server: the reply to `messageId`, on screen already. */
  | { via: "opened"; messageId: string };

export type ChatTurnEvent =
  | { type: "view_changed"; chatId: string | null; session: number }
  | { type: "send"; content: string; options?: SendMessageOptions; retrying?: RejectedSend; clientMessageId: string }
  /** Typing dots under a bubble the composer just painted, before its send goes out. */
  | { type: "dots_begin" }
  /** Those dots come down: the send went to image generation, or nowhere. */
  | { type: "dots_cancelled"; attempt: number }
  /** A send waits for the reply still saving; its bubble says "Sending". */
  | { type: "send_waiting"; messageId: string }
  /** A reply past `stream_end` whose `done` never came (its connection gone quiet). */
  | { type: "unconfirmed_reply" }
  /** A page just read ends on the user's `messageId`, sent moments ago: its reply may still be coming. */
  | { type: "follow_opened_turn"; messageId: string; clientMessageId?: string }
  | { type: "send_dispatched"; retrying?: RejectedSend }
  | { type: "fallback_armed"; fallback: AuthFallback }
  | { type: "regenerate_ui"; messages: Message[] }
  | { type: "regenerate_backup"; backup: Message }
  | { type: "regenerate"; messages: Message[] }
  | { type: "regenerate_cancelled" }
  | { type: "stop" }
  | { type: "frame"; payload: ChatSsePayload; ttftTurnId?: string | null }
  | { type: "socket_fallback"; transport: ChatWsTransport; signal: ChatWsFallbackSignal }
  | { type: "send_failed"; error: unknown; ttftTurnId: string | null }
  | { type: "regenerate_failed"; error?: unknown }
  | { type: "dropped_turn"; follow: DroppedTurnFollow; result: DroppedTurnResult }
  | { type: "restore_outgoing"; chatId: string; id: string; text: string; uncertain?: boolean }
  | { type: "delivery_timeout"; id: string; uncertain?: boolean }
  | { type: "commit_confirmed" }
  | { type: "confirmed"; ids: ReadonlySet<string> }
  | { type: "rejected_draft_restored" }
  /** The chat was deleted: its unsent sends went back to New chat's composer. */
  | { type: "rejected_dropped"; chatId: string }
  /** The open chat was deleted: what it still checks goes under Retry, for New chat to take. */
  | { type: "chat_gone" }
  /** Any other change to the thread on screen (threadEdit.ts names every writer). */
  | {
      type: "thread_edit";
      source: ThreadEditSource;
      update: ThreadUpdate;
      /** The chat the edit belongs to: held while the screen shows another chat. */
      chatId?: string;
    };

export type ChatTurnCommand =
  | { type: "messages"; update: (previous: Message[]) => Message[] }
  /** Pops the last answer for Regenerate; a backup found in the newest list comes back as `regenerate_backup`. */
  | { type: "pop_for_regenerate" }
  | { type: "cue"; cue: "reset" | "activity" | "complete" | "error" | "stopped" }
  | { type: "outcome"; outcome: "begin" }
  | { type: "outcome"; outcome: "token" }
  | { type: "outcome"; outcome: "send_ready" }
  | { type: "outcome"; outcome: "activity"; phase: string }
  | { type: "outcome"; outcome: "report"; completion: ChatTurnOutcomeProperties["completion"]; code?: string }
  | { type: "first_token"; turnId: string | null | undefined; frame: string }
  | { type: "clear_ttft"; turnId?: string | null }
  | { type: "announce"; key: string }
  | { type: "consent_required" }
  /** A send the server refused before saving it, for a reason Retry cannot mend (the day's
   * limit, a spend cap, a picture's cap or wording): its text goes back to the composer. */
  | { type: "return_draft"; draft: ComposerSendDraft }
  /** The server's words when it sent some, else `key` translated. */
  // `cause`: the server's own code when an unsaved send is reported as its retry (a chat gone).
  | { type: "report_error"; message?: string; key: string; code?: string; cause?: string }
  | { type: "first_reply"; reply: FirstReply }
  /** A new chat's title, which followed the first reply's `done` on its stream (null: none came). */
  | { type: "title"; chatId: string | null; title: string | null }
  /** A reply was saved: its chat moved up the drawer's list, which reads it again on its next open. */
  | { type: "reply_saved" }
  | { type: "usage"; usage: TurnUsage }
  | { type: "drop_socket" }
  | { type: "abort_sse" }
  /** The user's Stop over SSE: said to the server, then the stream closes (a stream that only
   * closes is a drop, which the server finishes and saves). `streamedChars` as on the socket. */
  | { type: "stop_sse"; streamedChars?: number }
  | { type: "cancel_socket"; streamedChars?: number }
  | { type: "retry_fallback"; fallback: AuthFallback }
  /** `claimed`: the stream showed the server took the turn (`start`, `duplicate`, a token, a chat
   * opened mid-turn), worked out as the follow begins, before the reducer lets the send go. */
  | { type: "follow_dropped_turn"; follow: DroppedTurnFollow; claimed: boolean; polls?: number; pollMs?: (poll: number) => number }
  /**
   * Stop came before this send (null: a regeneration) went out: it stops waiting for the
   * opened chat's page (`openedPage.ts`) and is marked taken back, so its sender returns the draft.
   */
  | { type: "withdraw_unsent"; chatId: string | null; pending: PendingSend | null };

export type ChatTurnStep = { state: ChatTurnState; commands: ChatTurnCommand[] };

/** A view's first saved reply; `titleOnStream`: the chat's title follows on the turn's stream. */
export type FirstReply = { titleOnStream: boolean };

/** The handlers update a copy of the state and append the commands it implies, in order. */
export type Out = ChatTurnCommand[];

export function initialChatTurnState(chatId: string | null, session: number): ChatTurnState {
  return {
    chatId, session, heldEdits: new Map(), phase: "idle", sendingMessageId: null, attempt: 0, pending: null,
    rejected: new Map(), checking: new Map(), following: null,
    buffer: "", draft: null, retracted: "", stoppedStreamedId: null, regenerating: false, regenerateBackup: null,
    ttftTurnId: null, firstReply: false, authFallback: null, earlyDots: null, unanswered: new Set(), openedFollow: false,
  };
}

/** This view's turn in the open chat ended with no reply (`ChatTurnState.unanswered`). */
export function markUnanswered(s: ChatTurnState): void {
  if (!s.chatId || s.unanswered.has(s.chatId)) return;
  s.unanswered = new Set(s.unanswered).add(s.chatId);
}

/** A new send in the open chat: its reply may be followed again. */
export function clearUnanswered(s: ChatTurnState): void {
  if (!s.chatId || !s.unanswered.has(s.chatId)) return;
  const rest = new Set(s.unanswered);
  rest.delete(s.chatId);
  s.unanswered = rest;
}

/** At rest, or the regenerate `regenerate_ui` already opened (typing shows while the location is read). */
export function canRegenerate(state: ChatTurnState): boolean {
  return state.phase === "idle" || state.regenerating;
}

/** The first send the server never saved in this chat, offered as Retry. */
export function headRejectedSend(state: ChatTurnState): RejectedSend | null {
  return state.chatId ? state.rejected.get(state.chatId)?.[0] ?? null : null;
}

export function messages(out: Out, update: (previous: Message[]) => Message[]): void {
  out.push({ type: "messages", update });
}

export function cue(out: Out, value: Extract<ChatTurnCommand, { type: "cue" }>["cue"]): void {
  out.push({ type: "cue", cue: value });
}

export function reportError(out: Out, error: { message?: string; key: string; code?: string; cause?: string }): void {
  out.push({ type: "report_error", ...error });
}

export function setRejected(s: ChatTurnState, chatId: string, queue: readonly RejectedSend[]): void {
  const next = new Map(s.rejected);
  if (queue.length > 0) next.set(chatId, queue);
  else next.delete(chatId);
  s.rejected = next;
}

/** The server never saved this send: drop its bubble and keep it as Retry. */
export function queueUnsaved(s: ChatTurnState, out: Out, pending: PendingSend, reason: RejectedSend["reason"]): void {
  // A live send given back with its deleted chat is never queued again (its failure, its follow).
  if (!s.chatId || (pending.dispatched && pending.takenBack)) return;
  const rejected: RejectedSend = { ...pending, reason };
  // One entry per message: a send queued again (a check's verdict after a Retry's refusal)
  // replaces its earlier entry.
  const queue = (s.rejected.get(s.chatId) ?? []).filter((item) =>
    !pending.clientMessageId || item.clientMessageId !== pending.clientMessageId);
  setRejected(s, s.chatId, rejected.retryingRejected ? [rejected, ...queue] : [...queue, rejected]);
  const id = rejected.messageId;
  if (id) messages(out, (previous) => previous.filter((message) => message.id !== id || message.role !== "user"));
}

/** The open chat's next Retry whose cooldown already ended waits no more: it never had a timer
 * (it became the head after its time passed), so it shows Retry at once (review of #3190). */
export function endPassedCooldown(s: ChatTurnState, now: number): void {
  const [head, ...rest] = (s.chatId && s.rejected.get(s.chatId)) || [];
  // The head a Retry is sending keeps its identity: its dispatch takes it off the queue by it.
  if (head?.clientMessageId && head.clientMessageId === s.pending?.clientMessageId) return;
  if (s.chatId && head?.retryAt && head.retryAt <= now) setRejected(s, s.chatId, [{ ...head, retryAt: undefined }, ...rest]);
}

/** How long a chat returned to has for its page to show a left send saved before Retry shows. */
const LEFT_SEND_CONFIRM_MS = 15_000;

/**
 * Leaving cancels the readers and detaches a live send. What none of them saw saved (`start`
 * precedes any save) stays on the old chat as uncertain Retry until a matching row retires it.
 */
export function keepLeftSends(s: ChatTurnState, out: Out): void {
  const left = [...s.checking.values(), ...(s.following ? [s.following] : []), ...(s.pending?.dispatched ? [s.pending] : [])];
  for (const pending of left) {
    if (!pending.clientMessageId || pending.takenBack) continue;
    queueUnsaved(s, out, { ...pending, uncertain: true, leftUnconfirmed: true }, "send_rejected");
  }
}

/** Back in a chat: its page has a moment to show a left send saved before Retry is offered (a
 * reply that went on while away is no failure). Nothing new shows meanwhile: no notice, no Retry. */
export function recheckLeftSends(s: ChatTurnState, chatId: string, now: number): void {
  const queue = s.rejected.get(chatId);
  if (!queue?.some((item) => item.leftUnconfirmed)) return;
  setRejected(s, chatId, queue.map((item) =>
    item.leftUnconfirmed ? { ...item, retryAt: now + LEFT_SEND_CONFIRM_MS } : item));
}

/** A retry of a rejected send that never left the phone takes its bubble with it. */
export function dropUndispatchedRetry(s: ChatTurnState, out: Out): void {
  const retry = s.pending;
  if (retry?.retryingRejected && !retry.dispatched) {
    const id = retry.messageId;
    messages(out, (previous) => previous.filter((message) => message.id !== id));
  }
}

export function clearStreamingBubble(s: ChatTurnState, out: Out): void {
  s.draft = null;
  if (s.phase === "finalizing") s.phase = "streaming";
  messages(out, (previous) => previous.filter((message) => message.id !== "streaming"));
}

export function restoreRegenerateBackup(s: ChatTurnState, out: Out): void {
  s.regenerating = false;
  const backup = s.regenerateBackup;
  s.regenerateBackup = null;
  // Into the replacement's place, so a message sent meanwhile stays below it.
  messages(out, (previous) => restoreAssistantMessage(previous, backup));
  clearStreamingBubble(s, out);
  s.phase = "idle";
}

/** Keep what the user already saw as a stopped answer; false when nothing streamed. */
export function preservePartialStream(s: ChatTurnState, out: Out, now: number): boolean {
  const draft = s.draft;
  const partial = (draft?.content ?? s.buffer).trim();
  s.buffer = "";
  if (!partial) return false;
  const keptId = `streamed-${now}`;
  s.draft = null;
  messages(out, (previous) => replaceStreamingMessageWithPartial(previous, partial, draft, keptId));
  return true;
}

/**
 * The streaming bubble with what streamed so far, kept as a stopped answer under `id`.
 * `notSaved`: the reply came whole (`stream_end`) and its save failed, said on the reply.
 */
export function keepStreamedBubble(
  previous: Message[],
  id: string,
  content: string | undefined,
  draft: StreamingDraft | null,
  notSaved = false,
): Message[] {
  return previous.map((m) => (m.id === "streaming"
    ? {
        ...m,
        id,
        content: content ?? m.content,
        search_sources: draft?.search_sources ?? m.search_sources,
        ...(notSaved ? { replyNotSaved: true } : { generationStopped: true }),
      }
    : m));
}

/** Opens the streaming bubble: typing dots at once, without waiting for the server. */
export function openStream(s: ChatTurnState, out: Out, status?: string): void {
  s.phase = "streaming";
  s.sendingMessageId = null;
  s.buffer = "";
  s.retracted = "";
  s.draft = { content: "", status };
  messages(out, (previous) => withStreamingPlaceholder(previous));
}
