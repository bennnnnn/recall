import { memo, ReactElement, RefObject, useCallback, useEffect, useState } from "react";
import { StyleSheet, View, type NativeScrollEvent, type NativeSyntheticEvent } from "react-native";
import { FlashListRef, ListRenderItemInfo } from "@shopify/flash-list";
import { type SharedValue } from "react-native-reanimated";

import { ActionBanner, type ActionFeedbackTone } from "@/ui/feedback/ActionBanner";
import { AttachmentSourceSheet } from "@/features/attachments/components/AttachmentSourceSheet";
import { LazyMathEquationScanner } from "@/features/scanner/components/LazyMathEquationScanner";
import { ChatComposer } from "@/features/chat/components/ChatComposer";
import { ChatInlineError } from "@/features/chat/components/ChatInlineError";
import { ChatMessageList } from "@/features/chat/components/ChatMessageList";
import { ChatQuotaNudge } from "@/features/chat/components/ChatQuotaNudge";
import type { ChatScreenStyles } from "@/features/chat/components/chatScreenStyles";
import { ChatScrollFab } from "@/features/chat/components/ChatScrollFab";
import {
  READ_ALOUD_PLAYER_HEIGHT,
  ReadAloudPlayer,
  useReadAloudShowing,
} from "@/features/speech/components/ReadAloudPlayer";
import { CHAT_FLOAT_GAP, chatBannerClearance, composerShowsStop } from "@/features/chat/model/composerLogic";
import type { ChatListScroll } from "@/features/chat/hooks/useChatScroll";
import { UpgradeSheet, type UpgradeSource } from "@/features/billing/components/UpgradeSheet";
import { StreamingDraftProvider } from "@/features/chat/context/StreamingDraftContext";
import { useTranslation } from "react-i18next";
import type { AttachmentSource } from "@/features/attachments/components/AttachmentSourceSheet";
import type { Message } from "@/lib/api";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import type { ScannerSubject } from "@/lib/scanner/subjects";
import type { ResolvedChatError } from "@/features/chat/model/errorMessage";
import type { IconName } from "@/ui/icons/names";
import type { Theme } from "@/lib/theme/colors";
import { useDrawerOpen } from "@/contexts/DrawerContext";
import { SheetCover } from "@/ui/overlay/Sheet";
import { useThreadFeet } from "@/features/chat/components/ChatQuotaReply";
import { ChatConnectionNotice } from "@/features/chat/components/ChatConnectionNotice";
import { useNetwork } from "@/contexts/NetworkContext";
import { connectionLineKey } from "@/lib/network/connectionLine";
import type { ComposerKeyboard } from "@/features/chat/hooks/useKeyboardInset";

export interface ChatScreenLayoutProps {
  styles: ChatScreenStyles;
  theme: Theme;
  /** Clearance above the composer with the keyboard down; chrome above it rides `keyboardLift`. */
  restingComposerClearance: number;
  /** The header's bottom edge, where the connection line sits. */
  headerInset: number;
  /** Where the list starts: under the header and, while it shows, the connection line. */
  listTopInset: number;
  /** The list's bottom pad with the keyboard down; a spacer under the list adds `keyboardLift`. */
  restingListBottomPad: number;
  /** How far the keyboard lifts the composer, frame by frame on the UI thread. */
  keyboardLift: SharedValue<number>;
  emptyHeight: number;
  /**
   * Space the read-aloud player and measured banner cover above the composer. The layout
   * reserves it under the newest row, even when the player shows without a banner.
   */
  onBannerExtraChange?: (extra: number) => void;
}

export interface ChatScreenListProps {
  listRef: RefObject<FlashListRef<Message> | null>;
  messages: Message[];
  hasMoreOlder: boolean;
  loadingOlder: boolean;
  newerPage: { loading: boolean; load: () => Promise<void> } | null;
  chatLoading: boolean;
  routeChatId?: string;
  renderItem: (info: ListRenderItemInfo<Message>) => ReactElement | null;
  onLoadOlder: () => void;
  onScroll: (event: NativeSyntheticEvent<NativeScrollEvent>) => void;
  onScrollEnd: () => void;
  scroll?: ChatListScroll;
  header: ReactElement | null;
}

