import { isAbortError } from "@/lib/api/abort";
import { request } from "@/lib/api/client";
import i18n from "@/lib/i18n";
import { readRecordingBase64, speechUploadFromUri } from "@/lib/speech/voiceAudio";
import type { LiveTalkStatus } from "@/features/speech/model/liveTalkLogic";
import type { Message, SearchSource } from "@/lib/api/types";

/** A minted session; its OpenAI secret stays on the server (connect with `connectRealtimeSession`). */
type RealtimeSessionCredential = {
  expires_at: number;
  call_id: string;
  model: string;
  /** The longest this call may run (its cap, or the month's minutes left); hang up here. */
  max_duration_seconds?: number;
  /** The lease the server holds now; renewed with `renewRealtimeSession` while the call runs. */
  lease_seconds?: number;
};

/** A minted live dictation; its OpenAI secret stays on the server (connect with `connectDictationSession`). */
export type DictationSessionCredential = {
  call_id: string;
  expires_at: number;
  model: string;
  /** The server hangs the call up this long after it connects. */
  max_duration_seconds: number;
};

export const speechApi = {
  liveTalkStatus: (token: string) => request<LiveTalkStatus>("/speech/live", token),
  createRealtimeSession: (token: string, body: { chatId?: string | null; bargeIn?: boolean }) =>
    request<RealtimeSessionCredential>(
      "/speech/live/session",
      token,
      {
        method: "POST",
        body: JSON.stringify({
          ...(body.chatId ? { chat_id: body.chatId } : {}),
          barge_in: body.bargeIn ?? false,
          tools_enabled: Boolean(body.chatId),
        }),
      },
      true,
      15_000,
    ),
  persistRealtimeLiveTalkTurn: (
    token: string,
    body: { chatId: string; callId: string; userText: string; assistantText: string; turnId?: string },
  ) =>
    request<{ user_message: Message | null; assistant_message: Message | null } | undefined>("/speech/live/persist", token, {
      method: "POST",
      body: JSON.stringify({
        chat_id: body.chatId,
        call_id: body.callId,
        user_text: body.userText,
        assistant_text: body.assistantText,
        turn_id: body.turnId,
        return_messages: true,
      }),
    }),
  /** The WebRTC offer for a minted session: the server opens the OpenAI call and answers with its SDP. */
  connectRealtimeSession: (
    token: string,
    body: { callId: string; sdp: string },
    timeoutMs: number,
    signal?: AbortSignal,
  ) =>
    request<{ sdp: string }>(
      "/speech/live/connect",
      token,
      { method: "POST", body: JSON.stringify({ call_id: body.callId, sdp: body.sdp }), signal },
      true,
      timeoutMs,
    ),
  /** The call still runs: the server tops its lease back up (`model/liveTalkLease.ts`). */
  renewRealtimeSession: (token: string, callId: string) =>
    request<{ seconds_left: number }>("/speech/live/renew", token, {
      method: "POST",
      body: JSON.stringify({ call_id: callId }),
    }),
  /** Hung up: the server hangs the OpenAI call up too, charges the time used and gives the rest back. */
  endRealtimeSession: (token: string, callId: string) =>
    request<LiveTalkStatus>("/speech/live/end", token, {
      method: "POST",
      body: JSON.stringify({ call_id: callId }),
    }),
  /** Charge one of today's voice inputs for a live dictation and mint its session. */
  createDictationSession: (token: string, body: { language?: string }) =>
    request<DictationSessionCredential>(
      "/speech/dictation/session",
      token,
      { method: "POST", body: JSON.stringify({ language: body.language }) },
      true,
      15_000,
    ),
  /** The dictation's WebRTC offer: the server opens the OpenAI call and answers with its SDP. */
  connectDictationSession: (
    token: string,
    body: { callId: string; sdp: string },
    timeoutMs: number,
    signal?: AbortSignal,
  ) =>
    request<{ sdp: string }>(
      "/speech/dictation/connect",
      token,
      { method: "POST", body: JSON.stringify({ call_id: body.callId, sdp: body.sdp }), signal },
      true,
      timeoutMs,
    ),
  /** The take stopped: the server hangs the call up, and gives the voice input back if nothing was heard. */
  endDictationSession: (token: string, callId: string, heard: boolean) =>
    request<void>("/speech/dictation/end", token, {
      method: "POST",
      body: JSON.stringify({ call_id: callId, heard }),
    }),
  realtimeTool: (token: string, body: {
    chat_id: string; call_id: string; turn_id: string;
    name: "memory_lookup" | "web_search"; query: string;
  }) => request<{ content: string; sources?: SearchSource[] }>("/speech/live/tool", token, {
    method: "POST", body: JSON.stringify(body),
  }, true, 15_000),
  /** A voice saying its name ("Hi, I'm Heart."), in the app's language, by its own engine. */
  voicePreview: (token: string, body: { voice: string; kind: VoicePreviewKind }) =>
    request<VoicePreviewClip>("/speech/voice-preview", token, {
      method: "POST", body: JSON.stringify(body),
    }, true, 15_000),
};

/** "reply": the TTS voice a reply plays in; "live": the live talk voice. */
export type VoicePreviewKind = "reply" | "live";
export type VoicePreviewClip = { audio_base64: string; content_type: string };

/**
 * The app's language (`pt`, `am`), the language its user most likely speaks: the server picks
 * the transcriber that reads it best by it. Never the transcript's language: a user may speak
 * another one, and the server tells no transcriber to write the app's (Whisper translated to it).
 */
export function speechLanguageHint(): string | undefined {
  const language = (i18n.resolvedLanguage || i18n.language || "").trim().toLowerCase();
  if (!language) return undefined;
  return language.split("-")[0] || undefined;
}

/**
 * A recorded clip's words. `dictationCallId`: the live dictation the clip belongs to (what was
 * said from the tap while its call connected, or the whole take when the call never came up);
 * the server charges it to that take's voice input instead of another.
 */
export async function transcribeSpeech(
  token: string,
  fileUri: string,
  signal?: AbortSignal,
  dictationCallId?: string | null,
): Promise<string> {
  const upload = speechUploadFromUri(fileUri);
  const audioBase64 = await readRecordingBase64(fileUri);
  if (!audioBase64) {
    throw new Error("recording_empty");
  }
  try {
    const data = await request<{ text?: string }>(
      "/speech/transcribe",
      token,
      {
        method: "POST",
        signal,
        body: JSON.stringify({
          audio_base64: audioBase64,
          filename: upload.name,
          language: speechLanguageHint(),
          ...(dictationCallId ? { dictation_call_id: dictationCallId } : {}),
        }),
      },
      true,
      25_000,
    );
    const text = (data.text ?? "").trim();
    if (!text) throw new Error("transcribe_empty");
    return text;
  } catch (error) {
    if (isAbortError(error)) {
      throw new Error("Transcription timed out. Check your connection.");
    }
    throw error;
  }
}