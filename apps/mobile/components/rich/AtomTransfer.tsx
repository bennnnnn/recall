import { useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import Animated, { useAnimatedStyle, type SharedValue } from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import { PlaybackButton } from "@/components/rich/PlaybackButton";
import { usePlayback } from "@/components/rich/usePlayback";
import { ATOM, atomLayout, type Transfer } from "@/lib/chemistry/atomTransfer";
import { useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";

type Path = NonNullable<ReturnType<typeof atomLayout>>["paths"][number];

function Atom({ path, progress }: { path: Path; progress: SharedValue<number> }) {
  const theme = useTheme();
  const { from, to, element } = path;
  const motion = useAnimatedStyle(() => {
    // Hold both sides long enough to count each group.
    const t = Math.max(0, Math.min(1, (progress.value - 0.2) / 0.65));
    return {
      transform: [
        { translateX: from.x + (to.x - from.x) * t },
        { translateY: from.y + (to.y - from.y) * t },
      ],
    };
  });
  return (
    <Animated.View style={[s.atom, { backgroundColor: theme.surface, borderColor: theme.primary }, motion]}>
      <Text style={[Type.caption, { color: theme.text }]} maxFontSizeMultiplier={1}>{element}</Text>
    </Animated.View>
  );
}

export function AtomTransfer({ atoms }: { atoms: Transfer[] }) {
  const [width, setWidth] = useState(0);
  const layout = useMemo(() => atomLayout(atoms, width), [atoms, width]);
  const theme = useTheme();
  const { t } = useTranslation();
  const { progress, isPlaying, play, pause, placeRef } = usePlayback({
    duration: 4800,
    animated: layout !== null,
    // Still until the student taps Play (owner, 2027-01-01): every atom in its reactant.
    autoplay: false,
    loop: false,
    resetKey: JSON.stringify(atoms),
  });
  return (
    <View ref={placeRef} collapsable={false} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
      testID="atom-transfer">
      {layout && (
        <>
          <Text style={[Type.caption, { color: theme.textSecondary }]}>{t("rich.chemistry_reactants")}</Text>
          <View style={{ height: layout.height }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
            {layout.boxes.map(({ x, y, width: w, height }, i) => (
              <View key={i} style={[s.box, { left: x, top: y, width: w, height, backgroundColor: theme.surfaceAlt }]} />
            ))}
            {layout.paths.map((path, i) => <Atom key={i} path={path} progress={progress} />)}
          </View>
          <View style={s.controls}>
            <Text style={[Type.caption, { color: theme.textSecondary }]}>{t("rich.chemistry_products")}</Text>
            <PlaybackButton
              testID="atom-transfer"
              isPlaying={isPlaying}
              onPlay={play}
              onPause={pause}
              playLabel={t("rich.chemistry_play_a11y")}
              pauseLabel={t("rich.chemistry_pause_a11y")}
            />
          </View>
        </>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  atom: {
    position: "absolute", left: 0, top: 0, width: ATOM, height: ATOM,
    borderRadius: Radius.full, borderWidth: 1, alignItems: "center", justifyContent: "center",
  },
  box: { position: "absolute", borderRadius: Radius.xs },
  controls: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: Space.xs },
});
