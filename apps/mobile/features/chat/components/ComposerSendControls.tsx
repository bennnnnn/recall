import { ActivityIndicator, Pressable, View } from "react-native";
import { useTranslation } from "react-i18next";

import type { makeChatComposerStyles } from "@/features/chat/components/chatComposerStyles";
import { useSendUpload } from "@/features/chat/hooks/useSendUpload";
import { COMPOSER_CONTROL_SIZE } from "@/features/chat/model/composerLogic";
import { LiveTalkButton } from "@/features/speech/components/LiveTalkButton";
import { VoiceMicButton } from "@/features/speech/components/VoiceMicButton";
import { useTheme } from "@/lib/theme/colors";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  s: ReturnType<typeof makeChatComposerStyles>;
  streaming: boolean;
  onStop: () => void;
  onSend: () => void;
  showSend: boolean;
  sendBusy: boolean;
  isOffline: boolean;
  /** The day's limit is reached (any plan by a refusal, Free by its count). */
  quotaBlocked?: boolean;
  /** The draft is longer than a message may be: Send waits (the composer's note says why). */
  tooLong?: boolean;
  /** A picked file is still being prepared: send, the mic and live talk wait for it. */
  attachBusy: boolean;
  showMic: boolean;
  voiceRecording: boolean;
  voiceTranscribing: boolean;
  onVoicePress?: () => void;
  /** Send during a take: ends it and sends once its words land (the composer's own Send). */
  onSendVoice?: () => void;
  onLiveTalkPress?: () => void;
};

/**
 * Stop while a reply streams; otherwise mic, live talk or send, whichever the draft calls for.
 * During a take Send stands where it always does, in the stop's old place: it ends the take and
 * sends, busy while the take's words land.
 */
export function ComposerSendControls({
  s,
  streaming,
  onStop,
  onSend,
  showSend,
  sendBusy,
  isOffline,
  quotaBlocked = false,
  tooLong = false,
  attachBusy,
  showMic,
  voiceRecording,
  voiceTranscribing,
  onVoicePress,
  onSendVoice,
  onLiveTalkPress,
}: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const upload = useSendUpload();
  if (sendBusy && upload) {
    // A file on its way: Cancel stops it and gives the draft back.
    return (
      <View style={s.sendBtnSlot}>
        <Pressable
          style={s.sendBtn}
          onPress={upload.cancel}
          hitSlop={6}
          accessibilityRole="button"
          accessibilityLabel={t("chat.cancel_upload")}
          testID="composer-cancel-upload"
        >
          <Icon name="stop" size={IconSize.xxs} color={theme.onPrimary} />
        </Pressable>
      </View>
    );
  }
  if (streaming) {
    return (
      <View style={s.sendBtnSlot}>
        <Pressable
          style={s.sendBtn}
          onPress={onStop}
          hitSlop={6}
          accessibilityRole="button"
          accessibilityLabel={t("chat.stop_a11y")}
        >
          <Icon name="stop" size={IconSize.xxs} color={theme.onPrimary} />
        </Pressable>
      </View>
    );
  }
  const voiceActive = voiceRecording || voiceTranscribing;
  const busy = sendBusy || voiceTranscribing;
  const held = isOffline || quotaBlocked || tooLong;
  // Offline, Send looks dimmed but still takes the tap: the send says why, with Retry. A take's
  // Send always ends it: when the send cannot go, the words stay in the draft and it says why.
  const sendDisabled = busy || (!voiceRecording && (attachBusy || quotaBlocked || tooLong));
  return (
    <View style={s.sendBtnSlot}>
      {showMic && onVoicePress ? (
        <VoiceMicButton
          size={COMPOSER_CONTROL_SIZE}
          disabled={attachBusy || sendBusy}
          dimmed={isOffline}
          onPress={onVoicePress}
        />
      ) : null}
      {onLiveTalkPress && !voiceActive && !showSend && !sendBusy ? (
        <LiveTalkButton size={COMPOSER_CONTROL_SIZE} disabled={attachBusy} dimmed={isOffline} onPress={onLiveTalkPress} />
      ) : null}
      {showSend || busy ? (
        <Pressable
          style={[s.sendBtn, (sendDisabled || held) && s.sendBtnDisabled]}
          onPress={voiceActive ? onSendVoice : onSend}
          disabled={sendDisabled}
          hitSlop={6}
          accessibilityRole="button"
          accessibilityLabel={sendBusy ? t("chat.sending") : t("chat.send_a11y")}
          // The day's limit on any plan: Free's words offered an upgrade to a Pro at its own stop.
          accessibilityHint={isOffline ? t("chat.offline_body") : quotaBlocked ? t("chat.quota_exceeded_pro") : undefined}
          accessibilityState={{ disabled: sendDisabled, busy }}
          testID="composer-send"
        >
          {busy ? (
            <ActivityIndicator size="small" color={theme.textTertiary} />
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
