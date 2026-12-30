import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { AccessibilityInfo, Keyboard, Pressable, StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withTiming,
} from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import { useDrawerOpen } from "@/contexts/DrawerContext";
import { LiveTalkCallControls } from "@/features/speech/components/LiveTalkCallControls";
import { LiveTalkOrb } from "@/features/speech/components/LiveTalkOrb";
import {
  liveTalkOrbA11yHintKey,
  liveTalkOrbA11yKey,
  liveTalkPhaseA11yKey,
  type LiveTalkPhase,
} from "@/features/speech/model/liveTalkLogic";
import { Motion, useReduceMotion } from "@/lib/theme/motion";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";

const EXIT_MS = 240;
/** The composer's own air above its bottom pad, so the pair sits where its row did. */
const CONTROLS_LIFT = Space.xs;

/** The call as the overlay reads it (useLiveTalk's state and actions). */
type LiveTalkCall = {
  phase: LiveTalkPhase;
  voicePlaying: boolean;
  muted: boolean;
  toggle: () => void | Promise<void>;
  toggleMute: () => void;
  close: () => void;
};

type Props = {
  visible: boolean;
  call: LiveTalkCall;
  /** Leave this strip open so ChatHeader (hamburger / ⋮) stays tappable; the drawer hides the header. */
  headerInset: number;
  /** The composer's resting bottom pad (home indicator or minimum). */
  bottomInset: number;
};

/**
 * The live talk screen, from connecting to hang-up: the face, and mute and end where
 * the composer row was. The composer is not drawn during a call, so nothing on screen
 * but end (✕) can end it. The screen shows at once and fades out; it never slides or scales.
 */
export function LiveTalkOverlay({ visible, call, headerInset, bottomInset }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const reduceMotion = useReduceMotion();
  const drawerOpen = useDrawerOpen();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { phase } = call;
  const orbLabel = t(liveTalkOrbA11yKey(phase));
  const orbHint = liveTalkOrbA11yHintKey(phase);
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

  const orb = (
    <LiveTalkOrb theme={theme} phase={phase} speaking={call.voicePlaying} reduceMotion={reduceMotion} />
  );

  const screen = (
    <>
      <View style={s.body}>
        {/* Listening, a tap sends what was said; thinking or speaking, it interrupts. */}
        <Pressable
          onPress={() => void call.toggle()}
          accessibilityRole="button"
          accessibilityLabel={orbLabel}
          accessibilityHint={orbHint ? t(orbHint) : undefined}
          testID="live-talk-orb"
        >
          {orb}
        </Pressable>
      </View>
      {drawerOpen ? null : (
        <View style={[s.controls, { paddingBottom: bottomInset + CONTROLS_LIFT }]}>
          <LiveTalkCallControls muted={call.muted} onMutePress={call.toggleMute} onClose={call.close} />
        </View>
      )}
    </>
  );
  const place = [s.overlay, { top: drawerOpen ? 0 : headerInset }];
  // An open call's screen is a plain view: shown by a fade in, a fade that never ran on the
  // phone left the call going behind an invisible face (owner, 2026-12-29).
  if (visible) return <View key="open" style={place} testID="live-talk-overlay">{screen}</View>;
  return <LeavingScreen key="leaving" style={place} onGone={gone}>{screen}</LeavingScreen>;
}

/** The closed call's screen, fading out over the chat. */
function LeavingScreen({ style, onGone, children }: { style: StyleProp<ViewStyle>; onGone: () => void; children: ReactNode }) {
  const opacity = useSharedValue(1);
  useEffect(() => {
    opacity.value = withTiming(0, { duration: EXIT_MS, easing: Motion.easing.in });
    const timer = setTimeout(onGone, EXIT_MS);
    return () => clearTimeout(timer);
  }, [opacity, onGone]);
  const fading = useAnimatedStyle(() => ({ opacity: opacity.value }));
  return (
    <Animated.View style={[style, fading]} testID="live-talk-overlay" pointerEvents="none">{children}</Animated.View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    overlay: {
      position: "absolute",
      left: 0,
      right: 0,
      bottom: 0,
      zIndex: 120,
      backgroundColor: theme.bg,
    },
    body: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
    },
    controls: {
      paddingTop: Space.xs,
      alignItems: "center",
    },
  });
}
