import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { AccessibilityInfo, Keyboard, Pressable, StyleSheet, useWindowDimensions, View } from "react-native";
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withTiming,
} from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useTranslation } from "react-i18next";

import { LiveTalkCallControls } from "@/features/speech/components/LiveTalkCallControls";
import { LiveTalkOrb } from "@/features/speech/components/LiveTalkOrb";
import { LIVE_TALK_BAR_HEIGHT } from "@/features/speech/model/liveTalkBar";
import {
  liveTalkOrbA11yKey,
  liveTalkPhaseA11yKey,
  type LiveTalkPhase,
} from "@/features/speech/model/liveTalkLogic";
import { Motion, useReduceMotion } from "@/lib/theme/motion";
import { Theme, useTheme } from "@/lib/theme/colors";

const EXIT_MS = 240;
/** The face's way between the middle of the screen and the row at the bottom. */
const DOCK_MS = 320;
/** The face at the bottom, of its full size: as tall as the buttons beside it. */
const DOCKED_SCALE = 0.42;
/** What a tap on the face takes: the face and a little around it, clear of the buttons beside it. */
const FACE_TAP = 144;

/** The call as the overlay reads it (useLiveTalk's state and actions). */
type LiveTalkCall = {
  phase: LiveTalkPhase;
  voicePlaying: boolean;
  muted: boolean;
  /** The face is at the bottom, and the chat shows above it. */
  docked: boolean;
  toggleDocked: () => void;
  stop: () => void;
  toggleMute: () => void;
  close: () => void;
};

type Props = {
  visible: boolean;
  call: LiveTalkCall;
  /** The composer's resting bottom pad (home indicator or minimum). */
  bottomInset: number;
};

/**
 * The live talk screen, from connecting to hang-up: the whole screen, the chat's header
 * included, with the face in the middle and mute and end at the bottom. A tap on the face takes
 * it down between those two and shows the chat as it is said; another takes it back (owner,
 * 2026-12-29). Only end (✕) ends the call. The screen shows at once and fades out.
 */
export function LiveTalkOverlay({ visible, call, bottomInset }: Props) {
  const { t } = useTranslation();
  const reduceMotion = useReduceMotion();
  const { phase } = call;
  /** Closed, and still fading out. */
  const [leaving, setLeaving] = useState(false);
  const [wasVisible, setWasVisible] = useState(visible);
  if (wasVisible !== visible) {
    setWasVisible(visible);
    setLeaving(!visible && !reduceMotion);
  }

  const gone = useCallback(() => setLeaving(false), []);

  // The orb has no on-screen Listening or Speaking copy; a screen reader is
  // told each change instead, so a blind user knows when to talk.
  useEffect(() => {
    const key = visible ? liveTalkPhaseA11yKey(phase) : null;
    if (key) AccessibilityInfo.announceForAccessibility(t(key));
  }, [phase, t, visible]);

  useEffect(() => {
    // The composer steps aside for the call; its keyboard goes with it.
    if (visible) Keyboard.dismiss();
  }, [visible]);

  if (!visible && !leaving) return null;

  const screen = <CallScreen call={call} bottomInset={bottomInset} reduceMotion={reduceMotion} />;
  // An open call's screen is a plain view: shown by a fade in, a fade that never ran on the
  // phone left the call going behind an invisible face (owner, 2026-12-29).
  if (visible) return <View key="open" style={place.overlay} testID="live-talk-overlay" pointerEvents="box-none">{screen}</View>;
  return <LeavingScreen key="leaving" onGone={gone}>{screen}</LeavingScreen>;
}

function CallScreen({ call, bottomInset, reduceMotion }: { call: LiveTalkCall; bottomInset: number; reduceMotion: boolean }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const { top } = useSafeAreaInsets();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { phase, docked } = call;
  const barHeight = LIVE_TALK_BAR_HEIGHT + bottomInset;
  // The window's height until the screen is measured: the fading screen of a call hung up from the
  // chat view mounts afresh, and its face must start at the bottom.
  const [height, setHeight] = useState(useWindowDimensions().height);
  const dock = useSharedValue(docked ? 1 : 0);
  useEffect(() => {
    const to = docked ? 1 : 0;
    dock.value = reduceMotion ? to : withTiming(to, { duration: DOCK_MS, easing: Motion.easing.inOut });
  }, [dock, docked, reduceMotion]);
  // From the middle of the space above the bar to the middle of the bar's row.
  const way = Math.max(0, (height - barHeight) / 2 + LIVE_TALK_BAR_HEIGHT / 2);
  const facePlace = useAnimatedStyle(() => ({
    transform: [{ translateY: dock.value * way }, { scale: 1 - dock.value * (1 - DOCKED_SCALE) }],
  }));

  return (
    <View style={s.fill} testID="live-talk-screen" pointerEvents="box-none" onLayout={(event) => setHeight(event.nativeEvent.layout.height)}>
      {/* The chat shows under the clock's strip, never through it. */}
      <View style={docked ? [s.top, { height: top }] : s.cover} testID={docked ? "live-talk-top" : "live-talk-cover"} />
      <View style={[s.bar, { paddingBottom: bottomInset }]}>
        <LiveTalkCallControls
          phase={phase}
          muted={call.muted}
          onMutePress={call.toggleMute}
          onStop={call.stop}
          onClose={call.close}
        />
      </View>
      <View style={[s.body, { paddingBottom: barHeight }]} pointerEvents="box-none">
        <Animated.View style={facePlace} testID="live-talk-face-place">
          <Pressable
            style={s.face}
            onPress={call.toggleDocked}
            accessibilityRole="button"
            accessibilityLabel={t(liveTalkOrbA11yKey(phase))}
            accessibilityHint={t(docked ? "chat.live_talk_full_screen_a11y" : "chat.live_talk_show_chat_a11y")}
            testID="live-talk-orb"
          >
            <LiveTalkOrb theme={theme} phase={phase} speaking={call.voicePlaying} reduceMotion={reduceMotion} />
          </Pressable>
        </Animated.View>
      </View>
    </View>
  );
}

/** The closed call's screen, fading out over the chat. */
function LeavingScreen({ onGone, children }: { onGone: () => void; children: ReactNode }) {
  const opacity = useSharedValue(1);
  useEffect(() => {
    opacity.value = withTiming(0, { duration: EXIT_MS, easing: Motion.easing.in });
    const timer = setTimeout(onGone, EXIT_MS);
    return () => clearTimeout(timer);
  }, [opacity, onGone]);
  const fading = useAnimatedStyle(() => ({ opacity: opacity.value }));
  return (
    <Animated.View style={[place.overlay, fading]} testID="live-talk-overlay" pointerEvents="none">{children}</Animated.View>
  );
}

const place = StyleSheet.create({ overlay: { ...StyleSheet.absoluteFill, zIndex: 120 } });

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    fill: { flex: 1 },
    cover: { ...StyleSheet.absoluteFill, backgroundColor: theme.bg },
    top: { position: "absolute", top: 0, left: 0, right: 0, backgroundColor: theme.bg },
    bar: { position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: theme.bg },
    // The whole screen, so the face stays inside it, and can be tapped, wherever it moves.
    body: { ...StyleSheet.absoluteFill, alignItems: "center", justifyContent: "center" },
    face: { width: FACE_TAP, height: FACE_TAP, alignItems: "center", justifyContent: "center" },
  });
}
