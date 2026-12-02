import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { StyleSheet, Text, View } from "react-native";
import { Pressable } from "react-native-gesture-handler";
import Animated, {
  cancelAnimation,
  type SharedValue,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withTiming,
} from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import {
  pauseReadAloud,
  readAloudElapsedMs,
  readAloudSession,
  resumeReadAloud,
  stopReadAloud,
  type ReadAloud,
} from "@/features/speech/model/readAloudSession";
import { tap } from "@/lib/haptics";
import { Layer } from "@/lib/theme/layer";
import { Motion, useReduceMotion } from "@/lib/theme/motion";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { useBottomLiftStyle } from "@/ui/hooks/useBottomLiftStyle";
import { GlassSurface } from "@/ui/surface/GlassSurface";

/** The player's height, so what floats over the composer (the scroll button) sits above it. */
export const READ_ALOUD_PLAYER_HEIGHT = 40;
/** Pause and Stop: the pill's height square, a touch target grown by its slop. */
const BUTTON = READ_ALOUD_PLAYER_HEIGHT;
const BUTTON_SLOP = (Space.minTouch - BUTTON) / 2;

/** A reply is being read aloud: the player shows over the composer. */
export function useReadAloudShowing(): boolean {
  return useSyncExternalStore(readAloudSession.subscribe, () => readAloudSession.get() !== null);
}

type Props = {
  visible: boolean;
  bottomOffset: number;
  /** Rides the keyboard with the composer, frame by frame. */
  lift?: SharedValue<number>;
};

/**
 * The small glass pill over the composer while a reply is read aloud: "Preparing voice…",
 * softly pulsing, until the first sound; then pause and resume, the time heard (and the whole
 * length once known), Stop, and how far it has got as a line along its foot. Not the reply's
 * words: they are on the screen above it. Only the pill takes touches; beside it the chat
 * scrolls and taps as usual, and a slider or a graph under the pill never sees its touches.
 */
export function ReadAloudPlayer({ visible, bottomOffset, lift }: Props) {
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeS(C), [C]);
  const session = useSyncExternalStore(readAloudSession.subscribe, readAloudSession.get);
  const liftStyle = useBottomLiftStyle(lift);
  const now = useTicking(session?.playingSince != null);

  if (!visible || !session) return null;

  const paused = session.phase === "paused";
  const elapsedMs = readAloudElapsedMs(session, now);
  // Before the first sound there is no time worth showing: say what is happening instead.
  const preparing = session.phase === "preparing" && elapsedMs === 0;
  const title = playerTitle(session, t);
  const time = playerTime(elapsedMs, session.totalMs);

  return (
    <Animated.View
      style={[s.slot, { bottom: bottomOffset }, lift ? liftStyle : null]}
      pointerEvents="box-none"
      testID="read-aloud-player"
    >
      <GlassSurface style={s.pill}>
        {/* Not one accessible element: VoiceOver must reach Pause and Stop inside it. */}
        <Pressable style={s.row} accessible={false}>
          {session.canPause ? (
            <Pressable
              style={s.button}
              hitSlop={BUTTON_SLOP}
              onPress={() => {
                tap();
                if (paused) resumeReadAloud();
                else pauseReadAloud();
              }}
              accessibilityRole="button"
              accessibilityLabel={t(paused ? "chat.read_aloud_resume" : "chat.read_aloud_pause")}
              testID="read-aloud-player-toggle"
            >
              <Icon name={paused ? "play" : "pause"} filled size={IconSize.sm} color={C.text} />
            </Pressable>
          ) : (
            // Holds the place, so the time stays centred and the pill keeps its width.
            <View style={s.button} />
          )}
          <PlayerLabel
            text={preparing ? title : time}
            pulsing={preparing}
            accessibilityLabel={preparing ? title : `${title}, ${time}`}
            s={s}
          />
          <Pressable
            style={s.button}
            hitSlop={BUTTON_SLOP}
            onPress={() => {
              tap();
              stopReadAloud();
            }}
            accessibilityRole="button"
            accessibilityLabel={t("chat.read_aloud_stop")}
            testID="read-aloud-player-stop"
          >
            <Icon name="close" size={IconSize.sm} color={C.textSecondary} />
          </Pressable>
        </Pressable>
        {session.progress !== null ? (
          <View style={s.track} pointerEvents="none" importantForAccessibility="no-hide-descendants">
            <View style={[s.fill, { width: `${Math.round(session.progress * 100)}%` }]} />
          </View>
        ) : null}
      </GlassSurface>
    </Animated.View>
  );
}

