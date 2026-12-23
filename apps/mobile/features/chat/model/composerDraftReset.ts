import { forgetPadMathDrafts } from "@/features/chat/model/padMathDrafts";
import { createListenerSet } from "@/lib/listenerSet";

/** `keep`: the account's drafts file stays for its return (a session the server ended), so
 * what was typed since the last save is written to it first. */
type DraftReset = { keep: boolean };

// The last save can outlive the composer that started it. Reads and
// explicit sign-out deletion both wait for that write to finish.
let finalSave: Promise<void> = Promise.resolve();

export function trackFinalDraftSave(write: Promise<void>): void {
  finalSave = write;
}

export function lastDraftSave(): Promise<void> {
  return finalSave;
}

const listeners = createListenerSet<[DraftReset]>();

/** Chat registers so sign-out can wipe drafts even if index stays mounted. */
export function subscribeComposerDraftReset(listener: (reset: DraftReset) => void): () => void {
  return listeners.subscribe(listener);
}

/** Drop unsent composer text for the outgoing account (the chat's, if it is mounted), and which
 * drafts were maths: even when its drafts file stays, the marks are read back with it. */
export function resetComposerDraftsForAccount({ keep = false }: { keep?: boolean } = {}): void {
  // After the listeners: a kept file's last save reads which drafts are maths first.
  listeners.emit({ keep });
  forgetPadMathDrafts();
}

/** Test helper. */
export function resetComposerDraftResetListenersForTest(): void {
  listeners.clear();
}
