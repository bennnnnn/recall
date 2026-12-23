import {
  beginRestoreCheck, claimSeen, noteClaim, noteQuestion, noteVerdict, readTurnStatus, refusable, restoreUnderCheck,
  settledVerdict, turnEpoch,
} from "@/features/chat/model/turnStatusRead";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { useAccountSession } from "@/contexts/accountSession";
import type { ChatTurnEvent } from "@/features/chat/model/chatTurnCore";
import {
  PROCESSING_FOLLOW_MAX_MS, REFUSED_POLLS_MAX, matchedTurn, mergeSavedTurn, droppedTurnWaitMs, duplicateTurnPollMs, refusedAfterClaim,
  savedQuestion,
} from "@/features/chat/model/turnReconcile";
import { api, type Message } from "@/lib/api";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";
import { ApiRequestError } from "@/lib/api/errorBody";
import { prioritizeRecovery, recoveryPaused, waitForRecovery } from "@/lib/network/recovery";
import type { Outgoing } from "@/features/chat/model/composerDraftFile";
import type { RejectedSend } from "@/features/chat/model/sendLogic";
import type { OfflineFoot } from "@/features/chat/hooks/useOfflineRetry";
import { isServerId } from "@/lib/serverId";

type Options = {
  chatId: string | null;
  isCurrentView: () => boolean;
  messages: Message[];
  step: (event: ChatTurnEvent) => void;
  /** Which ends of the thread have more pages beyond them (`useChatRouteLoader`'s paging). */
  edges?: { readonly current: PageEdges };
};

/** A saved question alone settles delivery. Its answer can still be in progress. */
export function useTurnRecovery({ chatId, isCurrentView, messages, step, edges = NO_EDGES }: Options) {
  const session = useAccountSession();
  const drafts = useComposerDraftApiOptional();
  const release = drafts?.release;
  const acknowledge = useCallback((id: string) => release?.(id), [release]);
  const { status: restoredStatus, checksEnded } = useRestoredDelivery(chatId, drafts?.restored, step, isCurrentView, acknowledge, edges);

  useEffect(() => {
    // A restored send the page shows saved with no answer yet stays with its own check while it
    // runs, which reads its status: a reply still being written gets the pending-reply follower,
    // a turn that ended with none gets nothing (review of #3190). Released now, the check would
    // end unread. Once the check has ended (`checksEnded` runs this again), the page's word
    // confirms it.
    const ids = new Set<string>();
    for (const row of messages) {
      const id = row.client_message_id;
      if (!id || !isServerId(row.id)) continue;
      if (chatId && restoreUnderCheck(session, chatId, id) &&
        !messages.some((other) => other.role === "assistant" && other.client_message_id === id)) {
        if (row.role === "user") noteQuestion(session, chatId, id);
        continue;
      }
      ids.add(id);
    }
    if (!ids.size) return;
    ids.forEach(acknowledge);
    step({ type: "confirmed", ids });
  }, [messages, acknowledge, step, session, chatId, checksEnded]);

  usePendingReplyFollow(chatId, messages, step, isCurrentView, acknowledge);
  return { acknowledge, status: restoredStatus };
}

