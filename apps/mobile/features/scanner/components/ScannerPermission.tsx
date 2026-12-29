import { useMemo } from "react";
import { Linking, Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { cameraPermissionNeedsSettings, type CameraPermissionSnapshot } from "@/lib/cameraPermission";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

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
  const allow = settings ? t("common.open_settings") : t("chat.math_scan_allow_camera");

  return (
    <View style={s.center}>
      <Text style={s.text}>{t("chat.math_scan_permission")}</Text>
      <Pressable
        style={s.primary}
        testID="math-scanner-permission"
        accessibilityRole="button"
        accessibilityLabel={allow}
        onPress={() => {
          if (settings) {
            void Linking.openSettings();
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
