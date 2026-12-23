import { forgetPadMathDrafts } from "@/features/chat/model/padMathDrafts";
import { createListenerSet } from "@/lib/listenerSet";

const listeners = createListenerSet();

/** Chat registers so sign-out can wipe drafts even if index stays mounted. */
export function subscribeComposerDraftReset(listener: () => void): () => void {
  return listeners.subscribe(listener);
}

/** Drop unsent composer text for the outgoing account (the chat's, if it is mounted), and which
 * drafts were maths: a drafts file kept for the account's return holds its own marks. */
export function resetComposerDraftsForAccount(): void {
  listeners.emit();
  forgetPadMathDrafts();
}

/** Test helper. */
export function resetComposerDraftResetListenersForTest(): void {
  listeners.clear();
}
