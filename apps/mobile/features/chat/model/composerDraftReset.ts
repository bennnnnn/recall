import { forgetPadMathDrafts } from "@/features/chat/model/padMathDrafts";
import { createListenerSet } from "@/lib/listenerSet";

const listeners = createListenerSet();

/** Chat registers so sign-out can wipe drafts even if index stays mounted. */
export function subscribeComposerDraftReset(listener: () => void): () => void {
  return listeners.subscribe(listener);
}

/** Drop unsent composer text for the outgoing account (the chat's, if it is mounted), and which
 * drafts were maths: even when its drafts file stays, the marks are read back with it. */
export function resetComposerDraftsForAccount(): void {
  forgetPadMathDrafts();
  listeners.emit();
}

/** Test helper. */
export function resetComposerDraftResetListenersForTest(): void {
  listeners.clear();
}
