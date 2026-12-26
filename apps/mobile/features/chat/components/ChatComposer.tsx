import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  StyleSheet,
  useWindowDimensions,
  View,
  type ViewStyle,
  type TextInputInstance,
} from "react-native";
import Animated, {
  useAnimatedStyle,
  type AnimatedStyle,
  type SharedValue,
} from "react-native-reanimated";
import { LinearGradient } from "expo-linear-gradient";
import {
  COMPOSER_GAP_FADE_LOCATIONS,
  composerGapFadeColors,
} from "@/features/chat/components/chromeFade";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { type MeterLevel, VoiceComposerWaveform } from "@/features/speech/components/VoiceComposerWaveform";
import { MATH_DRAFT_PREVIEW_HEIGHT } from "@/features/chat/components/mathDraftStyles";
import {
  ComposerAttachButton,
  ComposerMathTopRow,
  ComposerExpandControl,
  useComposerPrompt,
  ComposerScanHint,
  COMPOSER_SCAN_HINT_HEIGHT,
  ComposerStatusLines,
} from "@/features/chat/components/ComposerControls";
import { ComposerSendControls } from "@/features/chat/components/ComposerSendControls";
import { ComposerDraftField } from "@/features/chat/components/ComposerDraftField";
import { useReadingColumnStyle } from "@/features/chat/hooks/useReadingColumn";
import { MathKeyboardBar } from "@/features/chat/components/MathKeyboardBar";
import { MATH_LIVE_ANSWER_HEIGHT, MathLiveAnswer, mathCardStyles } from "@/features/chat/components/MathLiveAnswer";
import { makeChatComposerStyles } from "@/features/chat/components/chatComposerStyles";
import { ComposerAttachmentPreview } from "@/features/attachments/components/ComposerAttachmentPreview";
import {
  useComposerDraftApiOptional,
  useComposerDraftValueOptional,
} from "@/features/chat/context/ComposerDraftContext";
import { useAuthToken } from "@/contexts/AuthContext";
import { useComposerFieldLayout } from "@/features/chat/hooks/useComposerFieldLayout";
import { useComposerRowFit } from "@/features/chat/hooks/useComposerRowFit";
import { useMathKeyboardInsert, useMathKeyboardRequests } from "@/features/chat/hooks/useMathKeyboardInsert";
import { useMathPadField } from "@/features/chat/hooks/useMathPadField";
import { useUnitConverter } from "@/features/chat/hooks/useUnitConverter";
import { useComposerPaste } from "@/features/chat/hooks/useComposerPaste";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import {
  CHAT_COMPOSER_MIN_BOTTOM_PAD,
  COMPOSER_CONTROL_SIZE,
  COMPOSER_GAP_FADE_OVERLAP,
  composerShowsMic,
  composerShowsSend,
} from "@/features/chat/model/composerLogic";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";
import type { IconName } from "@/ui/icons/names";

function noopComposerInput(_text: string) {}
function noopOpen() {}

// One 36 pt row (+, the field, the scanner and the mic) + the card's 4 pt above and below (its edge
// and padding: a flat white card) + 6 pt shell air above and below.
export const COMPOSER_HEIGHT = COMPOSER_CONTROL_SIZE + 20;
const COMPOSER_STATUS_LINE_HEIGHT = 18;

type Props = {
  visible: boolean;
  animatedContainerStyle?: AnimatedStyle<ViewStyle>;
  /** How far the keyboard lifts the composer off its resting pad, frame by frame. */
  keyboardLift?: SharedValue<number>;
  streaming: boolean;
  /** A picked file is still being prepared: Send and Attach wait for it. */
  attachPicking?: boolean;
  sendBusy?: boolean;
  sendStatus?: string;
  pendingAttachment: PendingAttachment | null;
  onRemoveAttachment: () => void;
  /** Makes a long paste the composer's attachment; false when it could not (useComposerPaste). */
  onPasteAsFile?: (text: string) => boolean;
  /**
   * Says why a paste added nothing, in the chat's banner over the composer (it rises with the
   * keyboard; the app's toast sits under it). Without it the app's toast says it.
   */
  onNotice?: (message: string, icon?: IconName, tone?: ActionFeedbackTone) => void;
  onCloseAttachSheet: () => void;
  onPickAttachment: () => void;
  onSend: (text?: string, options?: { leaveComposer?: boolean }) => void;
  onStop: () => void;
  isOffline: boolean;
  /** The day's limit is reached (any plan by a refusal, Free by its count or its spent tokens): Send is off (the banner above says why). */
  quotaBlocked?: boolean;
  voiceAvailable?: boolean;
  voiceRecording?: boolean;
  voiceTranscribing?: boolean;
  /** Send ended the take and its words are landing: Send shows busy. */
  voiceSending?: boolean;
  voiceMeterLevel?: MeterLevel;
  onVoicePress?: () => void;
  /** Send during a take: ends it and sends the draft once the take's words land. */
  onSendVoice?: () => void;
  /** Drops the open mic take, including a transcription already in flight. */
  onCancelVoice?: () => void;
  /**
   * A live talk call is up, from connecting to hang-up: the composer is not drawn (the
   * call's own mute and end buttons take the row). The draft stays in its context.
   */
  liveTalkActive?: boolean;
  onOpenMathScanner?: () => void;
  onMathChromeHeightChange?: (height: number, padHeight: number) => void;
  /** Extra field height past one line, so the thread moves up with the pill. */
  onInputFrameExtraChange?: (extra: number) => void;
};