export interface ChatScreenComposerProps {
  /** The composer's place on the keyboard and the keyboard's corrected height. */
  keyboard?: ComposerKeyboard;
  streaming: boolean;
  /** The reply's text is all in and only its save is left: Send works, Stop is gone. */
  replySaving: boolean;
  attachPicking: boolean;
  sendBusy: boolean;
  sendStatus?: string;
  pendingAttachment: PendingAttachment | null;
  onRemoveAttachment: () => void;
  /** Makes a long paste the composer's attachment; false when it could not. */
  onPasteAsFile?: (text: string) => boolean;
  /** The chat's banner over the composer, lifted with the keyboard: why a paste added nothing. */
  onNotice?: (message: string, icon?: IconName, tone?: ActionFeedbackTone) => void;
  onPickAttachment: () => void;
  onOpenMathScanner?: () => void;
  onMathChromeHeightChange?: (height: number, padHeight: number) => void;
  onInputFrameExtraChange?: (extra: number) => void;
  onSend: (text?: string) => void;
  onStop: () => void;
  isOffline: boolean;
  quotaBlocked?: boolean;
  voiceAvailable: boolean;
  voiceRecording: boolean;
  voiceTranscribing: boolean;
  /** Send ended the take and its words are landing: Send shows busy. */
  voiceSending?: boolean;
  voiceMeterLevel: SharedValue<number>;
  onVoicePress?: () => void;
  /** Send during a take: ends it and sends the draft once its words land. */
  onSendVoice?: () => void;
  onCancelVoice?: () => void;
  onLiveTalkPress?: () => void;
  /** A live talk call is up: the composer steps aside for the call's own controls. */
  liveTalkActive?: boolean;
}

export interface ChatScreenChromeProps {
  actionBanner: {
    message: string;
    icon?: IconName;
    tone?: ActionFeedbackTone;
    /** One button on the notice (Retry). */
    action?: { label: string; onPress: () => void };
  } | null;
  onDismissActionBanner: () => void;
  showScrollToBottom: boolean;
  scrollAwayCount: number;
  onScrollToLatest: () => void;
  quotaNudgeVisible: boolean;
  quotaLabel: string;
  /** The day's messages are used up: said in the chat, where the next reply would appear
   * (`ChatQuotaReply`), never as the banner. */
  quotaOut: boolean;
  /** What that line says: Free's messages used up, or the day's limit reached. */
  quotaOutLabel: string;
  /** None on a paid plan: nothing to upgrade to, and the running-low banner is Free's. */
  onQuotaUpgrade?: () => void;
  onQuotaDismiss: () => void;
  chatError: ResolvedChatError | null;
  isPaid: boolean;
  onUpgrade: () => void;
  onRetryChatError: () => void;
  onChangeModel: () => void;
  onDismissChatError: () => void;
}

export interface ChatScreenSheetsProps {
  attachSheetOpen: boolean;
  onCloseAttachSheet: () => void;
  /** The math keyboard's height: open over it, the attach sheet covers the composer instead. */
  attachSheetLift?: number;
  onAttachmentSource: (source: AttachmentSource) => void;
  mathScannerOpen: boolean;
  onCloseMathScanner: () => void;
  /**
   * The scanner's cropped photo and its tab's subject: sent at once with the tab's caption, read
   * and solved in the turn; on Other only attached to the composer, nothing sent.
   */
  onMathScanCaptured: (pending: PendingAttachment, subject: ScannerSubject) => void;
  upgradeVisible: boolean;
  /** Where the paywall was opened from (analytics only). */
  upgradeSource?: UpgradeSource;
  onCloseUpgrade: () => void;
}

export interface ChatScreenBodyProps {
  layout: ChatScreenLayoutProps;
  list: ChatScreenListProps;
  composer: ChatScreenComposerProps;
  chrome: ChatScreenChromeProps;
  sheets: ChatScreenSheetsProps;
}