/** Follow a reply the server is still writing (its row pending) until it saves or is given up. */
function usePendingReplyFollow(
  chatId: string | null, messages: Message[], step: Options["step"],
  isCurrentView: Options["isCurrentView"], acknowledge: (id: string) => void,
) {
  const session = useAccountSession();
  const { account, getToken } = session;
  // The composer stays available during a delayed commit. A new turn must neither reset
  // this deadline nor become the destination of the previous turn's eventual reply.
  const pending = messages.find((row) => row.pendingSaveId);
  const id = pending?.pendingSaveId;
  const client = pending?.client_message_id;
  // The thread shows its question saved: a lagging read with nothing is no refusal (review of
  // #3190). Before the follower's own effect, which may read at once.
  const questionShown = Boolean(client && savedQuestion(messages, client));
  useEffect(() => {
    if (chatId && client && questionShown) noteQuestion(session, chatId, client);
  }, [session, chatId, client, questionShown]);
  useEffect(() => {
    if (!account || !chatId || !id) return;
    const controller = new AbortController();
    const signal = controller.signal;
    const done = prioritizeRecovery(12_000);
    // A pending reply follows a turn the server took (its stream or a read saw the claim).
    if (client) noteClaim(session, chatId, client);
    let poll = 0;
    let failures = 0; // Reads failed in a row.
    let delivered = false;
    let quietPolls = 0;
    const startedAt = Date.now();
    const finish = (rows: Message[], failed = false) => {
      if (signal.aborted || !isCurrentView()) return;
      const pair = client ? matchedTurn({ messages: rows, state: "completed" }, client) : null;
      const reply = client ? pair?.[1] : rows.find((row) => row.role === "assistant" && row.id === id);
      if (reply) step({ type: "commit_confirmed" });
      else if (!delivered && client) step({ type: "delivery_timeout", id: client, uncertain: !failed });
      step({ type: "thread_edit", source: "page_refresh", update: (previous) => {
        if (!previous.some((row) => row.pendingSaveId === id)) return previous;
        if (pair) return mergeSavedTurn(previous, pair, false);
        return previous.flatMap((row) => {
          if (row.pendingSaveId !== id) return [row];
          if (reply) return [{ ...reply, renderKey: row.renderKey ?? row.id }];
          return row.content ? [{ ...row, pendingSaveId: undefined, replyNotSaved: failed, saveUnconfirmed: !failed }] : [];
        });
      } });
    };
    const check = async () => {
      if (signal.aborted || !isCurrentView()) return;
      const token = getToken();
      if (!token) return;
      let backoff = 0;
      let failed = false;
      try {
        if (client) {
          const status = await readTurnStatus(session, token, chatId, client, signal);
          if (signal.aborted || !isCurrentView()) return;
          // No rows and no claim now means the server refused it, nothing saved. Retry at once.
          if (refusedAfterClaim(refusable(session, chatId, client), status, client)) return finish(status.messages, true);
          // A long processing run must not spend the budget for lagging reads.
          quietPolls = status.state === "processing" ? 0 : quietPolls + 1;
          if (!delivered && (status.state === "cancelled" || status.messages.some((row) => row.client_message_id === client && isServerId(row.id)))) {
            delivered = true;
            acknowledge(client);
            step({ type: "confirmed", ids: new Set([client]) });
          }
          if (matchedTurn(status, client) || status.state === "failed" || status.state === "cancelled") return finish(status.messages, status.state === "failed");
        } else if (isServerId(id)) {
          const page = await api.listMessages(token, chatId, { around: id, limit: 4, signal });
          if (page.messages.some((row) => row.id === id)) return finish(page.messages);
        } else return finish([]);
      } catch (error) {
        // Deleted on another device: the chat goes, and nothing more is asked of it (a lookup
        // that kept the last processing state polled the gone chat for as long as it was open).
        // Its question, if never confirmed, goes back to New chat with the chat's deletion
        // (useUnsentOfDeletedChats).
        if (forgetChatIfGone(chatId, error)) return;
        if (error instanceof ApiRequestError) backoff = error.retryAfterMs ?? 0;
        failed = true;
      }
      if (signal.aborted || !isCurrentView()) return;
      // Refusals (Retry-After) wait their turn, up to a point: a run of failed reads past it gives
      // the reply up, even one a read saw at work (review of #3190: it polled on for good).
      failures = failed ? failures + 1 : 0;
      if (failures >= REFUSED_POLLS_MAX || Date.now() - startedAt > PROCESSING_FOLLOW_MAX_MS) return finish([]);
      if ((client ? quietPolls > 12 : poll >= 12) && !backoff) return finish([]);
      await waitForRecovery(droppedTurnWaitMs(Math.random, duplicateTurnPollMs(poll++)), signal, backoff);
      if (!signal.aborted) void check();
    };
    void waitForRecovery(2000, signal).then(check);
    return () => { done(); controller.abort(); };
  }, [session, account, getToken, chatId, id, client, step, isCurrentView, acknowledge]);
}

export type PageEdges = { older: boolean; newer: boolean };
const NO_EDGES = { current: { older: false, newer: false } };

/** Where rows dated `at` go in the thread: their place in time order, or null past an end with
 * more pages beyond it (Load earlier or newer would page from them and skip the rows between). */
function placeAt(previous: Message[], at: string, edges: PageEdges): number | null {
  const index = previous.findIndex((row) => row.created_at > at || row.id === "streaming");
  if (index < 0) return edges.newer ? null : previous.length;
  return index === 0 && edges.older ? null : index;
}

/** Put a restored send's saved pair in the thread. A cold open may have no local bubble: the
 * pair goes in time order, never under a newer turn, and never past a pageable end. */
