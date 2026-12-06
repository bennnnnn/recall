import { useCallback, useState, type MutableRefObject } from "react";

import type { UpgradeSource } from "@/features/billing/components/UpgradeSheet";
import type { User } from "@/lib/api";
import type { useChatScroll } from "@/features/chat/hooks/useChatScroll";
import type { useChatSend } from "@/features/chat/hooks/useChatSend";
import { useComposerDictation } from "@/features/chat/hooks/useComposerDictation";
import type { FirstReply } from "@/features/chat/model/chatTurnCore";
import type { EditThread } from "@/features/chat/model/threadEdit";
import { useLiveTalk } from "@/features/speech/hooks/useLiveTalk";

type Options = {
  token: string | null;
  user: User | null;
  routeChatId: string | undefined;
  chatId: string | null;
  send: ReturnType<typeof useChatSend>;
  scroll: Pick<ReturnType<typeof useChatScroll>, "scrollToLatest" | "newMessageCountRef">;
  /** The open chat's id, or a new chat made the open one. */
  ensureChatId: () => Promise<string | null>;
  editThread: EditThread;
  isOffline: boolean;
  /** Opens the plans: a plan without dictation or live talk. */
  openUpgrade: (source: UpgradeSource) => void;
  /** Bound once the render commits (ChatScreen): useChat calls it before the title hook exists. */
  onFirstReplyRef: MutableRefObject<(id?: string | null, reply?: FirstReply) => Promise<void>>;
  t: (key: string) => string;
};

/**
 * What surrounds the composer on the chat screen: the mic, live talk, the attachment
 * sheet and the maths scanner, and the extra height the scanner bar and a grown input
 * take. ChatScreen lays them out; this hook wires them (structure ticket ST-08).
 */
export function useChatComposerWiring({
  token, user, routeChatId, chatId, send, scroll, ensureChatId, editThread, isOffline, openUpgrade,
  onFirstReplyRef, t,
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
  // a call with nowhere to save its turns spent minutes and kept nothing.
  const ensureLiveTalkChatId = useCallback(() => ensureChatId().catch(() => null), [ensureChatId]);
  const liveTalk = useLiveTalk({
    token,
    chatId,
    ensureChatId: ensureLiveTalkChatId,
    editThread,
    isOffline,
    onUpgrade: () => openUpgrade("live_talk"),
    onScrollToLatest: scroll.scrollToLatest,
    newMessageCountRef: scroll.newMessageCountRef,
    onFirstReply: (id?: string | null) => {
      void onFirstReplyRef.current(id);
    },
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
