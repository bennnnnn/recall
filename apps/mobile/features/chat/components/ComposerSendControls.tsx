import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import type { makeChatComposerStyles } from "@/features/chat/components/chatComposerStyles";
import { useSendUpload } from "@/features/chat/hooks/useSendUpload";
import { COMPOSER_CONTROL_SIZE } from "@/features/chat/model/composerLogic";
import { VoiceMicButton } from "@/features/speech/components/VoiceMicButton";
import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";
import { IconButton } from "@/ui/controls/IconButton";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  s: ReturnType<typeof makeChatComposerStyles>;
  streaming: boolean;
  onStop: () => void;
  onSend: () => void;
  showSend: boolean;
  askMath?: boolean;
  sendBusy: boolean;
  isOffline: boolean;
  /** The day's limit is reached (any plan by a refusal, Free by its count). */
  quotaBlocked?: boolean;
  /** The draft is longer than a message may be: Send waits (the composer's note says why). */
  tooLong?: boolean;
  /** A picked file is still being prepared: Send and the mic wait for it. */
  attachBusy: boolean;
  showMic: boolean;
  voiceRecording: boolean;
  voiceTranscribing: boolean;
  /** Send ended the take and its words are landing (a take the time limit ended is not sent). */
  voiceSending?: boolean;
  onVoicePress?: () => void;
  /** Send during a take: ends it and sends once its words land (the composer's own Send). */
  onSendVoice?: () => void;
  /** Opens the scanner. It stays while the user types; a take or a stream holds it. */
  onScanPress?: () => void;
  /** A file is being picked, a send is on its way or a reply streams: the scanner waits, as the + does. */
  scanDisabled?: boolean;
};

/** The accent Stop in Send's place: a reply streaming, or a send's file uploading. */
function StopButton({ s, onPress, label, testID }: Pick<Props, "s"> & { onPress: () => void; label: string; testID?: string }) {
  const theme = useTheme();
  return (
    <Pressable style={s.sendBtn} onPress={onPress} hitSlop={TRAILING_SLOP} accessibilityRole="button" accessibilityLabel={label} testID={testID}>
      <Icon name="stop" size={IconSize.xxs} color={theme.onPrimary} />
    </Pressable>
  );
}

/**
 * The scanner (icon only, the owner, 2026-12-23; held during a take or a stream), then Stop while
 * a reply streams, otherwise the mic with nothing typed and Send once there is something to send.
 * During a take Send stands where it always does, in the stop's old place: it ends the take and
 * sends, busy while the take's words land.
 */
export function ComposerSendControls({
  s,
  streaming,
  onStop,
  onSend,
  showSend,
  askMath = false,
  sendBusy,
  isOffline,
  quotaBlocked = false,
  tooLong = false,
  attachBusy,
  showMic,
  voiceRecording,
  voiceTranscribing,
  voiceSending = false,
  onVoicePress,
  onSendVoice,
  onScanPress,
  scanDisabled = false,
}: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const upload = useSendUpload();
  const voiceActive = voiceRecording || voiceTranscribing;
  // The scanner first, in every state but a take: typing swaps the mic for Send, a stream or an
  // upload puts Stop there, and the scanner never moves under a finger (nor the row's width).
  const scan = onScanPress ? (
    <IconButton
      name="scanner"
      size={IconSize.md}
      color={theme.text}
      onPress={onScanPress}
      // Held through a take too: the row keeps one width, so the draft never reflows.
      disabled={scanDisabled || voiceActive}
      accessibilityLabel={t("chat.attach_solve_math_camera")}
      // The row's size, no fill: IconButton keeps the 44 pt target through its hit slop.
      well={COMPOSER_CONTROL_SIZE}
      wellColor="transparent"
      testID="composer-scan"
    />
  ) : null;
  // A file on its way: Cancel stops it and gives the draft back.
  const stop = sendBusy && upload
    ? <StopButton s={s} onPress={upload.cancel} label={t("chat.cancel_upload")} testID="composer-cancel-upload" />
    : streaming ? <StopButton s={s} onPress={onStop} label={t("chat.stop_a11y")} /> : null;
  if (stop) return <View style={s.sendBtnSlot}>{scan}{stop}</View>;
  // Busy only for a Send: a take the time limit ended lands unsent, its Send just waits.
  const busy = sendBusy || voiceSending;
  const held = isOffline || quotaBlocked || tooLong;
  // Offline, Send looks dimmed but still takes the tap: the words leave the composer and wait in
  // the thread with the offline card (`useOfflineRetry`), or, with a file or another message
  // already waiting, stay in the draft and the card says why. A take's Send always ends it.
  const sendDisabled = busy || voiceTranscribing || (!voiceRecording && (attachBusy || quotaBlocked || tooLong));
  const ask = askMath && !voiceActive;
  const label = t(ask ? "chat.math_converter_ask" : "chat.send_a11y");
  return (
    <View style={s.sendBtnSlot}>
      {scan}
      {/* One of the mic and Send: a busy Send after the draft cleared takes the mic's place. */}
      {showMic && onVoicePress && !(showSend || busy) ? (
        <VoiceMicButton
          size={COMPOSER_CONTROL_SIZE}
          disabled={attachBusy || sendBusy}
          dimmed={isOffline}
          onPress={onVoicePress}
          hitSlop={TRAILING_SLOP}
        />
      ) : null}
      {showSend || busy ? (
        <Pressable
          style={[s.sendBtn, ask && [mathAsk.button, { backgroundColor: theme.surfaceAlt }], (sendDisabled || held) && s.sendBtnDisabled]}
          onPress={voiceActive ? onSendVoice : onSend}
          disabled={sendDisabled}
          hitSlop={TRAILING_SLOP}
          accessibilityRole="button"
          accessibilityLabel={sendBusy ? t("chat.sending") : label}
          // The day's limit on any plan: Free's words offered an upgrade to a Pro at its own stop.
          accessibilityHint={isOffline ? t("chat.offline_body") : quotaBlocked ? t("chat.quota_exceeded_pro") : undefined}
          accessibilityState={{ disabled: sendDisabled, busy }}
          testID="composer-send"
        >
          {busy ? (
            <ActivityIndicator size="small" color={theme.textTertiary} />
          ) : ask ? (
            <Text style={[mathAsk.label, { color: held ? theme.textTertiary : theme.text }]}>{label}</Text>
          ) : (
            <Icon
              name="arrow-up"
              size={IconSize.sm}
              color={held ? theme.textTertiary : theme.onPrimary}
            />
          )}
        </Pressable>
      ) : null}
    </View>
  );
}

/** Send's, Stop's and the mic's slop: none toward the scanner on their left, so a tap on its
 * edge is never theirs; 36 pt plus 8 still makes a 44 pt target. */
const TRAILING_SLOP = { top: 8, bottom: 8, left: 0, right: 8 };

const mathAsk = StyleSheet.create({
  button: { width: undefined, minWidth: COMPOSER_CONTROL_SIZE, paddingHorizontal: Space.md },
  label: { ...Type.compact, ...Weight.bold },
});
