import { ScrollView, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import {
  cameraUnavailableKey,
  type CameraUnavailableReason,
} from "@/features/scanner/model/cameraStatus";
import { isExpoGo, isPhysicalDevice } from "@/lib/expoRuntime";
import { Space } from "@/lib/theme/space";
import { darkTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  reason: CameraUnavailableReason;
  busy: boolean;
  onTakePhoto: () => void;
};

export function ScannerCameraUnavailable({ reason, busy, onTakePhoto }: Props) {
  const { t } = useTranslation();
  // Expo Go lacks the live text reader. Only offer the system camera on a real device.
  const canTakePhoto = reason === "missing" && isExpoGo() && isPhysicalDevice() === true;

  return (
    <ScrollView
      contentContainerStyle={s.center}
      testID={`math-scanner-camera-unavailable-${reason}`}
      bounces={false}
    >
      <Icon name="camera" size={IconSize.lg} color={darkTheme.onMedia} />
      <View style={s.message} accessible accessibilityRole="alert" accessibilityLiveRegion="polite">
        <Text style={s.title}>
          {t(canTakePhoto ? "chat.math_scan_live_off" : "chat.math_scan_camera_title")}
        </Text>
        <Text style={s.detail}>
          {t(canTakePhoto ? "chat.math_scan_system_hint" : cameraUnavailableKey(reason))}
        </Text>
      </View>
      {canTakePhoto ? (
        <Button
          title={t("chat.math_scan_take_photo")}
          onPress={onTakePhoto}
          disabled={busy}
          testID="math-scanner-take-photo"
        />
      ) : null}
    </ScrollView>
  );
}

const s = StyleSheet.create({
  center: {
    flexGrow: 1,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: Space.lg,
    paddingVertical: Space.md,
    gap: Space.md,
  },
  message: { gap: Space.xs },
  title: { ...Type.title, ...Weight.bold, color: darkTheme.onMedia, textAlign: "center" },
  detail: { ...Type.secondary, color: darkTheme.textSecondary, textAlign: "center" },
});