function installPair(previous: Message[], pair: Message[], edges: PageEdges): Message[] {
  const merged = mergeSavedTurn(previous, pair, false);
  if (merged !== previous) return merged;
  const index = placeAt(previous, pair[0].created_at, edges);
  return index === null ? previous : [...previous.slice(0, index), ...pair, ...previous.slice(index)];
}

/** Hand a saved question to the pending-reply follower before releasing its draft.
 * A later page may already have installed the answer while the lookup was in flight. */
function restoreQuestion(previous: Message[], question: Message | undefined, processing: boolean, edges: PageEdges): Message[] {
  const id = question?.client_message_id;
  if (!question || !id || previous.some((row) => row.role === "assistant" && row.client_message_id === id)) return previous;
  const existing = previous.findIndex((row) => row.id === question.id || row.client_message_id === id);
  const index = existing >= 0 ? existing : placeAt(previous, question.created_at, edges);
  if (index === null) return previous; // Past a pageable end, as above.
  const rows = [question];
  if (processing) rows.push({
    id: "streamed-" + id, role: "assistant", content: "", created_at: question.created_at,
    model: null, client_message_id: id, pendingSaveId: id,
  });
  return [...previous.slice(0, index), ...rows, ...previous.slice(index + Number(existing >= 0))];
}

/**
 * A restored send's status read found it: its saved pair, or its question (a reply still being
 * written gets the pending-reply follower), goes in the thread, and the send is confirmed; a
 * cancelled turn is confirmed too. False when the read found none of these.
 */
function settleFound(
  delivery: Awaited<ReturnType<typeof readTurnStatus>>, id: string, step: Options["step"],
  acknowledge: (id: string) => void, edges: { readonly current: PageEdges },
): boolean {
  const pair = matchedTurn(delivery, id);
  const question = delivery.messages.find((row) =>
    row.role === "user" && row.client_message_id === id && isServerId(row.id));
  if (pair || question) {
    const processing = delivery.state === "processing";
    step({ type: "thread_edit", source: "page_refresh", update: (previous) =>
      pair ? installPair(previous, pair, edges.current) : restoreQuestion(previous, question, processing, edges.current) });
  }
  if (!pair && !question && delivery.state !== "cancelled") return false;
  step({ type: "confirmed", ids: new Set([id]) });
  acknowledge(id);
  return true;
}

