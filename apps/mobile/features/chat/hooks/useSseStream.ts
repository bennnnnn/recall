import { useCallback, useMemo, useRef } from "react";
import { randomUUID } from "expo-crypto";

import { shouldAbortPriorSse } from "@/features/chat/model/sse";
import { api } from "@/lib/api";
import { reportFailure } from "@/lib/sentry";

/** The user's Stop, with how much of the reply the phone drew (as on the socket's cancel). */
type SseStop = { shownChars?: number };

/** How long a Stop waits for the server to hear it before the stream closes anyway. */
export const SSE_STOP_SAY_MS = 2_000;

/** One SSE stream: what closes it, and the name its Stop says it by. */
type SseStream = { signal: AbortSignal; streamId: string };

/**
 * The one SSE stream a chat view has in flight. Closing it is not a Stop: the server
 * finishes and saves a reply whose stream only closed (a dropped connection), as it does
 * a socket's. Each stream is named (`stream_id`), and the user's Stop is said for that
 * stream (`POST /chats/{id}/stream/stop`) before it closes: once the server has it, or
 * after `SSE_STOP_SAY_MS` on a slow network or a token refresh.
 */
export function useSseStream(chatId: string | null, getToken: () => string | null) {
  const controllerRef = useRef<AbortController | null>(null);
  const chatIdRef = useRef<string | null>(null);
  const streamIdRef = useRef<string | null>(null);
  const detached = useRef(new WeakMap<AbortSignal, AbortController>());
  const accepted = useRef<AbortSignal | null>(null);
  /** A stream the user stopped, still open until the server hears the Stop. */
  const stoppingRef = useRef<AbortSignal | null>(null);

  /** A new stream for this chat; one still open for the same chat closes. */
  const begin = useCallback((): SseStream => {
    stoppingRef.current = null;
    accepted.current = null;
    if (shouldAbortPriorSse(chatIdRef.current, chatId)) controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    chatIdRef.current = chatId;
    streamIdRef.current = randomUUID();
    return { signal: controller.signal, streamId: streamIdRef.current };
  }, [chatId]);

  const isCurrent = useCallback((signal: AbortSignal) => controllerRef.current?.signal === signal, []);

  /** Whether a frame of the stream behind `signal` goes on to the chat: every frame of the
   * current stream, and the end of one stopped but still open (a `done` that beat the Stop
   * names the saved reply, as the socket's late `done` does). */
  const delivers = useCallback(
    (signal: AbortSignal, payload: { type: string }) => {
      if (isCurrent(signal)) {
        if (payload.type === "start" && streamIdRef.current) accepted.current = signal;
        return true;
      }
      // Navigation may beat the first server frame. Disconnect as soon as
      // the server accepts that named stream, even in a later chat.
      if (payload.type === "start") detached.current.get(signal)?.abort();
      if (stoppingRef.current !== signal || payload.type !== "done") return false;
      stoppingRef.current = null;
      return true;
    },
    [isCurrent],
  );

  /** A named stream that reached start finishes on the server after disconnect. */
  const forget = useCallback(() => {
    stoppingRef.current = null;
    const current = controllerRef.current;
    if (current && streamIdRef.current) {
      if (current.signal === accepted.current) current.abort();
      else detached.current.set(current.signal, current);
    }
    accepted.current = null;
    controllerRef.current = null;
    chatIdRef.current = null;
    streamIdRef.current = null;
  }, []);

  /** The stream behind `signal` ended: false when another has taken its place. */
  const end = useCallback((signal: AbortSignal) => {
    if (!isCurrent(signal)) return false;
    controllerRef.current = null;
    forget();
    return true;
  }, [forget, isCurrent]);

  /** Close the stream in flight; `stop`: the user's Stop, said to the server first. The
   * stream stops being current at once (its late frames are dropped). */
  const abort = useCallback((stop?: SseStop) => {
    const controller = controllerRef.current;
    const sseChatId = chatIdRef.current;
    const streamId = streamIdRef.current;
    const token = getToken();
    controllerRef.current = null;
    accepted.current = null;
    if (!controller) return;
    if (!stop || !sseChatId || !streamId || !token) {
      controller.abort();
      return;
    }
    stoppingRef.current = controller.signal;
    const said = api.stopChatStream(token, sseChatId, streamId, stop.shownChars).catch((error: unknown) => {
      // The stream then closes as a drop: the reply saves whole.
      reportFailure("chat_stop", error);
    });
    let timer: ReturnType<typeof setTimeout> | undefined;
    const waited = new Promise<void>((resolve) => { timer = setTimeout(resolve, SSE_STOP_SAY_MS); });
    void Promise.race([said, waited]).then(() => {
      clearTimeout(timer);
      if (stoppingRef.current === controller.signal) stoppingRef.current = null;
      controller.abort();
    });
  }, [getToken]);

  return useMemo(
    () => ({ begin, isCurrent, delivers, end, forget, abort }),
    [begin, isCurrent, delivers, end, forget, abort],
  );
}
