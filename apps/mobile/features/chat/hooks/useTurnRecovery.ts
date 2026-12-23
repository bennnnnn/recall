import { useCallback, useEffect, useRef } from "react";

import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { useAccountSession } from "@/contexts/accountSession";
import type { ChatTurnEvent } from "@/features/chat/model/chatTurnCore";
import { matchedTurn, mergeSavedTurn, droppedTurnWaitMs, duplicateTurnPollMs } from "@/features/chat/model/turnReconcile";
import { api, type Message } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { isServerId } from "@/lib/serverId";

type Options = {
  chatId: string | null;
  isCurrentView: () => boolean;
  messages: Message[];
  step: (event: ChatTurnEvent) => void;
};

/** A saved question alone settles delivery. Its answer can still be in progress. */
export function useTurnRecovery({ chatId, isCurrentView, messages, step }: Options) {
  const { account, getToken } = useAccountSession();
  const drafts = useComposerDraftApiOptional();
  const release = drafts?.release;
  const restored = drafts?.restored;
  const acknowledge = useCallback((id: string) => release?.(id), [release]);

  useEffect(() => {
    const token = getToken();
    if (!account || !chatId || !token || !restored?.length) return;
    const controller = new AbortController();
    for (const { id, key, text } of restored) {
      if (key !== chatId) continue;
      const retry = () => {
        if (!controller.signal.aborted && isCurrentView()) step({ type: "restore_outgoing", id, text });
      };
      void api.turnStatus(token, chatId, id, controller.signal).then((status) => {
        if (controller.signal.aborted || !isCurrentView()) return;
        if (status.messages.some((row) => row.client_message_id === id && isServerId(row.id))) acknowledge(id);
        else retry();
      }, retry);
    }
    return () => controller.abort();
  }, [account, getToken, chatId, isCurrentView, restored, acknowledge, step]);

  useEffect(() => {
    const ids = new Set<string>();
    for (const row of messages) {
      if (row.client_message_id && isServerId(row.id)) ids.add(row.client_message_id);
    }
    if (!ids.size) return;
    ids.forEach(acknowledge);
    step({ type: "confirmed", ids });
  }, [messages, acknowledge, step]);

  // The composer stays available during a delayed commit. A new turn must neither reset
  // this deadline nor become the destination of the previous turn's eventual reply.
  // A foreground page can replace a saving row before the status poll
  // returns. Only its own saved assistant confirms that row's title intent.
  const lastPage = useRef({ account, chatId, messages });
  useEffect(() => {
    const previous = lastPage.current;
    lastPage.current = { account, chatId, messages };
    if (!account || !chatId || account !== previous.account || chatId !== previous.chatId || !isCurrentView()) return;
    for (const row of previous.messages) {
      if (!row.titleDue || !row.pendingSaveId || messages.some((m) => m.pendingSaveId === row.pendingSaveId)) continue;
      const reply = messages.find((m) => m.role === "assistant" &&
        (m.id === row.pendingSaveId || Boolean(row.client_message_id && m.client_message_id === row.client_message_id)));
      if (reply && isServerId(reply.id) && !reply.pendingSaveId && !reply.replyNotSaved && !reply.saveUnconfirmed) {
        step({ type: "commit_confirmed", titleDue: true });
        break;
      }
    }
  }, [account, chatId, messages, isCurrentView, step]);

  const pending = messages.find((row) => row.pendingSaveId);
  const id = pending?.pendingSaveId;
  const client = pending?.client_message_id;
  const titleDue = pending?.titleDue === true;
  useEffect(() => {
    if (!account || !chatId || !id) return;
    const controller = new AbortController();
    const signal = controller.signal;
    let timer: ReturnType<typeof setTimeout>;
    let poll = 0;
    let delivered = false;
    const finish = (rows: Message[], failed = false) => {
      if (signal.aborted || !isCurrentView()) return;
      const pair = client ? matchedTurn({ messages: rows, state: "completed" }, client) : null;
      const reply = client ? pair?.[1] : rows.find((row) => row.role === "assistant" && row.id === id);
      if (reply) {
        if (titleDue) lastPage.current = { account, chatId, messages: lastPage.current.messages.filter((row) => row.pendingSaveId !== id) };
        step({ type: "commit_confirmed", titleDue });
      }
      else if (!delivered && client) step({ type: "delivery_timeout", id: client });
      step({ type: "thread_edit", source: "page_refresh", update: (previous) => {
        if (!previous.some((row) => row.pendingSaveId === id)) return previous;
        // The server's rows take the saving ones' place, so the title wait goes with them.
        if (pair) return mergeSavedTurn(previous, pair, false);
        return previous.flatMap((row) => {
          if (row.pendingSaveId !== id) return [row];
          if (reply) return [{ ...reply, renderKey: row.renderKey ?? row.id }];
          return row.content
            ? [{ ...row, pendingSaveId: undefined, titleDue: undefined, replyNotSaved: failed, saveUnconfirmed: !failed }]
            : [];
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
          const status = await api.turnStatus(token, chatId, client, signal);
          if (signal.aborted || !isCurrentView()) return;
          if (!delivered && status.messages.some((row) => row.client_message_id === client)) {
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
        if (error instanceof ApiRequestError) backoff = error.retryAfterMs ?? 0;
      }
      if (signal.aborted || !isCurrentView()) return;
      if (poll >= 12) return finish([]);
      timer = setTimeout(check, Math.max(backoff, droppedTurnWaitMs(Math.random, duplicateTurnPollMs(poll++))));
    };
    timer = setTimeout(check, 2000);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [account, getToken, chatId, id, client, titleDue, step, isCurrentView, acknowledge]);
  return acknowledge;
}
