/* eslint-disable react-hooks/immutability -- Reanimated shared values change on the UI thread. */
import { useState, type ReactNode } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Gesture, GestureDetector, GestureHandlerRootView } from "react-native-gesture-handler";
import Animated, { useAnimatedStyle, useDerivedValue, useSharedValue } from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { HeaderButton } from "@/ui/controls/HeaderButton";
import { useWindowInsets } from "@/ui/hooks/useWindowInsets";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";

/** Keep the supplied axes, geometry, labels and legend together. A sampled
 * plot has no formula to evaluate outside its original window. */
export function StaticGraph({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const theme = useTheme();
  const { t } = useTranslation();
  const close = () => setOpen(false);
  const expand = () => setOpen(true);
  return (
    <View style={s.card}>
      {children}
      <Pressable
        testID="graph-expand"
        accessibilityRole="button"
        accessibilityLabel={t("rich.diagram_full_screen")}
        accessibilityHint={t("rich.graph_expand_hint")}
        style={s.expand}
        onPress={expand}
      >
        <View style={[s.badge, { backgroundColor: theme.surface }]} testID="graph-expand-cue">
          <Icon name="expand" size={IconSize.xs} color={theme.textSecondary} />
        </View>
      </Pressable>
      <FullScreenModal visible={open} onRequestClose={close}>
        {open ? <GraphPage onClose={close}>{children}</GraphPage> : null}
      </FullScreenModal>
    </View>
  );
}

const initial = { x: 0, y: 0, scale: 1 };
function useGraphGestures() {
  const view = useSharedValue(initial);
  const origin = useSharedValue(initial);
  const frame = useSharedValue({ width: 0, height: 0 });
  const size = useSharedValue({ width: 0, height: 0 });
  const fit = useDerivedValue(() => {
    if (!size.value.width || !size.value.height || !frame.value.width || !frame.value.height) return 1;
    return Math.min(frame.value.width / size.value.width, frame.value.height / size.value.height);
  });
  const move = (x: number, y: number, scale: number) => {
    "worklet";
    const dx = Math.max(0, (size.value.width * fit.value * scale - frame.value.width) / 2);
    const dy = Math.max(0, (size.value.height * fit.value * scale - frame.value.height) / 2);
    view.value = {
      x: Math.max(-dx, Math.min(x, dx)),
      y: Math.max(-dy, Math.min(y, dy)),
      scale,
    };
  };
  const pinch = Gesture.Pinch()
    .onStart(() => {
      origin.value = view.value;
    })
    .onUpdate((e) => {
      const { x, y, scale } = origin.value;
      const next = Math.max(1, Math.min(5, scale * e.scale));
      const k = 1 - next / scale;
      move(
        x + k * (e.focalX - frame.value.width / 2 - x),
        y + k * (e.focalY - frame.value.height / 2 - y),
        next,
      );
    });
  const pan = Gesture.Pan()
    .maxPointers(1)
    .onStart(() => {
      origin.value = view.value;
    })
    .onUpdate((e) => {
      const { x, y, scale } = origin.value;
      move(x + e.translationX, y + e.translationY, scale);
    });
  const toggle = Gesture.Tap()
    .numberOfTaps(2)
    .onEnd((e) => {
      if (view.value.scale > 1) view.value = initial;
      else move(frame.value.width / 2 - e.x, frame.value.height / 2 - e.y, 2);
    });
  const transform = useAnimatedStyle(() => ({
    transform: [
      { translateX: view.value.x },
      { translateY: view.value.y },
      { scale: view.value.scale * fit.value },
    ],
  }));
  return { frame, size, view, transform, gesture: Gesture.Race(pinch, pan, toggle) };
}

function GraphPage({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const insets = useWindowInsets();
  const { frame, size, view, transform, gesture } = useGraphGestures();
  return (
    <GestureHandlerRootView
      style={[
        s.page,
        {
          backgroundColor: theme.bg,
          paddingTop: insets.top,
          paddingBottom: insets.bottom,
          paddingLeft: insets.left,
          paddingRight: insets.right,
        },
      ]}
    >
      <HeaderButton
        icon="close"
        testID="graph-close"
        onPress={onClose}
        accessibilityLabel={t("common.close")}
        style={s.close}
      />
      <GestureDetector gesture={gesture}>
        <View
          style={s.stage}
          testID="static-graph-viewer"
          collapsable={false}
          onLayout={({ nativeEvent: { layout } }) => {
            frame.value = { width: layout.width, height: layout.height };
            view.value = initial;
          }}
        >
          <Animated.View
            style={transform}
            onLayout={({ nativeEvent: { layout } }) => {
              size.value = { width: layout.width, height: layout.height };
            }}
          >
            {children}
          </Animated.View>
        </View>
      </GestureDetector>
    </GestureHandlerRootView>
  );
}

const s = StyleSheet.create({
  card: { alignSelf: "center" },
  expand: { ...StyleSheet.absoluteFill, alignItems: "flex-end", justifyContent: "flex-end" },
  badge: { padding: Space.xxs, borderRadius: Space.sm },
  page: { flex: 1 },
  close: { alignSelf: "flex-end", marginHorizontal: Space.sm },
  stage: { flex: 1, alignItems: "center", justifyContent: "center", overflow: "hidden" },
});