export const ChatScreenBody = memo(function ChatScreenBody({
  layout,
  list,
  composer,
  chrome,
  sheets,
}: ChatScreenBodyProps) {
  const { t } = useTranslation();
  const drawerOpen = useDrawerOpen();
  const { styles: s, keyboardLift } = layout;
  const { messages } = list;
  const { mathScannerOpen, onCloseMathScanner } = sheets;

  useEffect(() => {
    if (drawerOpen && mathScannerOpen) onCloseMathScanner();
  }, [drawerOpen, mathScannerOpen, onCloseMathScanner]);
  // The maths pad's height is the attach sheet's lift: open, the home has no room for starters.
  const { listFooter, homeFoot, emptyReply } = useThreadFeet({
    lift: keyboardLift, chrome, hasMessages: messages.length > 0,
    onOpenScanner: composer.onOpenMathScanner, padOpen: (sheets.attachSheetLift ?? 0) > 0,
  });

  return (
    <View style={s.container}>
      {/* Everything the attach sheet covers; the sheets and the toast are drawn beside it. */}
      <SheetCover covered={sheets.attachSheetOpen && !drawerOpen} style={coverStyles.fill}>
        <StreamingDraftProvider>
          <ChatMessageList
            listRef={list.listRef}
            messages={messages}
            headerInset={layout.listTopInset}
            listBottomPad={layout.restingListBottomPad}
            hasMoreOlder={list.hasMoreOlder}
            loadingOlder={list.loadingOlder}
            newerPage={list.newerPage}
            chatLoading={list.chatLoading}
            routeChatId={list.routeChatId}
            emptyHeight={layout.emptyHeight}
            renderItem={list.renderItem}
            onLoadOlder={list.onLoadOlder}
            onScroll={list.onScroll}
            onScrollEnd={list.onScrollEnd}
            scroll={list.scroll}
            header={list.header}
            footer={listFooter}
            covered={composer.liveTalkActive}
            homeFoot={homeFoot}
            emptyReply={emptyReply}
          />
        </StreamingDraftProvider>

        <ChatComposer
          visible={!drawerOpen}
          animatedContainerStyle={composer.keyboard?.style}
          keyboardHeight={composer.keyboard?.height}
          streaming={composerShowsStop(composer)}
          attachPicking={composer.attachPicking}
          sendBusy={composer.sendBusy}
          sendStatus={composer.sendStatus}
          pendingAttachment={composer.pendingAttachment}
          onRemoveAttachment={composer.onRemoveAttachment}
          onPasteAsFile={composer.onPasteAsFile}
          onNotice={composer.onNotice}
          onCloseAttachSheet={sheets.onCloseAttachSheet}
          onPickAttachment={composer.onPickAttachment}
          onSend={composer.onSend}
          onStop={composer.onStop}
          isOffline={composer.isOffline}
          quotaBlocked={composer.quotaBlocked}
          voiceAvailable={composer.voiceAvailable}
          voiceRecording={composer.voiceRecording}
          voiceTranscribing={composer.voiceTranscribing}
          voiceSending={composer.voiceSending}
          voiceMeterLevel={composer.voiceMeterLevel}
          onVoicePress={composer.onVoicePress}
          onSendVoice={composer.onSendVoice}
          onCancelVoice={composer.onCancelVoice}
          onLiveTalkPress={composer.onLiveTalkPress}
          liveTalkActive={composer.liveTalkActive}
          onOpenMathScanner={composer.onOpenMathScanner}
          onMathChromeHeightChange={composer.onMathChromeHeightChange}
          onInputFrameExtraChange={composer.onInputFrameExtraChange}
        />

        <ChatChrome
          layout={layout}
          drawerOpen={drawerOpen}
          chrome={chrome}
          onStop={composer.onStop}
          quotaUpgradeLabel={t("chat.quota_nudge_cta")}
        />
      </SheetCover>

      <ChatSheets layout={layout} drawerOpen={drawerOpen} chrome={chrome} sheets={sheets} />
    </View>
  );
});

const coverStyles = StyleSheet.create({ fill: { flex: 1 } });

/**
 * Clearance above the composer for what floats over it: the read-aloud player sits on the
 * composer, so while it shows, the rest rides above it.
 */
function useComposerClearance(resting: number): number {
  return resting + (useReadAloudShowing() ? READ_ALOUD_PLAYER_HEIGHT + CHAT_FLOAT_GAP : 0);
}

type ChatChromeProps = {
  layout: ChatScreenLayoutProps;
  drawerOpen: boolean;
  chrome: ChatScreenChromeProps;
  onStop: () => void;
  quotaUpgradeLabel: string;
};

type BannerKind = "nudge" | "error" | "offline";
type BannerMeasure = { kind: BannerKind | null; height: number };

function measured(previous: BannerMeasure, kind: BannerKind, layoutHeight: number): BannerMeasure {
  const height = Math.ceil(layoutHeight);
  return previous.kind === kind && previous.height === height ? previous : { kind, height };
}

/**
 * The height of the banner showing over the composer, 0 while none does. Each banner's
 * measure is kept under its kind, so one that hides never lends its height to the next.
 */
function useBannerHeight(showing: BannerKind | null) {
  const [measure, setMeasure] = useState<BannerMeasure>({ kind: null, height: 0 });
  const onNudgeHeight = useCallback((height: number) => setMeasure((p) => measured(p, "nudge", height)), []);
  const onErrorHeight = useCallback((height: number) => setMeasure((p) => measured(p, "error", height)), []);
  const onOfflineHeight = useCallback((height: number) => setMeasure((p) => measured(p, "offline", height)), []);
  const height = showing !== null && measure.kind === showing ? measure.height : 0;
  return { height, onNudgeHeight, onErrorHeight, onOfflineHeight };
}

