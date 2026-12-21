import type { ClientGeo } from "@/features/chat/model/clientGeo";
import { clientGeoWsFields } from "@/features/chat/model/clientGeo";
import { markChatTtftTransport } from "@/features/chat/model/latency";
import { getDeviceTimezone } from "@/lib/datetime/deviceTimezone";
import { requestSse } from "@/lib/api/client";
import { apiPath } from "@/lib/api/path";
import { untilAborted } from "@/lib/api/deadline";
import { ApiRequestError, readRetryAfter } from "@/lib/api/errorBody";
import { responseRequestId } from "@/lib/api/requestId";
import { parseChatWsPayload } from "@/features/chat/model/socketReduce";
import { STREAM_IDLE_TIMEOUT_MS } from "@/features/chat/model/wsConnect";

export type ChatSsePayload = NonNullable<ReturnType<typeof parseChatWsPayload>>;

/** A superseded turn in the same chat can disconnect immediately. On
 * navigation the hook waits for acceptance of a named stream first. */
export function shouldAbortPriorSse(
  previousChatId: string | null,
  nextChatId: string | null,
): boolean {
  return previousChatId != null && nextChatId != null && previousChatId === nextChatId;
}

type StreamChatSseClient = {
  token: string;
  chatId: string;
  model?: string | null;
  clientGeo?: ClientGeo | null;
  signal?: AbortSignal;
  /** Optimistic user-message id for the send that opened this stream. */
  ttftTurnId?: string | null;
  /** The stream's name, which the user's Stop says it by (`useSseStream`). */
  streamId?: string;
  onEvent: (payload: ChatSsePayload) => void;
};

type StreamChatMessageOptions = StreamChatSseClient & {
  content: string;
  attachmentIds?: string[];
  /** The message's name from its socket send: the server runs one turn per name. */
  clientMessageId?: string;
};

/** The last event of a stream; `duplicate`: an earlier send of the message took the turn. */
const TERMINAL_EVENT_TYPES = new Set(["done", "error", "duplicate"]);

async function streamChatSseRequest(
  path: string,
  options: StreamChatSseClient,
  extraBody: Record<string, unknown> = {},
): Promise<void> {
  // If WS failed over, attribute this send's sample to SSE. A leftover stream
  // from another chat must not stamp the active send; regenerate has no id.
  markChatTtftTransport(options.ttftTurnId, "sse");
  // Route through lib/api's requestSse so this stream shares the REST path's
  // 401→refresh→retry behaviour and the lib/api boundary stays the single
  // network egress point (no bare fetch(getApiUrl()...) here).
  const body = {
    ...extraBody,
    model: options.model ?? null,
    ...(options.streamId ? { stream_id: options.streamId } : {}),
    client_timezone: getDeviceTimezone(),
    ...clientGeoWsFields(options.clientGeo),
  };
  // Stop aborts this stream; so does a silence past the idle deadline, which then
  // fails it as a drop (not a Stop) so the caller reloads the chat for the reply.
  const stream = new AbortController();
  const forwardStop = () => stream.abort();
  options.signal?.addEventListener("abort", forwardStop, { once: true });
  if (options.signal?.aborted) stream.abort();
  let idleTimer: ReturnType<typeof setTimeout> | null = null;
  let wentQuiet = false;
  const awaitNextChunk = () => {
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      wentQuiet = true;
      stream.abort();
    }, STREAM_IDLE_TIMEOUT_MS);
  };

  const turn = { ended: false };
  try {
    const response = await requestSse(path, options.token, body, stream.signal);
    if (!response.ok) {
      idleTimer = setTimeout(forwardStop, 10_000);
      const retryAfter = readRetryAfter(response.headers?.get?.("retry-after") ?? null);
      const detail = await untilAborted(response.text(), stream.signal).catch((error: unknown) => {
        if (options.signal?.aborted) throw error;
        return ""; // Preserve the HTTP status even if the refusal body is unreadable.
      });
      throw new ApiRequestError(response.status, detail, retryAfter, responseRequestId(response));
    }
    await readSseBody(response, options, awaitNextChunk, turn, stream.signal);
  } catch (error) {
    // After `done` or `error` the stream only carries follow-up questions.
    if (turn.ended) return;
    if (wentQuiet) throw new Error("Chat stream went quiet");
    throw error;
  } finally {
    if (idleTimer) clearTimeout(idleTimer);
    options.signal?.removeEventListener("abort", forwardStop);
  }
}

async function readSseBody(
  response: Response,
  options: StreamChatSseClient,
  awaitNextChunk: () => void,
  turn: { ended: boolean },
  signal: AbortSignal,
): Promise<void> {
  if (!response.body) {
    throw new Error("SSE response has no body");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const deliver = (events: ChatSsePayload[]) => {
    for (const event of events) {
      if (options.signal?.aborted) return;
      if (event.type === "keepalive") continue;
      if (turn.ended && !["title", "related_prompts", "answer_photo"].includes(event.type)) continue;
      if (TERMINAL_EVENT_TYPES.has(event.type)) turn.ended = true;
      options.onEvent(event);
    }
  };

  try {
    while (!options.signal?.aborted) {
      awaitNextChunk();
      const { done, value } = await untilAborted(reader.read(), signal);
      if (options.signal?.aborted) return;
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSseChunk(buffer);
      buffer = parsed.rest;
      deliver(parsed.events);
      if (options.signal?.aborted) return;
    }

    buffer += decoder.decode();
    if (buffer.trim()) {
      deliver(parseSseChunk(`${buffer}\n\n`).events);
    }
    if (options.signal?.aborted) return;
    // EOF only closes the transport. Without done/error the turn may have
    // been cut off before persistence, and the UI must recover its busy state.
    if (!turn.ended) throw new Error("Chat stream ended before completion");
  } finally {
    reader.releaseLock();
  }
}

export function parseSseChunk(buffer: string): { events: ChatSsePayload[]; rest: string } {
  const events: ChatSsePayload[] = [];
  const parts = buffer.split("\n\n");
  const rest = parts.pop() ?? "";
  for (const part of parts) {
    for (const line of part.split("\n")) {
      if (!line.startsWith("data: ")) continue;
      const payload = parseChatWsPayload(line.slice(6));
      if (payload) events.push(payload);
    }
  }
  return { events, rest };
}

export async function streamChatMessageSse(
  options: StreamChatMessageOptions,
): Promise<void> {
  await streamChatSseRequest(apiPath`/chats/${options.chatId}/messages/stream`, options, {
    content: options.content,
    attachment_ids: options.attachmentIds ?? [],
    ...(options.clientMessageId ? { client_message_id: options.clientMessageId } : {}),
  });
}

export async function streamChatRegenerateSse(
  options: StreamChatSseClient,
): Promise<void> {
  await streamChatSseRequest(apiPath`/chats/${options.chatId}/regenerate/stream`, options);
}
