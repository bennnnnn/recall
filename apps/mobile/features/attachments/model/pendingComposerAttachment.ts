import { trackRefund } from "@/features/attachments/model/uploadRefunds";
import { getSessionGeneration, getToken } from "@/lib/auth/session";
import { createListenerSet } from "@/lib/listenerSet";
import type { PendingAttachment } from "@/features/attachments/model/attachments";

// Loading the queue at chat startup should not load the native file system.
function discardLocalCopy(uri: string): void {
  void import("@/features/attachments/model/localAttachmentFile")
    .then((file) => file.discardLocalCopy(uri))
    .catch(() => console.warn("[attachments] queue cleanup unavailable"));
}

/** Keep credentials out of the queue and the network client off the startup path. */
async function refundQueuedUpload(session: number, id: string): Promise<void> {
  const token = await getToken();
  if (!token || session !== getSessionGeneration()) return;
  const { refundUpload } = await import("@/features/attachments/model/refundUpload");
  await refundUpload(token, id, session);
}

type Queued = { pending: PendingAttachment; session: number; thread?: string };
let queued: Queued | null = null;
const listeners = createListenerSet();

/** Hand a Library pick to the intended composer in the same account session. */
export function queueComposerAttachment(pending: PendingAttachment, thread?: string): void {
  if (queued) {
    const previous = queued.pending;
    if (previous.localUri !== pending.localUri) discardLocalCopy(previous.localUri);
    const id = previous.existingAttachmentId;
    if (queued.session === getSessionGeneration() && previous.uploadedForDraft && id && id !== pending.existingAttachmentId) {
      // Register before notifying the composer: its next upload waits for the refund.
      const session = queued.session;
      trackRefund(session, refundQueuedUpload(session, id));
    }
  }
  queued = { pending, thread, session: getSessionGeneration() };
  listeners.emit();
}
export function takeQueuedComposerAttachment(thread?: string): PendingAttachment | null {
  if (queued && queued.session !== getSessionGeneration()) {
    discardLocalCopy(queued.pending.localUri);
    queued = null;
  }
  if (!queued || (queued.thread && queued.thread !== thread)) return null;
  const next = queued.pending;
  queued = null;
  return next;
}
export function subscribeComposerAttachmentQueue(listener: () => void): () => void {
  return listeners.subscribe(listener);
}
/** Test helper. */
export function resetComposerAttachmentQueueForTest(): void { queued = null; }
