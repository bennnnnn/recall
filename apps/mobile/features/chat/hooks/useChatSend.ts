import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { useRouter } from "expo-router";

import { useComposerDraftApi } from "@/features/chat/context/ComposerDraftContext";
import { useActionFeedbackOptional } from "@/contexts/ActionFeedbackContext";

import type { useDraftChat } from "@/features/chat/hooks/useDraftChat";
import type { useChatScroll } from "@/features/chat/hooks/useChatScroll";
import { getSessionGeneration } from "@/lib/auth/session";
import type { Message } from "@/lib/api";
import {
  buildPendingSendAfterCreate,
  type ComposerSendDraft,
  type SendMessageOptions,
} from "@/features/chat/model/sendLogic";
import { useComposerAttachmentSheet } from "@/features/chat/hooks/useComposerAttachmentSheet";
import { useChatSendRoute, type PaintedSend } from "@/features/chat/hooks/useChatSendRoute";
import { useChatSendAdmission } from "@/features/chat/hooks/useChatSendAdmission";
import { usePendingChatSend } from "@/features/chat/hooks/usePendingChatSend";
import { usePaintUserTurn } from "@/features/chat/hooks/usePaintUserTurn";
import { useEnsureChatId } from "@/features/chat/hooks/useEnsureChatId";
import { useMathScanSend } from "@/features/chat/hooks/useMathScanSend";
import { useRestoreFailedSend } from "@/features/chat/hooks/useRestoreFailedSend";
import { useSendAttachment } from "@/features/chat/hooks/useSendAttachment";
import { useQueuedComposerInput } from "@/features/chat/hooks/useQueuedComposerInput";
import type { SendTurnStart } from "@/features/chat/hooks/useTurnStart";
import { composerThreadKey } from "@/features/chat/model/composerThreadDraft";
import type { ImageGenSubmit } from "@/features/images/hooks/useImageGeneration";
import type { LocationSwitch } from "@/features/chat/model/resolveClientGeoForQuery";
import { useViewOwner } from "@/features/chat/hooks/useViewOwner";
import type { EditThread } from "@/features/chat/model/threadEdit";
import { hideSendUpload } from "@/features/chat/model/sendUpload";
import type { Translate } from "@/lib/i18n/translate";
import type { OfflineQueued } from "@/features/chat/hooks/useOfflineRetry";
import type { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";

type Router = ReturnType<typeof useRouter>;
type DraftChat = ReturnType<typeof useDraftChat>;
type ChatScroll = ReturnType<typeof useChatScroll>;
type ChatSendPhase = "idle" | "locating" | "preparing" | "uploading" | "creating";

/** False when the chat refused the send before showing it, or Stop took it back before it went out. */
type SendMessageFn = (text: string, opts?: SendMessageOptions) => Promise<boolean>;

type Options = {
  token: string | null;
  chatId: string | null;
  chatLoading?: boolean;
  /** Route `chatId` — composer drafts key off this, not the lagging loaded id. */
  routeChatId?: string;
  view: ReturnType<typeof useChatViewVersion>;
  setChatId: React.Dispatch<React.SetStateAction<string | null>>;
  setChatTitle: React.Dispatch<React.SetStateAction<string | null>>;
  router: Router;
  draft: DraftChat;
  scroll: ChatScroll;
  streaming: boolean;
  sendMessage: SendMessageFn;
  /** Typing dots that go up with the bubble, before the turn is sent. */
  sendStart: SendTurnStart;
  editThread: EditThread;
  /** Current transcript — a short follow-up after a picture is worth asking the server about. */
  messages: Message[];
  selectedModel: string;
  updateUser: (patch: Partial<import("@/lib/api").User>) => Promise<void>;
  /** The account's Location switch: a location question need not wait for an on one to save. */
  locationSwitch?: LocationSwitch;
  t: Translate;
  onStreamBusy?: () => void;
  /** Says why a send stopped offline (the thread's offline card); `retry` sends it again once the
   * connection is back. A send that waits in the thread instead goes to `onOfflineQueued`. */
  onOfflineBlocked?: (retry?: () => void) => void;
  /** A message sent offline waits in the thread (`useOfflineRetry`). */
  onOfflineQueued?: (queued: OfflineQueued) => boolean;
  isOffline: boolean;
  /** The day's limit is reached (any plan by a refusal, Free by its count): no send leaves (the banner says why). */
  quotaBlocked?: boolean;
  /** Runs before a send is painted (a window around a highlighted message goes to the newest page). */
  beforeSend?: () => Promise<unknown>;
  /** Run image generation for detected image-intent text (no confirmation sheet). */
  onGenerateImage?: (request: ImageGenSubmit) => void;
  imageGenerating?: boolean;
  /** Says a send's failed upload (`useUploadFailureReport`); without one, the upload's toast. */
  reportUploadFailure?: (error: unknown) => void;
};

/** A draft for another chat's composer: its text and file wait in that chat's own slot. */
function useStashComposerDraft(
  stashText: (key: string, text: string) => void,
  stashAttachment: (key: string, openKey: string, attachment: ComposerSendDraft["attachment"]) => void,
  getThreadKey: () => string,
) {
  return useCallback((forChatId: string | null, draft: ComposerSendDraft) => {
    const key = composerThreadKey(forChatId);
    stashText(key, draft.text);
    stashAttachment(key, getThreadKey(), draft.attachment);
  }, [stashText, stashAttachment, getThreadKey]);
}

export function useChatSend({
  token,
  chatId,
  chatLoading = false,
  routeChatId,
  view,
  setChatId,
  setChatTitle,
  router,
  draft,
  scroll,
  streaming,
  sendMessage,
  sendStart,
  editThread,
  messages,
  selectedModel,
  updateUser,
  locationSwitch = "unknown",
  t,
  onStreamBusy,
  onOfflineBlocked, onOfflineQueued,
  isOffline, quotaBlocked = false,
  beforeSend,
  onGenerateImage,
  imageGenerating = false, reportUploadFailure,
}: Options) {
  const { creatingRef, discardEmptyChat } = draft;
  const { ref: viewRef, revision } = view;
  const { newMessageCountRef } = scroll;

  const {
    setInput, release,
    inputRef, editRevision,
    switchThread,
    adoptComposerThread,
    stashFailedDraftForThread,
    resetForNewSession,
    getThreadKey,
  } = useComposerDraftApi();
  const feedback = useActionFeedbackOptional();
  const { pendingAttachment, pendingAttachmentRef, attachmentRevision, setPendingAttachment, replacePendingAttachment, attachPastedText,
    switchAttachmentThread, stashAttachmentForThread, resetAttachmentDrafts } = useSendAttachment(token);
  const ensureChatId = useEnsureChatId({ chatId, selectedModel, draft, setChatId, setChatTitle, router });
  const [sendPhase, setSendPhase] = useState<ChatSendPhase>("idle");
  const [pendingOutboundId, setPendingOutboundId] = useState<string | null>(null);

  const sendInFlightRef = useRef(false);
  const composerThread = composerThreadKey(routeChatId);
  const session = getSessionGeneration();
  const { owns, mounted } = useViewOwner(`${session}:${composerThread}`);
  const {
    attachSheetOpen,
    setAttachSheetOpen,
    mathScannerOpen,
    setMathScannerOpen,
    attachPicking,
    attachPickInFlightRef,
    handlePickAttachment,
    handleAttachmentSheetSelect,
  } = useComposerAttachmentSheet({
    token,
    streaming,
    session,
    viewRef,
    sendInFlightRef,
    replacePendingAttachment,
    feedback,
    t,
  });

  const previousComposerRef = useRef({ thread: composerThread, session, revision });
  useLayoutEffect(() => {
    const fromKey = getThreadKey();
    const previous = previousComposerRef.current;
    previousComposerRef.current = { thread: composerThread, session, revision };
    const accountChanged = previous.session !== session;
    const viewChanged = previous.revision !== revision;
    // Wipe before switchThread: the shared "new" key no-ops and would keep the
    // previous account's unsent text if we only switched.
    if (accountChanged) {
      resetForNewSession();
      resetAttachmentDrafts();
    }
    switchThread(composerThread);
    if (!accountChanged && !viewChanged && previous.thread === composerThread) return;
    sendInFlightRef.current = false;
    setSendPhase("idle"); hideSendUpload(); // The last chat's file goes on uploading, unseen here.
    setPendingOutboundId(null);
    if (!accountChanged && fromKey === composerThread) return;
    if (!accountChanged) switchAttachmentThread(fromKey, composerThread);
    setAttachSheetOpen(false);
    setMathScannerOpen(false);
  }, [
    composerThread, session, switchThread, getThreadKey, switchAttachmentThread, resetForNewSession,
    resetAttachmentDrafts, setAttachSheetOpen, setMathScannerOpen, revision,
  ]);
  useQueuedComposerInput({ composerThread, signedIn: Boolean(token), session, replacePendingAttachment });
  const restoreFailedSend = useRestoreFailedSend({
    token, editThread, newMessageCountRef, pendingAttachmentRef, setPendingAttachment,
    stashAttachmentForThread, setPendingOutboundId, sendInFlightRef, setSendPhase, t,
  });
  const queueNewChatSend = usePendingChatSend({
    chatId, routeChatId, session, viewRef, sendMessage, setPendingOutboundId,
    sendInFlightRef, setSendPhase, stashAttachmentForThread, restoreFailedSend,
  });

  const { clearComposer, paintUserTurn } = usePaintUserTurn({
    setInput, setPendingAttachment, setPendingOutboundId, editThread, newMessageCountRef, sendStart,
  });

  /** A send to a chat that does not exist yet: it waits for the new chat's id. */
  const sendToNewChat = useCallback(
    async (send: PaintedSend, pending: ReturnType<typeof buildPendingSendAfterCreate>, giveBack: () => void) => {
      setSendPhase("creating");
      try {
        const id = await ensureChatId({
          isCurrent: () => send.isCurrentView() && send.isCurrentSend() && (send.dots?.current() ?? true),
          discard: discardEmptyChat,
          adopt: adoptComposerThread,
        });
        if (!id) giveBack();
        else queueNewChatSend({ chatId: id, session, originViewVersion: send.version, isCurrentSend: send.isCurrentSend, waited: send.waited, ...pending });
      } catch {
        giveBack();
        if (send.isCurrentView()) feedback?.error(t("chat.not_sent"));
      }
    },
    [ensureChatId, discardEmptyChat, adoptComposerThread, session, queueNewChatSend, feedback, t],
  );

  const routeSend = useChatSendRoute({
    token, chatId, messages, selectedModel, imageGenerating, onGenerateImage, sendMessage, sendStart, updateUser,
    locationSwitch, t,
    pendingAttachmentRef, setPendingAttachment, setPendingOutboundId, sendInFlightRef, setSendPhase,
    restoreFailedSend, sendToNewChat, reportUploadFailure,
  });
  const { handleSend, sendTappedLine } = useChatSendAdmission({
    session, viewRef, mounted, inputRef, editRevision, attachmentRevision, getThreadKey, pendingAttachmentRef, sendInFlightRef,
    creatingRef, attachPickInFlightRef, token, chatId, routeChatId, chatLoading, isOffline,
    quotaBlocked, streaming, onStreamBusy, onOfflineBlocked, onOfflineQueued, beforeSend, clearComposer,
    paintUserTurn, routeSend, restoreFailedSend, setSendPhase,
  });

  const removePendingAttachment = useCallback(() => replacePendingAttachment(null), [replacePendingAttachment]);

  const restoreComposerDraft = useCallback((recovered: ComposerSendDraft): boolean => {
    if (session !== getSessionGeneration() || !owns() ||
        getThreadKey() !== composerThread || sendInFlightRef.current || streaming || attachPickInFlightRef.current) return false;
    // Keep the queued send until the composer can take it without displacing newer work.
    if (inputRef.current.length > 0 || pendingAttachmentRef.current) {
      feedback?.error(t("chat.restore_draft_blocked"));
      return false;
    }
    setInput(recovered.text);
    if (recovered.offlineId) release(recovered.offlineId, true);
    setPendingAttachment(recovered.attachment);
    return true;
  }, [
    session, owns, getThreadKey, composerThread, streaming, inputRef, pendingAttachmentRef, feedback, t,
    setInput, release, setPendingAttachment, attachPickInFlightRef,
  ]);

  const stashComposerDraft = useStashComposerDraft(stashFailedDraftForThread, stashAttachmentForThread, getThreadKey);
  const { handleMathScanCaptured } = useMathScanSend({
    inputRef,
    setInput,
    replacePendingAttachment,
    setMathScannerOpen,
    handleSend,
  });

  return {
    setInput, inputRef, stashComposerDraft,
    pendingAttachment,
    setPendingAttachment,
    removePendingAttachment, attachPastedText,
    attachPicking,
    sendPhase,
    attachSheetOpen,
    setAttachSheetOpen,
    mathScannerOpen,
    setMathScannerOpen,
    handleSend,
    sendTappedLine,
    restoreComposerDraft,
    handlePickAttachment,
    handleAttachmentSheetSelect,
    handleMathScanCaptured,
    creatingRef,
    pendingOutboundId,
  };
}
