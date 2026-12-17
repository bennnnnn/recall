import { api } from "@/lib/api";

/** What the server reads a composer send as. A maths, physics or chemistry turn is a send. */
type ImageTurnReading =
  | { kind: "send" }
  /** A real photo: the chat turn looks it up and attaches it to its reply. */
  | { kind: "lookup" }
  /** A picture to draw from the composer; `referenceIds` is the earlier picture an edit starts from. */
  | { kind: "generate"; prompt: string; referenceIds: string[] };

/**
 * The server's reading of a send that might be a picture (POST /images/intent).
 * Any failure (offline, an error, a slow answer) reads as a plain send: the chat
 * turn reads the text again on the server, so a picture request still draws.
 */
export async function readImageTurn(
  token: string,
  send: { text: string; chatId: string | null; imageAttached: boolean },
): Promise<ImageTurnReading> {
  try {
    const verdict = await api.imageIntent(token, {
      text: send.text,
      chat_id: send.chatId,
      image_attached: send.imageAttached,
    });
    if (verdict.generate_prompt) {
      return {
        kind: "generate",
        prompt: verdict.generate_prompt,
        referenceIds: verdict.reference_attachment_ids ?? [],
      };
    }
    return verdict.lookup_query ? { kind: "lookup" } : { kind: "send" };
  } catch {
    console.warn("[image-intent] could not read intent; chat will decide");
    return { kind: "send" };
  }
}

