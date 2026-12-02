import { useEffect } from "react";

import { useComposerDraftApi } from "@/features/chat/context/ComposerDraftContext";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import {
  subscribeComposerAttachmentQueue,
  takeQueuedComposerAttachment,
} from "@/features/attachments/model/pendingComposerAttachment";
import { subscribePushedQuestion, takePushedQuestion } from "@/features/notifications/model/pushedQuestion";
import { getSessionGeneration } from "@/lib/auth/session";

type Options = {
  composerThread: string;
  signedIn: boolean;
  session: number;
  replacePendingAttachment: (next: PendingAttachment | null) => void;
};

/**
 * What another screen handed this chat's composer: a Library pick (`queueComposerAttachment`)
 * and the follow-up question a push carried (`holdPushedQuestion`). Each is taken when its
 * thread is open, at once or as it arrives. The question goes in only while the composer is
 * empty, and only once the saved drafts are read: a draft the user typed, in this run or the
 * last (a push tapped on a cold start), is theirs and stays.
 */
export function useQueuedComposerInput({ composerThread, signedIn, session, replacePendingAttachment }: Options): void {
  const { setInput, draftsLoaded } = useComposerDraftApi();
  useEffect(() => {
    const applyQueued = () => {
      if (!signedIn || session !== getSessionGeneration()) return;
      const next = takeQueuedComposerAttachment(composerThread);
      if (next) replacePendingAttachment(next);
    };
    applyQueued();
    return subscribeComposerAttachmentQueue(applyQueued);
  }, [composerThread, signedIn, session, replacePendingAttachment]);
  useEffect(() => {
    const applyQuestion = () => {
      if (!signedIn || !draftsLoaded || session !== getSessionGeneration()) return;
      const question = takePushedQuestion(composerThread);
      // An updater: the thread's own draft, switched in this commit, is what it reads.
      if (question) setInput((current) => (current.trim() ? current : question));
    };
    applyQuestion();
    return subscribePushedQuestion(applyQuestion);
  }, [composerThread, signedIn, session, setInput, draftsLoaded]);
}
