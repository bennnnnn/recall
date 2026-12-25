import { useCallback, useState } from "react";
import { Keyboard } from "react-native";

import type { UpgradeSource } from "@/features/billing/components/UpgradeSheet";
import type { User } from "@/lib/api";
import type { useChatScroll } from "@/features/chat/hooks/useChatScroll";
import type { useChatSend } from "@/features/chat/hooks/useChatSend";
import type { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";
import type { useEnsureChatId } from "@/features/chat/hooks/useEnsureChatId";
import { useComposerDictation } from "@/features/chat/hooks/useComposerDictation";
import type { EditThread } from "@/features/chat/model/threadEdit";
import { useLiveTalk } from "@/features/speech/hooks/useLiveTalk";

type Options = {
  token: string | null;
  user: User | null;
  routeChatId: string | undefined;
  chatId: string | null;
  /** The model a typed send goes with (Settings): a spoken turn in live talk is sent with it too. */
  selectedModel: string;
  send: ReturnType<typeof useChatSend>;
  scroll: Pick<ReturnType<typeof useChatScroll>, "scrollToLatest" | "newMessageCountRef">;
  /** Shows the newest message, reading the newest page first when an older one is open; false, the
   * list left where it is, when that page could not be read or is not wanted any more. */
  showNewest: (wanted: () => boolean) => Promise<boolean>;
  /** The open chat's id, or a new chat made the open one. */
  ensureChatId: ReturnType<typeof useEnsureChatId>;
  view: Pick<ReturnType<typeof useChatViewVersion>, "now">;
  editThread: EditThread;
  isOffline: boolean;
  /** Opens the plans: a plan without dictation or live talk. */
  openUpgrade: (source: UpgradeSource) => void;
  /** A turn was saved; `userText` is its own user line, for a chat that may not be on screen. */
  onFirstReply: (id?: string | null, userText?: string) => void;
  t: (key: string) => string;
};

/**
 * What surrounds the composer on the chat screen: the mic, live talk, the attachment
 * sheet and the maths scanner, and the extra height the scanner bar and a grown input
 * take. ChatScreen lays them out; this hook wires them (structure ticket ST-08).
 */
export function useChatComposerWiring({
  token, user, routeChatId, chatId, selectedModel, send, scroll, showNewest, ensureChatId, view, editThread, isOffline, openUpgrade,
  onFirstReply, t,
}: Options) {
  const [mathChromeExtra, setMathChromeExtra] = useState(0);
  // The attachment menu rises over the maths pad alone, not the preview or hints above the field.
  const [mathPadHeight, setMathPadHeight] = useState(0);
  const onMathChromeHeightChange = useCallback((height: number, padHeight: number) => {
    setMathChromeExtra(height);
    setMathPadHeight(padHeight);
  }, []);
  const [composerInputExtra, setComposerInputExtra] = useState(0);

  const {
    voiceInputAvailable,
    voiceRecording,
    voiceTranscribing,
    voiceSending,
    voiceMeterLevel,
    toggleVoiceInput: handleToggleVoiceInput,
    sendVoiceTake,
    cancelVoiceInput,
  } = useComposerDictation({
    token, user, routeChatId, setInput: send.setInput, inputRef: send.inputRef, sendDraft: send.handleSend, openUpgrade, t,
  });

  // A chat that cannot be made is null: live talk then says so and does not start, since
  // a call with nowhere to save its turns spent minutes and kept nothing. Opened from an old
  // message, the thread shows the newest page first, as before a send: a spoken turn put after
  // the old one hid every message between them (#3204). That page unread, no call starts:
  // undefined, as the page's own failure is on screen.
  const viewNow = view.now;
  const ensureLiveTalkChatId = useCallback(async (isCurrent: () => boolean) => {
    // Hung up first, the new chat stays the composer's draft: a send may be waiting for it.
    const id = await ensureChatId({ isCurrent, keepsDraft: viewNow() }).catch(() => null);
    if (!id) return null;
    return (await showNewest(isCurrent)) ? id : undefined;
  }, [ensureChatId, showNewest, viewNow]);
  const liveTalk = useLiveTalk({
    token,
    chatId,
    model: selectedModel,
    ensureChatId: ensureLiveTalkChatId, viewNow,
    editThread,
    isOffline,
    onUpgrade: () => openUpgrade("live_talk"),
    onScrollToLatest: scroll.scrollToLatest,
    newMessageCountRef: scroll.newMessageCountRef,
    onFirstReply,
    t,
  });

  const { setAttachSheetOpen, setMathScannerOpen } = send;
  const closeAttachSheet = useCallback(() => {
    setAttachSheetOpen(false);
  }, [setAttachSheetOpen]);

  const closeMathScanner = useCallback(() => {
    setMathScannerOpen(false);
  }, [setMathScannerOpen]);
  const openMathScanner = useCallback(() => {
    // Tapped mid-typing: the keyboard goes before the camera opens, as for the + and the ⋮.
    Keyboard.dismiss();
    setMathScannerOpen(true);
  }, [setMathScannerOpen]);

  return {
    mathChromeExtra,
    composerInputExtra,
    liveTalk,
    attachments: {
      attachSheetOpen: send.attachSheetOpen,
      closeAttachSheet,
      attachPicking: send.attachPicking,
      pendingAttachment: send.pendingAttachment,
      removePendingAttachment: send.removePendingAttachment,
      attachPastedText: send.attachPastedText,
      handlePickAttachment: send.handlePickAttachment,
      handleAttachmentSheetSelect: send.handleAttachmentSheetSelect,
      mathScannerOpen: send.mathScannerOpen,
      closeMathScanner,
      handleMathScanCaptured: send.handleMathScanCaptured,
      onOpenMathScanner: openMathScanner,
      onMathChromeHeightChange,
      onInputFrameExtraChange: setComposerInputExtra,
      attachSheetLift: mathPadHeight,
    },
    voice: {
      voiceAvailable: voiceInputAvailable,
      voiceRecording,
      voiceTranscribing,
      voiceSending,
      voiceMeterLevel,
      toggleVoiceInput: handleToggleVoiceInput,
      sendVoiceTake,
      cancelVoiceInput,
      onLiveTalkPress: liveTalk.open,
    },
  };
}