/** The time, or "Preparing voice…" breathing slowly (still, with Reduce Motion on). */
function PlayerLabel({ text, pulsing, accessibilityLabel, s }: {
  text: string;
  pulsing: boolean;
  accessibilityLabel: string;
  s: Styles;
}) {
  const reduceMotion = useReduceMotion();
  const opacity = useSharedValue(1);
  useEffect(() => {
    cancelAnimation(opacity);
    if (!pulsing || reduceMotion) {
      opacity.value = 1;
      return;
    }
    opacity.value = withRepeat(withTiming(0.45, { duration: 800, easing: Motion.easing.inOut }), -1, true);
  }, [opacity, pulsing, reduceMotion]);
  const pulse = useAnimatedStyle(() => ({ opacity: opacity.value }));
  return (
    <Animated.View style={[s.labelSlot, pulse]}>
      <Text
        style={[s.label, pulsing ? s.labelPreparing : null]}
        numberOfLines={1}
        accessible
        accessibilityLabel={accessibilityLabel}
        testID="read-aloud-player-time"
      >
        {text}
      </Text>
    </Animated.View>
  );
}

/** Now, again every half second while the phone's voice is timed by the clock. */
function useTicking(ticking: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!ticking) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [ticking]);
  return now;
}

/** "0:04", or "0:04 / 0:12" once the whole length is known. */
function playerTime(elapsedMs: number, totalMs: number | null): string {
  const clock = (ms: number) => {
    const seconds = Math.max(0, Math.floor(ms / 1000));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  };
  return totalMs === null ? clock(elapsedMs) : `${clock(elapsedMs)} / ${clock(totalMs)}`;
}

function playerTitle(session: ReadAloud, t: (key: string) => string): string {
  if (session.phase === "preparing") return t("chat.read_aloud_preparing");
  if (session.phase === "paused") return t("chat.read_aloud_paused");
  return t("chat.read_aloud_playing");
}

type Styles = ReturnType<typeof makeS>;

const makeS = (C: Theme) =>
  StyleSheet.create({
    slot: {
      position: "absolute",
      left: Space.md,
      right: Space.md,
      height: READ_ALOUD_PLAYER_HEIGHT,
      alignItems: "center",
      zIndex: Layer.header - 5,
    },
    pill: {
      height: READ_ALOUD_PLAYER_HEIGHT,
      // Wide enough for "Preparing voice…" and the time alike: the pill keeps its size as it starts.
      minWidth: 208,
      maxWidth: "100%",
      borderRadius: Radius.full,
    },
    row: {
      flex: 1,
      flexDirection: "row",
      alignItems: "center",
    },
    button: {
      width: BUTTON,
      height: BUTTON,
      alignItems: "center",
      justifyContent: "center",
    },
    // Digits of one width, so the time does not jiggle as it counts.
    labelSlot: { flexGrow: 1, flexShrink: 1 },
    label: {
      ...Type.compact,
      ...Weight.semibold,
      paddingHorizontal: Space.xs,
      textAlign: "center",
      color: C.text,
      fontVariant: ["tabular-nums"],
    },
    labelPreparing: {
      ...Weight.medium,
      color: C.textSecondary,
    },
    // Inside the pill's round ends, so it needs no clipping (the shadow stays).
    track: {
      position: "absolute",
      left: READ_ALOUD_PLAYER_HEIGHT / 2,
      right: READ_ALOUD_PLAYER_HEIGHT / 2,
      bottom: 3,
      height: 2,
      borderRadius: 1,
      backgroundColor: C.border,
      overflow: "hidden",
    },
    fill: {
      height: 2,
      backgroundColor: C.primary,
    },
  });
