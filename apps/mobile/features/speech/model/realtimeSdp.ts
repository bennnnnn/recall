const SDP_EXCHANGE_TIMEOUT_MS = 15_000;

/**
 * A route that trades a minted session's offer for OpenAI's answer: live dictation's
 * `speechApi.connectDictationSession`, or live talk's socket (`listen_offer`).
 */
export type SdpExchange = (
  token: string,
  body: { callId: string; sdp: string },
  timeoutMs: number,
  signal?: AbortSignal,
) => Promise<{ sdp: string }>;

/**
 * Trades the phone's WebRTC offer for OpenAI's answer through Recall's API (live dictation's
 * `POST /speech/dictation/connect`). The server opens the call with the session's short-lived
 * secret, which never reaches the phone, so it knows the call and hangs it up itself. Only the
 * media then flows directly between the phone and OpenAI.
 *
 * A refusal keeps the server's status and code: its `upstream_failed` (OpenAI opened no call)
 * reads as a failed connection. A hang-up (`signal`) cancels the request: the server never opens
 * a call for a phone that left.
 */
export async function exchangeRealtimeSdp(
  token: string,
  sessionId: string,
  localSdp: string,
  signal: AbortSignal | undefined,
  exchange: SdpExchange,
): Promise<string> {
  const { sdp: answerSdp } = await exchange(
    token,
    { callId: sessionId, sdp: localSdp },
    SDP_EXCHANGE_TIMEOUT_MS,
    signal,
  );
  if (typeof answerSdp !== "string" || !answerSdp.includes("v=0")) {
    throw new Error("OpenAI Realtime returned an invalid SDP answer");
  }
  return answerSdp;
}
