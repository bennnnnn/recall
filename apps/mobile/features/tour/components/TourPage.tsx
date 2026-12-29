import { type ComponentType, useMemo, useState } from "react";
import { type LayoutChangeEvent, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useTranslation } from "react-i18next";

import { AskScene, CalculatorScene, ScanScene } from "@/features/tour/components/scenes";
import type { SceneProps } from "@/features/tour/components/stage";
import { useAppActive } from "@/hooks/useAppActive";
import { useScreenReader } from "@/hooks/useScreenReader";
import { useReduceMotionSetting } from "@/lib/theme/motion";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { DYNAMIC_TYPE_MAX, Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";

const SCENES: readonly { key: string; Scene: ComponentType<SceneProps> }[] = [
  { key: "scan", Scene: ScanScene },
  { key: "calculator", Scene: CalculatorScene },
  { key: "ask", Scene: AskScene },
];

/**
 * The first tour: what to tap, shown by the app doing it. A page the size of the phone plays each
 * scene, scaled into the room between the words and the buttons. It goes on by itself; Next goes
 * on sooner, Skip ends it. Reduce Motion and a screen reader get each scene's end, and Next.
 */
export function TourPage({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const insets = useSafeAreaInsets();
  const [index, setIndex] = useState(0);
  const last = index === SCENES.length - 1;
  const { key, Scene } = SCENES[index]!;
  const active = useAppActive();
  const reduceMotion = useReduceMotionSetting();
  const screenReader = useScreenReader();
  // Neither setting read yet: the scene waits rather than move first.
  const playing = active && reduceMotion !== null && screenReader !== null;
  const next = () => setIndex(index + 1);
  return (
    <View style={[s.page, { paddingTop: insets.top + Space.xs, paddingBottom: Math.max(insets.bottom, Space.md) }]} testID="first-tour">
      <View style={s.words}>
        <Text style={s.title} accessibilityRole="header" maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}>
          {t(`tour.${key}_title`)}
        </Text>
        <Text style={s.body} maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}>
          {t(`tour.${key}_body`)}
        </Text>
      </View>
      <TourStage>
        {(stage) => (
          <Scene
            key={key}
            stage={stage}
            playing={playing}
            instant={reduceMotion === true || screenReader === true}
            onDone={last ? () => {} : next}
          />
        )}
      </TourStage>
      <View style={s.actions}>
        {last ? null : <Button title={t("tour.skip")} variant="ghost" onPress={onClose} style={s.action} />}
        <Button title={t(last ? "tour.start" : "tour.next")} onPress={last ? onClose : next} style={s.action} />
      </View>
    </View>
  );
}

/** A page the phone's size, drawn at the size that fits here. A picture of the app: nothing in it takes a tap. */
function TourStage({ children }: { children: (stage: SceneProps["stage"]) => React.ReactNode }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [room, setRoom] = useState<{ width: number; height: number } | null>(null);
  const stage = useMemo(() => ({ width, height: height - insets.top, insets: { ...insets, top: 0 } }), [height, insets, width]);
  const onLayout = (event: LayoutChangeEvent) => {
    const { width: w, height: h } = event.nativeEvent.layout;
    setRoom((now) => (now?.width === w && now.height === h ? now : { width: w, height: h }));
  };
  const scale = room ? Math.min(room.width / stage.width, room.height / stage.height) : 0;
  return (
    <View style={s.room} onLayout={onLayout} pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {room ? (
        <View style={[s.frame, { width: stage.width * scale, height: stage.height * scale }]}>
          <View style={[s.stage, { width: stage.width, height: stage.height, transform: [{ scale }] }]}>{children(stage)}</View>
        </View>
      ) : null}
    </View>
  );
}

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    page: { flex: 1, backgroundColor: theme.surfaceAlt, paddingHorizontal: Space.md, gap: Space.md },
    words: { alignItems: "center", gap: Space.xxs, paddingTop: Space.xs },
    title: { ...Type.title, ...Weight.bold, color: theme.text, textAlign: "center" },
    body: { ...Type.body, color: theme.textSecondary, textAlign: "center" },
    room: { flex: 1, alignItems: "center", justifyContent: "center" },
    frame: {
      borderRadius: Radius.xl,
      overflow: "hidden",
      backgroundColor: theme.bg,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.borderStrong,
    },
    stage: { position: "absolute", left: 0, top: 0, transformOrigin: "top left", backgroundColor: theme.bg },
    actions: { flexDirection: "row", gap: Space.sm },
    action: { flex: 1 },
  });
