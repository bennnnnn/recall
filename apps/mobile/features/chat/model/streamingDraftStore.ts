import type { SearchSource } from "@/lib/api";
import { createListenerSet } from "@/lib/listenerSet";

export type StreamingDraft = {
  content: string;
  search_sources?: SearchSource[];
  status?: string;
  /** Activity context for the status label (e.g. the web-search query). */
  statusDetail?: string;
  /** When the status's phase began, on this phone's clock (ms): "Thinking… 12s" counts from it. */
  statusStartedAt?: number;
  /**
   * The server said the reply takes no emoji at any setting (a school question's, its
   * `composing` status): the draft drops them as the saved reply will.
   */
  noEmoji?: boolean;
  /**
   * Every step the server reported this turn, in order. `status` holds only the latest, and
   * the store publishes once a frame, so a step the next one replaced in the same frame is
   * still here for a reader that waits on it (`useWarmRenderers`).
   */
  phases?: readonly string[];
};

let draft: StreamingDraft | null = null;
const listeners = createListenerSet();

export function getStreamingDraft(): StreamingDraft | null {
  return draft;
}

export function publishStreamingDraft(next: StreamingDraft | null): void {
  draft = next;
  listeners.emit();
}

export function subscribeStreamingDraft(listener: () => void): () => void {
  return listeners.subscribe(listener);
}

export function resetStreamingDraftStoreForTest(): void {
  draft = null;
  listeners.clear();
}
