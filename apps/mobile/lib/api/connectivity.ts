import { getApiUrl } from "@/lib/config";

import { withDeadline } from "@/lib/api/deadline";
import { apiUrl } from "@/lib/api/client";
import { apiPath } from "@/lib/api/path";
import { newRequestId, REQUEST_ID_HEADER } from "@/lib/api/requestId";

export function chatWebSocketUrl(chatId: string) {
  const base = getApiUrl().replace(/^http/, "ws");
  return `${base}${apiPath`/ws/chats/${chatId}`}`;
}

/** Live talk's socket for a chat: the user's turns go up, the reply's voice comes down. */
export function liveTalkWebSocketUrl(chatId: string) {
  const base = getApiUrl().replace(/^http/, "ws");
  return `${base}${apiPath`/ws/live-talk/${chatId}`}`;
}

/**
 * Whether the API can serve: its database and Redis answer too. /health is liveness only and
 * answered 200 through their outage while every read failed, so the check found "online": no
 * banner, and nothing read again when the outage ended. The server keeps this answer a few
 * seconds, however many phones ask.
 */
export async function checkHealth(timeoutMs = 4000): Promise<boolean> {
  return withDeadline(timeoutMs, undefined, async (signal) => {
    const read = (path: string) => fetch(apiUrl(path), {
      signal, cache: "no-store", headers: { [REQUEST_ID_HEADER]: newRequestId() },
    });
    const redirected = (response: Response, path: string) =>
      response.redirected || (!!response.url && response.url !== apiUrl(path));
    let response = await read("/health/dependencies");
    if (redirected(response, "/health/dependencies")) return false;
    // Older deployments have only /health. A 404 by itself proves nothing.
    if (response.status === 404 && !signal.aborted) {
      response = await read("/health");
      if (redirected(response, "/health")) return false;
    }
    if (response.status !== 200 || response.headers?.get("content-type")?.toLowerCase().includes("text/html")) return false;
    const body: unknown = await response.json();
    return !!body && typeof body === "object" && "status" in body && body.status === "ok";
  }).catch(() => false);
}
