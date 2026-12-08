import { useMemo } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { STARTERS } from "@/features/home/model/homeStarters";
import { tap } from "@/lib/haptics";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { IconButton } from "@/ui/controls/IconButton";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  /** Opens the scanner; without it the scan row is left out. */
  onScan?: () => void;
  /** Puts the question in the composer. */
  onAsk: (text: string) => void;
  onHide: () => void;
};

/**
 * Three ways to begin, under the home's greeting, for someone who has never chatted (chat's
 * `firstRunStarters.ts` says when): a line that names them, with a cross that hides them for
 * good, and one row each. The rows wrap rather than cut a word, on a small phone and at large
 * text.
 */
export function HomeStarters({ onScan, onAsk, onHide }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const starters = STARTERS.filter((starter) => starter.action !== "scan" || onScan);

  return (
    <View style={s.wrap} testID="home-starters">
      <View style={s.head}>
        <Text style={s.caption}>{t("chat.home.starters_title")}</Text>
        <IconButton
          name="close"
          size={IconSize.xs}
          color={theme.textTertiary}
          onPress={onHide}
          accessibilityLabel={t("chat.home.starters_hide")}
          style={s.hide}
          testID="home-starters-hide"
        />
      </View>
      {starters.map((starter) => {
        const label = t(starter.labelKey);
        return (
          <Pressable
            key={starter.key}
            style={({ pressed }) => [s.row, pressed && s.pressed]}
            onPress={() => {
              tap();
              if (starter.action === "scan") onScan?.();
              else onAsk(label);
            }}
            accessibilityRole="button"
            testID={`home-starter-${starter.key}`}
          >
            <Icon name={starter.icon} size={IconSize.sm} color={theme.primary} />
            <Text style={s.label}>{label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    wrap: { gap: Space.xs, marginTop: Space.xs },
    head: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
    // The cross keeps its 44 pt target without making the line taller, its mark at the rows' edge.
    hide: { marginVertical: -Space.sm, marginRight: -Space.sm },
    caption: { ...Type.secondary, color: theme.textSecondary, flexShrink: 1 },
    row: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.sm,
      minHeight: Space.minTouch,
      paddingHorizontal: Space.md,
      paddingVertical: Space.xs,
      borderRadius: Radius.lg,
      backgroundColor: theme.surface,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
    },
    pressed: { opacity: 0.85 },
    label: { ...Type.body, ...Weight.medium, color: theme.text, flex: 1 },
  });
}
