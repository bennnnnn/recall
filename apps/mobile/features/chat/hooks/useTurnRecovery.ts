import { isGone } from "@/lib/api/gone";
import {
  noteRestoreClaim, noteSettledRestore, readTurnStatus, restoreClaimed, settledRestore,
} from "@/features/chat/model/turnStatusRead";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { useAccountSession } from "@/contexts/accountSession";
import type { ChatTurnEvent } from "@/features/chat/model/chatTurnCore";
import {
  REFUSED_POLLS_MAX, matchedTurn, mergeSavedTurn, droppedTurnWaitMs, duplicateTurnPollMs, refusedAfterClaim,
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
};

/** A saved question alone settles delivery. Its answer can still be in progress. */
export function useTurnRecovery({ chatId, isCurrentView, messages, step }: Options) {
  const session = useAccountSession();
  const { account, getToken } = session;
  const drafts = useComposerDraftApiOptional();
  const release = drafts?.release;
  const acknowledge = useCallback((id: string) => release?.(id), [release]);
  const restoredStatus = useRestoredDelivery(chatId, drafts?.restored, step, isCurrentView, acknowledge);

  const restored = drafts?.restored;
  useEffect(() => {
    const ids = new Set<string>();
    for (const row of messages) {
      if (row.client_message_id && isServerId(row.id)) ids.add(row.client_message_id);
    }
    if (!ids.size) return;
    handOffRestoredQuestions(messages, restored, chatId, step);
    ids.forEach(acknowledge);
    step({ type: "confirmed", ids });
  }, [messages, acknowledge, step, restored, chatId]);

  // The composer stays available during a delayed commit. A new turn must neither reset
  // this deadline nor become the destination of the previous turn's eventual reply.
  const pending = messages.find((row) => row.pendingSaveId);
  const id = pending?.pendingSaveId;
  const client = pending?.client_message_id;
  useEffect(() => {
    if (!account || !chatId || !id) return;
    const controller = new AbortController();
    const signal = controller.signal;
    const done = prioritizeRecovery(12_000);
    let poll = 0;
    let refused = 0;
    let delivered = false;
    let processing = false;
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
      try {
        if (client) {
          const status = await readTurnStatus(session, token, chatId, client, signal);
          if (signal.aborted || !isCurrentView()) return;
          // A pending reply follows a turn whose claim a read or its stream already saw: no rows
          // and no claim now means the server refused it, nothing saved. Retry at once.
          if (refusedAfterClaim(true, status, client)) return finish(status.messages, true);
          processing = status.state === "processing";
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
        if (forgetChatIfGone(chatId, error)) return;
        if (error instanceof ApiRequestError) backoff = error.retryAfterMs ?? 0;
      }
      if (signal.aborted || !isCurrentView()) return;
      // Refusals (Retry-After) wait their turn, up to a point: past it the reply is given up.
      if (backoff && ++refused >= REFUSED_POLLS_MAX) backoff = 0;
      if (poll >= 12 && !processing && !backoff) return finish([]);
      await waitForRecovery(droppedTurnWaitMs(Math.random, duplicateTurnPollMs(poll++)), signal, backoff);
      if (!signal.aborted) void check();
    };
    void waitForRecovery(2000, signal).then(check);
    return () => { done(); controller.abort(); };
  }, [session, account, getToken, chatId, id, client, step, isCurrentView, acknowledge]);
  return { acknowledge, status: restoredStatus };
}

/** A restored send the page shows saved, with no answer yet: the pending-reply follower takes
 * it before the release ends its lookup (else an answer saved later stays unseen until another
 * page read, the follower of opened turns only waiting on recent ones). */
function handOffRestoredQuestions(
  messages: Message[], restored: Outgoing[] | undefined, chatId: string | null, step: Options["step"],
): void {
  const here = new Set(restored?.filter((item) => item.key === chatId).map((item) => item.id));
  for (const row of messages) {
    const id = row.client_message_id;
    if (row.role !== "user" || !id || !here.has(id) || !isServerId(row.id)) continue;
    if (messages.some((other) => other.role === "assistant" && other.client_message_id === id)) continue;
    step({ type: "thread_edit", source: "page_refresh", update: (previous) => restoreQuestion(previous, row, true) });
  }
}

/** Hand a saved question to the pending-reply follower before releasing its draft.
 * A later page may already have installed the answer while the lookup was in flight. */