/** Restore only the identified submission. A running claim can precede both database rows. */
function useRestoredDelivery(
  chatId: string | null, restored: Outgoing[] | undefined, step: Options["step"],
  isCurrentView: Options["isCurrentView"], acknowledge: (id: string) => void, edges: { readonly current: PageEdges },
) {
  const session = useAccountSession();
  const { account, getToken } = session;
  const [status, setStatus] = useState<{ owner: string; chat: string; key: string } | null>(null);
  // Checks ended so far: a saved question the page held back while its check ran is confirmed
  // when the check ends (review of #3190: a check that gave up left it under Retry beside it).
  const [checksEnded, setChecksEnded] = useState(0);
  useEffect(() => {
    // One sent again this sign-in (a Retry moved its epoch) is the live turn's: never checked here.
    const items = restored?.filter((item) => item.key === chatId && turnEpoch(session, chatId, item.id) === 0);
    if (!account || !chatId || !items?.length) {
      setStatus(null);
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    const current = () => !signal.aborted && isCurrentView();
    const end = prioritizeRecovery(12_000);
    const working = new Set<string>();
    const show = () => {
      if (current()) setStatus({ owner: account, chat: chatId,
        key: working.size ? "chat.delivery_processing" : "chat.delivery_checking" });
    };
    const recover = async (item: Outgoing) => {
      const { id, text } = item;
      // A Retry sends it again (useChatTurnActions): this check, and what it would find, are
      // about the sending before, and stop.
      const epoch = turnEpoch(session, chatId, id);
      const mine = () => current() && turnEpoch(session, chatId, id) === epoch;
      const restore = (uncertain: boolean) => {
        if (!mine() || !noteVerdict(session, chatId, id, uncertain, epoch)) return;
        step({ type: "restore_outgoing", chatId, id, text, ...(uncertain ? { uncertain } : {}) });
      };
      // Found unsent before in this session, and not sent again since: surely unsent, Retry again
      // at once; uncertain, one read, since the reply may have saved since and a second send
      // would duplicate it.
      const settled = settledVerdict(session, chatId, id);
      if (settled === false) return restore(false);
      // A claim seen before these checks restarted (another chat opened and closed) still
      // stands: the turn is at work until a read says otherwise.
      if (claimSeen(session, chatId, id)) working.add(id);
      let failures = 0; // Reads failed in a row.
      let quietPolls = 0;
      const startedAt = Date.now();
      for (let poll = 0; mine(); poll++) {
        if (poll || recoveryPaused.get()) {
          const delay = poll ? droppedTurnWaitMs(Math.random, duplicateTurnPollMs(poll - 1)) : 0;
          await waitForRecovery(delay, signal);
        }
        if (!mine()) return;
        const token = getToken();
        if (!token) return;
        try {
          const delivery = await readTurnStatus(session, token, chatId, id, signal);
          if (!mine()) return;
          failures = 0;
          if (settleFound(delivery, id, step, acknowledge, edges)) return;
          // A claim the server released with nothing saved is a refused turn: confirmed unsent.
          // The claim seen holds across reruns of these checks, until a Retry sends it again.
          if (refusedAfterClaim(refusable(session, chatId, id), delivery, id)) return restore(false);
          // Only consecutive inconclusive reads spend the quiet budget.
          quietPolls = delivery.state === "processing" ? 0 : quietPolls + 1;
          if (delivery.state === "processing") working.add(id);
          else working.delete(id);
          show();
        } catch (error) {
          // Deleted on another device: the chat goes, and its gone turn is asked no more (one
          // that read "processing" kept polling the gone chat while it stayed open).
          if (!mine()) return;
          // Its words go back to New chat with the chat's deletion (useUnsentOfDeletedChats).
          if (forgetChatIfGone(chatId, error)) return;
          show();
          // A refusal (Retry-After) is no answer, up to a point: a run of failed reads past it
          // offers Retry, uncertain, even for a turn a read saw at work (review of #3190).
          if (++failures >= REFUSED_POLLS_MAX) return restore(true);
          if (error instanceof ApiRequestError && error.retryAfterMs) continue;
        }
        if ((quietPolls >= 6 || (settled && !claimSeen(session, chatId, id))) && !working.has(id)) return restore(true);
        // Still "processing" past the server's running claim: a machine died mid-save (review of #3190).
        if (Date.now() - startedAt > PROCESSING_FOLLOW_MAX_MS) return restore(true);
      }
    };
    show();
    void Promise.all(items.map((item) => {
      const ended = beginRestoreCheck(session, chatId, item.id);
      return recover(item).finally(() => {
        ended();
        setChecksEnded((count) => count + 1);
      });
    })).then(() => {
      end();
      if (current()) setStatus(null);
    });
    return () => { controller.abort(); end(); };
  }, [session, account, chatId, getToken, isCurrentView, restored, acknowledge, step, edges]);
  return { status: status?.owner === account && status.chat === chatId ? status.key : null, checksEnded };
}

/** Keep the server's cooldown off the Retry button, even when switching chats. */
export function useDeliveryNotice(rejected: RejectedSend | null, status: string | null, unacknowledged: string | null) {
  const [slow, setSlow] = useState<string | null>(null);
  useEffect(() => {
    if (!unacknowledged) return;
    const timer = setTimeout(() => setSlow(unacknowledged), 3000);
    return () => { clearTimeout(timer); setSlow(null); };
  }, [unacknowledged]);
  const until = rejected?.retryAt ?? 0;
  // Each cooldown is marked over when it ends, whichever chat is open then: back in its chat
  // after it, its first render already offers Retry (a timer the switch cleared would show the
  // "Too many attempts" line for a render, and announce it).
  const [over, setOver] = useState<ReadonlySet<number>>(() => new Set());
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());
  useEffect(() => {
    if (!until || over.has(until) || timers.current.has(until)) return;
    timers.current.set(until, setTimeout(() => {
      timers.current.delete(until);
      setOver((ended) => new Set(ended).add(until));
    }, Math.max(0, until - Date.now())));
  }, [until, over]);
  useEffect(() => {
    const pending = timers.current;
    return () => pending.forEach(clearTimeout);
  }, []);
  const waiting = until > 0 && !over.has(until);
  const statusKey = waiting ? rejected?.retryNotice
    : slow && slow === unacknowledged ? "chat.waiting_server" : status;
  const deliveryFoot = useMemo<OfflineFoot | null>(() => statusKey
    ? { statusKey, cardKey: null, checking: true, onRetry: () => {} } : null, [statusKey]);
  return { deliveryFoot, rejectedSend: waiting ? null : rejected };
}
