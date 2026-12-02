import type { ReactNode } from "react";
import { Platform, StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";
import { GlassView, isLiquidGlassAvailable } from "expo-glass-effect";

import { reportFailure } from "@/lib/sentry";
import { shadowElevated } from "@/lib/theme/shadow";
import { useTheme } from "@/lib/theme/colors";

/** Whether this phone draws Liquid Glass (iOS 26 and later); asked once. */
const LIQUID_GLASS = (() => {
  if (Platform.OS !== "ios") return false;
  try {
    return isLiquidGlassAvailable();
  } catch (error) {
    // A build without the glass module (an old client) draws the plain surface.
    reportFailure("glass_effect", error);
    return false;
  }
})();

type Props = {
  /** Its shape: size, radius, padding, layout. The look (fill, edge, shadow) is the kit's. */
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
  testID?: string;
};

/**
 * A floating piece of chrome over content (a player, a small bar): Liquid Glass where the phone
 * has it, so what scrolls under it shows through blurred; elsewhere (Android, iOS before 26) a
 * solid raised surface with a hairline edge and a soft shadow, never a see-through fill that
 * would put the words under it behind its own. It clips nothing, so its shadow shows: a child
 * that reaches the edge keeps inside the corners itself.
 */
export function GlassSurface({ style, children, testID }: Props) {
  const C = useTheme();
  if (LIQUID_GLASS) {
    return (
      <GlassView
        glassEffectStyle="regular"
        colorScheme={C.isDark ? "dark" : "light"}
        style={style}
        testID={testID}
      >
        {children}
      </GlassView>
    );
  }
  return (
    <View
      style={[
        {
          backgroundColor: C.surface,
          borderWidth: StyleSheet.hairlineWidth,
          borderColor: C.border,
          ...shadowElevated(C, "banner"),
        },
        style,
      ]}
      testID={testID}
    >
      {children}
    </View>
  );
}