/** What floats over the chat: read-aloud, jump to latest, the quota nudge, the connection line, an error. */
const ChatChrome = memo(function ChatChrome({
  layout,
  drawerOpen,
  chrome,
  onStop,
  quotaUpgradeLabel,
}: ChatChromeProps) {
  const { styles, theme, restingComposerClearance, keyboardLift, onBannerExtraChange } = layout;
  const composerClearance = useComposerClearance(restingComposerClearance);
  const onQuotaUpgrade = chrome.onQuotaUpgrade;
  // One line over the composer at a time: an error, then a lost connection, then the nudge.
  const { status } = useNetwork();
  const lineKey = chrome.chatError ? undefined : connectionLineKey(status);
  const nudgeShows = chrome.quotaNudgeVisible && !chrome.chatError && !lineKey && onQuotaUpgrade !== undefined;
  const banner = useBannerHeight(chrome.chatError ? "error" : lineKey ? "offline" : nudgeShows ? "nudge" : null);
  // The list clears the read-aloud player whether or not a banner rides above it.
  const bannerExtra = chatBannerClearance(banner.height, composerClearance - restingComposerClearance);
  useEffect(() => {
    onBannerExtraChange?.(bannerExtra);
  }, [bannerExtra, onBannerExtraChange]);
  const bannerOffset = composerClearance + CHAT_FLOAT_GAP;
  // Jump to latest sits above the banner, never on it.
  const fabOffset = bannerOffset + (banner.height > 0 ? banner.height + CHAT_FLOAT_GAP : 0);

  return (
    <>
      <ReadAloudPlayer
        visible={!drawerOpen}
        bottomOffset={restingComposerClearance + CHAT_FLOAT_GAP}
        lift={keyboardLift}
      />

      <ChatScrollFab
        visible={!drawerOpen && chrome.showScrollToBottom}
        bottomOffset={fabOffset}
        lift={keyboardLift}
        scrollAwayCount={chrome.scrollAwayCount}
        onPress={chrome.onScrollToLatest}
      />

      {lineKey ? (
        <ChatConnectionNotice
          lineKey={lineKey}
          bottomOffset={bannerOffset}
          lift={keyboardLift}
          onHeightChange={banner.onOfflineHeight}
        />
      ) : null}

      {nudgeShows ? (
        <ChatQuotaNudge
          styles={styles}
          theme={theme}
          bottomOffset={bannerOffset}
          lift={keyboardLift}
          label={chrome.quotaLabel}
          onUpgrade={onQuotaUpgrade}
          onDismiss={chrome.onQuotaDismiss}
          onHeightChange={banner.onNudgeHeight}
        />
      ) : null}

      <ChatInlineError
        error={chrome.chatError}
        bottom={bannerOffset}
        lift={keyboardLift}
        upgradeLabel={!chrome.isPaid ? quotaUpgradeLabel : undefined}
        onUpgrade={!chrome.isPaid ? chrome.onUpgrade : undefined}
        onStop={onStop}
        onRetry={chrome.onRetryChatError}
        onChangeModel={chrome.onChangeModel}
        onDismiss={chrome.onDismissChatError}
        onHeightChange={banner.onErrorHeight}
      />
    </>
  );
});

type ChatSheetsProps = {
  layout: ChatScreenLayoutProps;
  drawerOpen: boolean;
  chrome: ChatScreenChromeProps;
  sheets: ChatScreenSheetsProps;
};

/** The toast and the sheets over the chat: drawn beside what the attach sheet covers. */
const ChatSheets = memo(function ChatSheets({ layout, drawerOpen, chrome, sheets }: ChatSheetsProps) {
  const composerClearance = useComposerClearance(layout.restingComposerClearance);

  return (
    <>
      <ActionBanner
        message={chrome.actionBanner?.message ?? null}
        icon={chrome.actionBanner?.icon}
        tone={chrome.actionBanner?.tone}
        action={chrome.actionBanner?.action}
        bottomOffset={composerClearance + 12}
        lift={layout.keyboardLift}
        onDismiss={chrome.onDismissActionBanner}
      />

      <AttachmentSourceSheet
        visible={sheets.attachSheetOpen && !drawerOpen}
        bottomOffset={sheets.attachSheetLift}
        onClose={sheets.onCloseAttachSheet}
        onSelect={sheets.onAttachmentSource}
      />

      <LazyMathEquationScanner
        visible={sheets.mathScannerOpen}
        onClose={sheets.onCloseMathScanner}
        onCaptured={sheets.onMathScanCaptured}
      />

      <UpgradeSheet
        visible={sheets.upgradeVisible}
        source={sheets.upgradeSource}
        onClose={sheets.onCloseUpgrade}
      />
    </>
  );
});
