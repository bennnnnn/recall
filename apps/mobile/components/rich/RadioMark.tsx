import { useMemo } from "react";
import { StyleSheet, View } from "react-native";

import { type Theme, useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";

/** The round mark before a card's choice: a ring, filled with the accent once picked. */
export function RadioMark({ picked }: { picked: boolean }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  return <View style={[s.ring, picked && s.picked]}>{picked ? <View style={s.dot} /> : null}</View>;
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    ring: {
      width: 22,
      height: 22,
      borderRadius: Radius.full,
      borderWidth: 1.5,
      borderColor: t.textSecondary,
      alignItems: "center",
      justifyContent: "center",
    },
    // The accent, beside the card's button, not black.
    picked: { borderColor: t.primary, backgroundColor: t.primary },
    dot: { width: 8, height: 8, borderRadius: Radius.full, backgroundColor: t.onPrimary },
  });
}
