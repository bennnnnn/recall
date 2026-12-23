import { isPadMathDraft, notePadMathDraft } from "@/features/chat/model/padMathDrafts";

/** Composer slot for New Chat (no `chatId` in the route). */
export const COMPOSER_NEW_THREAD_KEY = "new";

export function composerThreadKey(
  routeChatId: string | null | undefined,
): string {
  return typeof routeChatId === "string" && routeChatId.length > 0
    ? routeChatId
    : COMPOSER_NEW_THREAD_KEY;
}

export const MAX_DRAFTS = 50;

export function trimDrafts(drafts: Map<string, string>) {
  while (drafts.size > MAX_DRAFTS) drafts.delete(drafts.keys().next().value!);
}

/** The oldest draft leaves first. Updating an existing draft moves it to the end. */
function writeDraft(drafts: Map<string, string>, key: string, text: string): void {
  drafts.delete(key);
  if (text.trim()) drafts.set(key, text);
  trimDrafts(drafts);
}

/** Save the leaving thread's text and return the draft for `toKey`. Mutates `drafts`. */
export function takeThreadDraft(
  drafts: Map<string, string>,
  fromKey: string,
  toKey: string,
  currentText: string,
): string {
  if (fromKey === toKey) return currentText;
  const next = drafts.get(toKey) ?? "";
  writeDraft(drafts, fromKey, currentText);
  return next;
}

/**
 * New Chat just received a real id. Keep the visible composer (usually empty
 * after send, or a follow-up typed while create was in flight). If the user
 * already opened another thread, leave that composer alone.
 */
export function adoptNewComposerThread(
  drafts: Map<string, string>,
  fromKey: string,
  toKey: string,
  currentText: string,
): string {
  if (fromKey === toKey) return toKey;
  if (fromKey !== COMPOSER_NEW_THREAD_KEY) return fromKey;
  writeDraft(drafts, COMPOSER_NEW_THREAD_KEY, "");
  writeDraft(drafts, toKey, currentText);
  return toKey;
}

/**
 * A failed send may restore into the composer only when it is empty or still
 * holds the sent text (setInput("") may not have flushed). Newer text wins.
 */
export function shouldRestoreFailedSend(
  currentText: string,
  failedText: string,
): boolean {
  const current = currentText.trim();
  return current.length === 0 || current === failedText.trim();
}

/**
 * Stash a failed send onto another thread unless that slot already has newer text. With `join`
 * (a message that waited offline, its words nowhere else), newer text keeps them too: the
 * failed words first, then the newer ones.
 */
export function stashFailedSendDraft(
  drafts: Map<string, string>,
  key: string,
  failedText: string,
  join = false,
): void {
  const stored = drafts.get(key) ?? "";
  if (shouldRestoreFailedSend(stored, failedText)) {
    writeDraft(drafts, key, failedText);
  } else if (join) {
    const joined = joinWaitingWords(stored, failedText);
    if (joined !== stored) writeDraft(drafts, key, joined);
  }
}

/**
 * A draft that keeps words waiting to send (a message sent offline): those words first, then
 * the draft. A draft that is those words, or already begins with them as a whole, is kept as it
 * is: whole drafts are compared, so "ok" waiting never counts "I'm ok with that" as holding it.
 */
function joinWords(draft: string, words: string): string {
  const waiting = words.trim();
  const typed = draft.trim();
  if (!typed) return words;
  if (!waiting || typed === waiting || typed.startsWith(`${waiting}\n\n`)) return draft;
  return `${waiting}\n\n${typed}`;
}

/** Waiting words joined to a draft; maths the math keyboard wrote in either keeps the joined text
 * drawn as maths, which is marked by its exact text (review of #3197). */
export function joinWaitingWords(draft: string, words: string, math?: Set<string>): string {
  const joined = joinWords(draft, words);
  if (math) {
    if (math.has(draft) || math.has(words)) math.add(joined);
  } else if (isPadMathDraft(draft) || isPadMathDraft(words)) notePadMathDraft(joined);
  return joined;
}

/** Account change — drop every thread slot so the next sign-in cannot inherit text. */
export function clearAllComposerDrafts(drafts: Map<string, string>): void {
  drafts.clear();
}
