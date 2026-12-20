import { useEffect, useState, type MutableRefObject } from "react";

import { useComposerDraftApi } from "@/features/chat/context/ComposerDraftContext";
import type { useRestoreFailedSend, SendTurn } from "@/features/chat/hooks/useRestoreFailedSend";
import type { useSendAttachment } from "@/features/chat/hooks/useSendAttachment";
import { discardDraftAttachment } from "@/features/attachments/model/attachments";
import type { buildPendingSendAfterCreate, SendMessageOptions } from "@/features/chat/model/sendLogic";
import { getSessionGeneration } from "@/lib/auth/session";

/** A send waiting for its new chat's id; dropped if the view moves on first. */
type PendingChatSend = ReturnType<typeof buildPendingSendAfterCreate> & {
  chatId: string;
  session: number;
  originViewVersion: number;
  isCurrentSend: () => boolean;
  /** A message that waited offline (`SendTurn.waited`): its words join a newer draft, never dropped. */
  waited?: boolean;
};

type Options = {
  chatId: string | null;
  routeChatId: string | undefined;
  session: number;
  viewRef: MutableRefObject<{ version: number }>;
  sendMessage: (text: string, options?: SendMessageOptions) => Promise<boolean>;
  setPendingOutboundId: (id: string | null) => void;
  sendInFlightRef: MutableRefObject<boolean>;
  setSendPhase: (phase: "idle") => void;
  stashAttachmentForThread: ReturnType<typeof useSendAttachment>["stashAttachmentForThread"];
  restoreFailedSend: ReturnType<typeof useRestoreFailedSend>;
};

/**
 * Hands a new chat's prepared first send to its loaded thread exactly once. A route or
 * account change returns the draft to its owning chat or discards the old account's file.
 * Chat creation stays with useEnsureChatId; this hook owns the wait between adoption and dispatch.
 */
export function usePendingChatSend({
  chatId, routeChatId, session, viewRef, sendMessage, setPendingOutboundId,
  sendInFlightRef, setSendPhase, stashAttachmentForThread, restoreFailedSend,
}: Options): (send: PendingChatSend) => void {
  const { release, stashFailedDraftForThread, getThreadKey } = useComposerDraftApi();
  const [pendingSend, setPendingSend] = useState<PendingChatSend | null>(null);
  useEffect(() => {
    if (
      pendingSend &&
      (!pendingSend.isCurrentSend() || session !== pendingSend.session ||
        (routeChatId != null
          ? routeChatId !== pendingSend.chatId
          : viewRef.current.version !== pendingSend.originViewVersion))
    ) {
      if (session === pendingSend.session) {
        if (!pendingSend.leavesComposer) {
          if (pendingSend.waited) stashFailedDraftForThread(pendingSend.chatId, pendingSend.composerDraft.text, true);
          else stashFailedDraftForThread(pendingSend.chatId, pendingSend.composerDraft.text);
          if (pendingSend.offlineId) release(pendingSend.offlineId, true);
          stashAttachmentForThread(pendingSend.chatId, getThreadKey(), pendingSend.composerDraft.attachment);
        }
      } else discardDraftAttachment(null, pendingSend.composerDraft.attachment);
      setPendingSend(null);
      if (pendingSend.isCurrentSend()) {
        setPendingOutboundId(null);
        sendInFlightRef.current = false;
        setSendPhase("idle");
      }
      return;
    }
    if (chatId && pendingSend && chatId === pendingSend.chatId) {
      const {
        text,
        skipUserBubble,
        trackSendingMessageId,
        attachmentIds,
        localImageUri,
        localFileUri,
        localFileName,
        localFileContentType,
        clientGeo,
        composerDraft,
        model,
        leavesComposer,
        waited, offlineId,
      } = pendingSend;
      setPendingSend(null);
      const sending = sendMessage(text, {
        ...(offlineId ? { offlineId } : {}),
        skipUserBubble,
        trackSendingMessageId,
        attachmentIds,
        localImageUri,
        localFileUri,
        localFileName,
        localFileContentType,
        model,
        clientGeo,
        composerDraft,
        ...(leavesComposer ? { leavesComposer: true } : {}),
      });
      setPendingOutboundId(null);
      sendInFlightRef.current = false;
      setSendPhase("idle");
      // Refused before it showed: the draft comes back to the new chat's composer.
      const isCurrentSession = () => session === getSessionGeneration();
      const turn: SendTurn = {
        text: composerDraft.text.trim(),
        composerText: composerDraft.text,
        attachment: composerDraft.attachment,
        threadKey: chatId,
        isCurrentSession,
        isCurrentView: () => isCurrentSession() && getThreadKey() === chatId,
        isCurrentSend: pendingSend.isCurrentSend,
        leavesComposer,
        waited, offlineId,
      };
      void sending.then((sent) => {
        if (!sent) restoreFailedSend(turn, trackSendingMessageId, composerDraft.attachment);
      });
    }
  }, [
    release, chatId, routeChatId, session, pendingSend, sendMessage, stashFailedDraftForThread, stashAttachmentForThread,
    getThreadKey, restoreFailedSend, viewRef, setPendingOutboundId, sendInFlightRef, setSendPhase,
  ]);
  return setPendingSend;
}