/**
 * Where the full-height composer starts. The maths pad's page covers the whole screen, the
 * strip under the status bar included, so the thread's top buttons never show over it; it has
 * no +, mic, scanner or expand control either (the owner, 2026-11-23). Send stays.
 */
function expandedTop(mathPad: boolean, insetTop: number) {
  return mathPad ? { top: 0, paddingTop: insetTop + Space.xs } : { top: insetTop + Space.xs };
}

export const ChatComposer = memo(function ChatComposer({
  visible,
  animatedContainerStyle,
  keyboardLift,
  streaming,
  attachPicking = false,
  sendBusy = false,
  sendStatus,
  pendingAttachment,
  onRemoveAttachment,
  onPasteAsFile, onNotice,
  onCloseAttachSheet,
  onPickAttachment,
  onSend,
  onStop,
  isOffline, quotaBlocked = false,
  voiceAvailable = false,
  voiceRecording = false,
  voiceTranscribing = false, voiceSending = false,
  voiceMeterLevel,
  onVoicePress, onSendVoice,
  onCancelVoice,
  liveTalkActive = false,
  onOpenMathScanner,
  onMathChromeHeightChange,
  onInputFrameExtraChange,
}: Props) {
  const prompt = useComposerPrompt();
  const token = useAuthToken();
  const insets = useSafeAreaInsets();
  // Native text scales the field's line box with the system text size.
  const { fontScale } = useWindowDimensions();
  const theme = useTheme();
  const s = useMemo(() => makeChatComposerStyles(theme), [theme]);
  const draft = useComposerDraftValueOptional();
  const draftApi = useComposerDraftApiOptional();
  const input = draft?.input ?? "";
  const onChangeInput = draftApi ? draftApi.typeInput : noopComposerInput;
  const [scanHint, setScanHint] = useState(false);
  const inputRef = useRef<TextInputInstance>(null);
  const math = useMathKeyboardInsert({
    input,
    draftRevision: draft?.revision,
    setInput: onChangeInput, onPadEdit: draftApi?.noteFieldFocused,
    onImageOnlyPaste: onOpenMathScanner ? () => setScanHint(true) : undefined,
  });
  const { showMathPreview, mathBarOpen, toggleMathBar } = math;
  const converter = useUnitConverter(mathBarOpen && math.mathGroup === "converter");
  const hasAttachment = Boolean(pendingAttachment) || attachPicking;
  const { tooLong, ...paste } = useComposerPaste({ input, onPasteAsFile, onNotice, hasAttachment, field: math });
  const padUnder = math.mathBarOpen ? math.padHeight : 0;
  const mathChromeHeight =
    padUnder +
    (math.mathBarOpen ? MATH_LIVE_ANSWER_HEIGHT : 0) +
    (showMathPreview && !mathBarOpen ? MATH_DRAFT_PREVIEW_HEIGHT : 0) +
    (scanHint ? COMPOSER_SCAN_HINT_HEIGHT : 0) +
    (sendStatus ? COMPOSER_STATUS_LINE_HEIGHT : 0) + (tooLong ? COMPOSER_STATUS_LINE_HEIGHT : 0);

  // Kept while the drawer hides the composer, so opening it does not re-lay out the chat.
  useEffect(() => {
    onMathChromeHeightChange?.(mathChromeHeight, padUnder);
  }, [mathChromeHeight, onMathChromeHeightChange, padUnder]);

  const padField = useMathPadField(math.mathBarOpen, inputRef, math.insertSymbol);

  // The system keyboard dismisses on send and stays down while a reply streams.
  // The math pad is not a system keyboard, so close it the same way.
  useEffect(() => {
    if (!streaming || !math.mathBarOpen) return;
    toggleMathBar();
  }, [streaming, math.mathBarOpen, toggleMathBar]);

  // Scanner/expanded chrome belongs to the active draft, not the mounted screen.
  // Switching threads can keep ChatComposer mounted, so clear transient UI explicitly.
  useEffect(() => {
    setScanHint(false);
  }, [draft?.revision]);

  const voiceActive = voiceRecording || voiceTranscribing;
  // While the waveform takes the field's place, the row never splits.
  const rowFit = useComposerRowFit(voiceActive ? "" : input, fontScale);
  const fieldLayout = useComposerFieldLayout({
    input,
    draftRevision: draft?.revision,
    fontScale,
    buttonRowBelow: rowFit.wraps && !mathBarOpen, // the answer's row is in the math chrome
    onInputFrameExtraChange,
    mathPadOpen: mathBarOpen,
  });
  const { composerExpanded, toggleExpanded, showExpandControl } = fieldLayout;
  const stacked = rowFit.wraps || composerExpanded || mathBarOpen;

  const bottomPad = Math.max(insets.bottom, CHAT_COMPOSER_MIN_BOTTOM_PAD);
  const gapFadeStyle = useAnimatedStyle(() => {
    "worklet";
    // The math pad fills the home-indicator gap. A scrim there would paint
    // across the keys instead of the messages above the pill.
    const pad =
      (keyboardLift?.value ?? 0) > 0 || composerExpanded || mathBarOpen ? 0 : bottomPad;
    // Inline the height. Calling an imported helper here runs on the UI
    // thread and aborts the app.
    const height = pad <= 0 ? 0 : pad * 2 + COMPOSER_GAP_FADE_OVERLAP;
    return {
      height,
      bottom: pad > 0 ? -pad : 0,
    };
  });

  const onToggleMathBar = useCallback(() => {
    if (streaming && !mathBarOpen) return;
    const wasOpen = mathBarOpen;
    toggleMathBar();
    if (wasOpen) {
      padField.focusForTyping();
    }
  }, [mathBarOpen, padField, streaming, toggleMathBar]);

  useMathKeyboardRequests(mathBarOpen ? noopOpen : onToggleMathBar);

  const sendAndCloseMath = useCallback(
    () => {
      if (tooLong) return;
      if (math.mathBarOpen && !isOffline) toggleMathBar(); // Offline the send stops: the keyboard stays.
      onSend();
    },
    [math.mathBarOpen, onSend, toggleMathBar, tooLong, isOffline],
  );
  // The Converter's own question: the draft and file waiting under it are the next message.
  const askConversion = useCallback((question: string) => {
    if (!isOffline) toggleMathBar();
    onSend(question, { leaveComposer: true });
  }, [onSend, toggleMathBar, isOffline]);

  const blockStyle = useReadingColumnStyle(s.composerBlock, Space.md, !math.mathBarOpen);
  if (!visible || liveTalkActive) return null;

  const hasSendableContent = Boolean(input.trim() || pendingAttachment);
  const attachmentDisabled = attachPicking || sendBusy || streaming;
  const showMic = composerShowsMic({
    voiceAvailable: Boolean(voiceAvailable && onVoicePress && token),
    voiceRecording,
    voiceTranscribing,
    hasSendableContent,
  });
  const showSend = composerShowsSend({
    voiceRecording,
    voiceTranscribing,
    hasSendableContent,
  });
  const expandedBlockStyle = composerExpanded ? [s.composerBlockExpanded, expandedTop(mathBarOpen, insets.top)] : null;
  const containerStyle = [blockStyle, animatedContainerStyle, expandedBlockStyle];
  const attachButton = mathBarOpen ? null : (
    <ComposerAttachButton
      s={s}
      voiceActive={voiceActive}
      disabled={attachmentDisabled}
      picking={attachPicking}
      onPress={() => {
        if (voiceActive) {
          onCancelVoice?.();
          return;
        }
        onPickAttachment();
      }}
    />
  );
  const trailingControls = (
    <View style={s.trailingControls} onLayout={rowFit.onTrailingLayout} testID="composer-trailing-controls">
      <ComposerSendControls
        s={s}
        streaming={streaming}
        onStop={onStop}
        onSend={sendAndCloseMath}
        showSend={showSend}
        sendBusy={sendBusy}
        isOffline={isOffline} quotaBlocked={quotaBlocked}
        tooLong={tooLong}
        attachBusy={attachPicking}
        showMic={showMic && !mathBarOpen}
        voiceRecording={voiceRecording}
        voiceTranscribing={voiceTranscribing} voiceSending={voiceSending}
        onVoicePress={onVoicePress} onSendVoice={onSendVoice}
        onScanPress={mathBarOpen ? undefined : onOpenMathScanner}
        scanDisabled={attachmentDisabled}
      />
    </View>
  );

  return (
    <Animated.View
      style={containerStyle}
      pointerEvents="box-none"
      testID="chat-composer"
    >
      <Animated.View
        pointerEvents="none"
        style={[s.bottomFade, gapFadeStyle]}
        testID="composer-bottom-fade"
      >
        <LinearGradient
          colors={composerGapFadeColors(theme.bg)}
          locations={[...COMPOSER_GAP_FADE_LOCATIONS]}
          style={StyleSheet.absoluteFill}
        />
      </Animated.View>
      <View style={[s.composerAnchor, composerExpanded && s.expandedFill]}>
        <View style={[s.composer, composerExpanded && s.expandedFill]}>
          {scanHint && onOpenMathScanner ? (
            <ComposerScanHint
              s={s}
              onOpenScanner={() => {
                setScanHint(false);
                onOpenMathScanner();
              }}
              onDismiss={() => setScanHint(false)}
            />
          ) : null}
          <View style={[s.inputStack, composerExpanded && s.expandedFill]}>
          <View style={composerExpanded && s.expandedFill}>
          <View
            testID="composer-surface"
            style={[
              s.inputWrap,
              composerExpanded && s.expandedFill, mathBarOpen && s.inputWrapMath,
            ]}
          >
            {pendingAttachment ? (
              <ComposerAttachmentPreview
                attachment={pendingAttachment}
                uploading={attachPicking}
                onRemove={onRemoveAttachment}
              />
            ) : null}
            {mathBarOpen ? <ComposerMathTopRow s={s} onBack={onToggleMathBar} onClear={input && !converter.active ? () => { onChangeInput(""); math.moveCaret(0); } : undefined} /> : showExpandControl ? (
              <ComposerExpandControl
                s={s}
                expanded={composerExpanded}
                onPress={() => {
                  toggleExpanded();
                  padField.focusSoon();
                }}
              />
            ) : null}
            {/* One row while the draft fits: + just before the caret, the field, then the scanner
                and the mic (Send once there is text). Once it wraps, the text runs end to end over the buttons. */}
            <View
              testID="composer-input-row"
              style={[s.inputRowMain, composerExpanded && s.inputRowMainExpanded]}
              onLayout={rowFit.onRowLayout}
            >
              {stacked ? null : attachButton}
              {voiceRecording || voiceTranscribing ? (
                <VoiceComposerWaveform
                  recording={voiceRecording}
                  transcribing={voiceTranscribing}
                  meterLevel={voiceMeterLevel}
                />
              ) : (
                <ComposerDraftField
                  input={input} inputRef={inputRef} prompt={prompt} s={s} stacked={stacked}
                  math={math} layout={fieldLayout} onFieldChange={paste.onFieldChange}
                  onCloseAttachSheet={onCloseAttachSheet} converter={converter}
                />
              )}
              {stacked ? null : trailingControls}
            </View>
            {stacked && !converter.active ? ( // the converter shows its own answer and Send
              <View style={[s.controlsRow, mathBarOpen && mathCardStyles.controlsRow]} testID="composer-controls-row">
                {mathBarOpen ? <MathLiveAnswer input={input} token={token} isOffline={isOffline} /> : attachButton}
                {trailingControls}
              </View>
            ) : null}
            <ComposerStatusLines s={s} input={input} tooLong={tooLong} sendStatus={sendStatus} />
          </View>
          </View>
          {math.mathBarOpen ? (
            <MathKeyboardBar
              open height={math.padHeight}
              onInsert={padField.insert}
              onCaret={math.stepCaret}
              onAsk={askConversion}
              onStop={onStop}
              streaming={streaming}
              onBackspace={math.backspace}
              group={math.mathGroup}
              onGroupChange={math.setMathGroup} converter={converter}
            />
          ) : null}
        </View>
        </View>
      </View>
    </Animated.View>
  );
});