function restoreQuestion(previous: Message[], question: Message | undefined, processing: boolean): Message[] {
  const id = question?.client_message_id;
  if (!question || !id || previous.some((row) => row.role === "assistant" && row.client_message_id === id)) return previous;
  const existing = previous.findIndex((row) => row.id === question.id || row.client_message_id === id);
  const next = previous.findIndex((row) => row.created_at > question.created_at || row.id === "streaming");
  const index = existing >= 0 ? existing : next >= 0 ? next : previous.length;
  const rows = [question];
  if (processing) rows.push({
    id: "streamed-" + id, role: "assistant", content: "", created_at: question.created_at,
    model: null, client_message_id: id, pendingSaveId: id,
  });
  return [...previous.slice(0, index), ...rows, ...previous.slice(index + Number(existing >= 0))];
}

/** Restore only the identified submission. A running claim can precede both database rows. */
function useRestoredDelivery(
  chatId: string | null, restored: Outgoing[] | undefined, step: Options["step"],
  isCurrentView: Options["isCurrentView"], acknowledge: (id: string) => void,
) {
  const session = useAccountSession();
  const { account, getToken } = session;
  const [status, setStatus] = useState<{ owner: string; chat: string; key: string } | null>(null);
  useEffect(() => {
    const items = restored?.filter((item) => item.key === chatId);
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
    const restore = (id: string, text: string, uncertain: boolean) => {
      noteSettledRestore(session, id, uncertain);
      step({ type: "restore_outgoing", chatId, id, text, ...(uncertain ? { uncertain } : {}) });
    };
    const recover = async (item: Outgoing) => {
      const { id, text } = item;
      // Found unsent before in this session, and not sent again since (a Retry forgets the
      // verdict, useChatTurnActions): surely unsent, Retry again at once; uncertain, one read,
      // since the reply may have saved since and a second send would duplicate it.
      const settled = settledRestore(session, id);
      if (settled === false) return restore(id, text, false);
      // A claim seen before these checks restarted (another chat opened and closed) still
      // stands: the turn is at work until a read says otherwise.
      if (restoreClaimed(session, id)) working.add(id);
      let refused = 0;
      for (let poll = 0; current(); poll++) {
        if (poll || recoveryPaused.get()) {
          const delay = poll ? droppedTurnWaitMs(Math.random, duplicateTurnPollMs(poll - 1)) : 0;
          await waitForRecovery(delay, signal);
        }
        if (!current()) return;
        const token = getToken();
        if (!token) return;
        try {
          const delivery = await readTurnStatus(session, token, chatId, id, signal);
          if (!current()) return;
          const pair = matchedTurn(delivery, id);
          const question = delivery.messages.find((row) =>
            row.role === "user" && row.client_message_id === id && isServerId(row.id));
          if (pair || question) {
            step({ type: "thread_edit", source: "page_refresh", update: (previous) => {
              if (!pair) return restoreQuestion(previous, question, delivery.state === "processing");
              const merged = mergeSavedTurn(previous, pair, false);
              if (merged !== previous) return merged;
              // A cold open may have no local bubble. Never append an old pair under a newer turn.
              const index = previous.findIndex((row) => row.created_at > pair[0].created_at || row.id === "streaming");
              return index < 0 ? [...previous, ...pair] : [...previous.slice(0, index), ...pair, ...previous.slice(index)];
            } });
          }
          if (pair || question || delivery.state === "cancelled") {
            step({ type: "confirmed", ids: new Set([id]) });
            acknowledge(id);
            return;
          }
          // A claim the server released with nothing saved is a refused turn: confirmed unsent.
          // The claim seen holds across reruns of these checks, until a Retry sends it again.
          if (refusedAfterClaim(restoreClaimed(session, id), delivery, id)) return restore(id, text, false);
          if (delivery.state === "processing") {
            working.add(id);
            noteRestoreClaim(session, id);
          } else working.delete(id);
          show();
        } catch (error) {
          // Deleted on another device: the chat goes, and its gone turn is asked no more (one
          // that read "processing" kept polling the gone chat while it stayed open).
          if (!current()) return;
          if (isGone(error)) {
            // The deletion listener returns rejected text to New chat synchronously.
            restore(id, text, true);
            forgetChatIfGone(chatId, error);
            return;
          }
          show();
          // A refusal (Retry-After) is no answer, up to a point: past it Retry is offered.
          if (error instanceof ApiRequestError && error.retryAfterMs && ++refused < REFUSED_POLLS_MAX) continue;
        }
        if ((poll >= 5 || settled) && !working.has(id)) return restore(id, text, true);
      }
    };
    show();
    void Promise.all(items.map(recover)).then(() => {
      end();
      if (current()) setStatus(null);
    });
    return () => { controller.abort(); end(); };
  }, [session, account, chatId, getToken, isCurrentView, restored, acknowledge, step]);
  return status?.owner === account && status.chat === chatId ? status.key : null;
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
