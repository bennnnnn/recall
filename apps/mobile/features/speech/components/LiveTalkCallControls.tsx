import { StyleSheet, View } from "react-native";
import { useTranslation } from "react-i18next";

import { IconButton } from "@/ui/controls/IconButton";
import { LIVE_TALK_BAR_HEIGHT, LIVE_TALK_BUTTON } from "@/features/speech/model/liveTalkBar";
import { liveTalkMuteA11yKey, liveTalkStopA11yKey, type LiveTalkPhase } from "@/features/speech/model/liveTalkLogic";
import { useTheme } from "@/lib/theme/colors";
import { IconSize } from "@/ui/icons/sizes";
import { Radius } from "@/lib/theme/radius";

/** Between the two buttons, where the face sits while the chat shows. */
const FACE_ROOM = 104;

type Props = {
  phase: LiveTalkPhase;
  muted: boolean;
  onMutePress: () => void;
  onStop: () => void;
  onClose: () => void;
};

/**
 * Mute and end, with room for the face between them, where the composer row sits; the composer
 * is not drawn during a call. While Raylem thinks or talks, mute is stop (owner, 2026-12-29).
 * Both are white with a grey border (owner, 2026-12-18); red mute means Raylem cannot hear you.
 * Only end (✕) ends the call.
 */
export function LiveTalkCallControls({ phase, muted, onMutePress, onStop, onClose }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const stopKey = liveTalkStopA11yKey(phase);
  const plain = { backgroundColor: theme.inputBg, borderColor: theme.borderStrong };

  return (
    <View style={styles.row} testID="live-talk-controls">
      {stopKey ? (
        <IconButton
          onPress={onStop}
          style={[styles.round, plain]}
          accessibilityLabel={t(stopKey)}
          testID="live-talk-stop"
          name="stop"
          size={IconSize.md}
          color={theme.text}
        />
      ) : (
        <IconButton
          onPress={onMutePress}
          style={[styles.round, muted ? { backgroundColor: theme.danger, borderColor: theme.danger } : plain]}
          accessibilityLabel={t(liveTalkMuteA11yKey(muted))}
          testID="live-talk-mute"
          name={muted ? "mic-off" : "mic"}
          size={IconSize.md}
          color={muted ? theme.onPrimary : theme.text}
        />
      )}
      <IconButton
        onPress={onClose}
        style={[styles.round, plain]}
        accessibilityLabel={t("chat.live_talk_close_a11y")}
        testID="live-talk-close"
        name="close"
        size={IconSize.md}
        color={theme.text}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    height: LIVE_TALK_BAR_HEIGHT,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: FACE_ROOM,
  },
  round: {
    width: LIVE_TALK_BUTTON,
    height: LIVE_TALK_BUTTON,
    borderRadius: Radius.full,
    borderWidth: 1,
    borderColor: "transparent",
    alignItems: "center",
    justifyContent: "center",
  },
});
