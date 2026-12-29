import { useMemo } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { cameraPermissionNeedsSettings, type CameraPermissionSnapshot } from "@/lib/cameraPermission";
import { openPhoneSettings } from "@/lib/permissionOff";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { darkTheme, type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

/** The scanner is black in both themes: the light theme's red cannot be read on it. */
const DANGER_ON_BLACK = darkTheme.danger;

type Props = {
  permission: CameraPermissionSnapshot | null;
  requestPermission: () => void;
};

/** Without the camera: one button, allow it (or open Settings). The scanner's own library
 * button reads an image once the camera is on; this screen offers nothing else (the owner,
 * 2026-12-14). */
export function ScannerPermission({ permission, requestPermission }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const settings = cameraPermissionNeedsSettings(permission);
  // The user said no: said in red, with the way to allow it under it.
  const declined = settings || permission?.status === "denied";
  const allow = settings ? t("common.open_settings") : t("chat.math_scan_allow_camera");

  return (
    <View style={s.center}>
      {declined ? <Text style={s.off} accessibilityLiveRegion="polite">{t("permissions.camera_off")}</Text> : null}
      <Text style={s.text}>{t("chat.math_scan_permission")}</Text>
      <Pressable
        style={s.primary}
        testID="math-scanner-permission"
        accessibilityRole="button"
        accessibilityLabel={allow}
        onPress={() => {
          if (settings) {
            void openPhoneSettings();
            return;
          }
          requestPermission();
        }}
      >
        <Text style={s.primaryText}>{allow}</Text>
      </Pressable>
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    center: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      paddingHorizontal: Space.xl,
      gap: Space.md,
    },
    off: { ...Type.label, ...Weight.bold, color: DANGER_ON_BLACK, textAlign: "center" },
    text: {
      ...Type.body,
      color: theme.onMedia,
      textAlign: "center",
    },
    primary: {
      backgroundColor: theme.primary,
      paddingHorizontal: Space.gutter,
      paddingVertical: Space.sm,
      borderRadius: Radius.md,
      minHeight: Space.minTouch,
      justifyContent: "center",
    },
    primaryText: {
      ...Type.label,
      color: theme.onPrimary,
      ...Weight.bold,
    },
  });
}
