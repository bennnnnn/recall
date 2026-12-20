import type { Message } from "@/lib/api";
import {
  IMAGE_GEN_FAILED_ASSISTANT_ID,
  IMAGE_GEN_PENDING_ASSISTANT_ID,
} from "@/features/images/model/imageGenMessages";

type ImageGenFailure = "canceled" | "failed";

/** Show what the user typed — never rewrite to "Generate image: …". */
export function imageGenUserBubble(userMessage: string, prompt: string): string {
  return userMessage.trim() || prompt.trim();
}

/** `refused`: the server will refuse a retry the same way, so the card offers none. */
export function applyImageGenFailure(
  messages: readonly Message[],
  outcome: ImageGenFailure,
  errorText?: string,
  refused = false,
): Message[] {
  return messages.map((row) =>
    row.id === IMAGE_GEN_PENDING_ASSISTANT_ID
      ? {
          ...row,
          id: IMAGE_GEN_FAILED_ASSISTANT_ID,
          content: "",
          image_gen_failure: outcome,
          image_gen_error: errorText,
          image_gen_refused: refused || undefined,
        }
      : row,
  );
}

/**
 * The saved turn in place of the painted one (`optimisticUserId` and the pending picture).
 * Back in its chat, the page read on return may already hold the saved rows: one copy shows.
 */
export function applyImageGenSuccess(
  messages: readonly Message[],
  optimisticUserId: string,
  saved: readonly Message[],
): Message[] {
  const kept = messages.filter((row) => row.id !== optimisticUserId && row.id !== IMAGE_GEN_PENDING_ASSISTANT_ID);
  const shown = new Set(kept.map((row) => row.id));
  return [...kept, ...saved.filter((row) => !shown.has(row.id))];
}

function restoreImageGenPending(messages: readonly Message[], createdAt: string): Message[] {
  return messages.map((row) =>
    row.id === IMAGE_GEN_FAILED_ASSISTANT_ID
      ? {
          ...row,
          id: IMAGE_GEN_PENDING_ASSISTANT_ID,
          created_at: createdAt,
          content: "",
          image_gen_failure: undefined,
          image_gen_error: undefined,
          image_gen_refused: undefined,
        }
      : row,
  );
}

function hasImageGenFailedAssistant(messages: readonly Message[]): boolean {
  return messages.some((row) => row.id === IMAGE_GEN_FAILED_ASSISTANT_ID);
}

/** Paint a new request, adopt the composer's bubble, or retry this same failed turn in place. */
export function applyImageGenPending(messages: readonly Message[], {
  adoptedId, priorUserId, optimisticUserId, userContent, createdAt,
}: {
  adoptedId?: string;
  priorUserId: string | null;
  optimisticUserId: string;
  userContent: string;
  createdAt: string;
}): Message[] {
  const retrySameTurn =
    !adoptedId &&
    hasImageGenFailedAssistant(messages) &&
    Boolean(priorUserId) &&
    messages.some((row) => row.id === priorUserId && row.content === userContent);
  if (retrySameTurn) {
    return restoreImageGenPending(messages, createdAt);
  }
  const adopted = adoptedId ? messages.find((row) => row.id === adoptedId) : undefined;
  const without = messages.filter(
    (row) =>
      row.id !== IMAGE_GEN_FAILED_ASSISTANT_ID &&
      row.id !== IMAGE_GEN_PENDING_ASSISTANT_ID &&
      row.id !== priorUserId &&
      row.id !== adoptedId,
  );
  return [
    ...without,
    adopted ? { ...adopted, content: userContent } : {
      id: optimisticUserId,
      role: "user",
      content: userContent,
      model: null,
      created_at: createdAt,
    },
    {
      id: IMAGE_GEN_PENDING_ASSISTANT_ID,
      role: "assistant",
      content: "",
      model: "image-gen-model",
      created_at: createdAt,
    },
  ];
}
