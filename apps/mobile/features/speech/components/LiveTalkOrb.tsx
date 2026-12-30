import { lazy, Suspense, useEffect, useMemo } from "react";
import { StyleSheet, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import Animated, { cancelAnimation, useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";

import { fluidOrbEffect } from "@/features/speech/components/fluidOrb";
import { liveTalkOrbMode, type LiveTalkPhase } from "@/features/speech/model/liveTalkLogic";
import { onLiveVoiceLevel } from "@/features/speech/model/liveVoiceLevel";
import { orbHex, orbColors } from "@/features/speech/model/orbColors";
import { useLowPower } from "@/lib/power/lowPower";
import { Motion } from "@/lib/theme/motion";
import { Theme } from "@/lib/theme/colors";

const FluidOrbCanvas = lazy(() => import("@/features/speech/components/FluidOrbCanvas"));

/** Room around the orb, so its swell while speaking never touches anything. */
const STAGE = 236;
const CORE = 128;
/** The orb's swell at the voice's loudest; in its pauses it rests at 1. */
const VOICE_SWELL = 0.08;
/** How fast the orb follows the voice, whose level comes twenty times a second. */
const LEVEL_FOLLOW_MS = 70;
/** How long the orb takes to settle back to rest when the voice stops. */
const SPEAK_SETTLE_MS = 280;

type Props = {
  theme: Theme;
  phase: LiveTalkPhase;
  /** The reply's audio is playing on the phone: the only time the orb swells and brightens. */
  speaking: boolean;
  reduceMotion: boolean;
};

/**
 * The live talk orb: a glass ball in the user's accent, soft colours always drifting slowly
 * inside it (owner, 2026-12-29). It swells and brightens only with the loudness of Raylem's own
 * voice (`liveVoiceLevel.ts`) and rests in its pauses. With reduce motion on, or while the phone
 * saves power, the colours are still; with reduce motion the orb does not swell either. A build
 * without Skia (Expo Go) shows a plain gradient that swells the same.
 */
export function LiveTalkOrb({ theme, phase, speaking, reduceMotion }: Props) {
  const colors = useMemo(() => orbColors(theme), [theme]);
  const lowPower = useLowPower();
  const level = useSharedValue(0);

  // Each change starts from where the orb is, so speech starts and stops without a jump.
  useEffect(() => {
    cancelAnimation(level);
    const ease = Motion.easing.inOut;
    if (reduceMotion || !speaking) {
      level.value = reduceMotion ? 0 : withTiming(0, { duration: SPEAK_SETTLE_MS, easing: ease });
      return;
    }
    return onLiveVoiceLevel((heard) => {
      level.value = withTiming(heard, { duration: LEVEL_FOLLOW_MS, easing: ease });
    });
  }, [level, reduceMotion, speaking]);

  const swell = useAnimatedStyle(() => ({ transform: [{ scale: 1 + VOICE_SWELL * level.value }] }));

  const plain = (
    <LinearGradient
      colors={[orbHex(colors.cool), orbHex(colors.main), orbHex(colors.deep)]}
      start={{ x: 0.22, y: 0 }}
      end={{ x: 0.85, y: 1 }}
      style={s.plain}
    />
  );
  return (
    <View style={s.stage} testID={`live-talk-orb-${liveTalkOrbMode(phase)}`}>
      <Animated.View style={[s.core, swell]} testID="live-talk-orb-face">
        {fluidOrbEffect() ? (
          <Suspense fallback={plain}>
            <FluidOrbCanvas size={CORE} colors={colors} level={level} drifting={!reduceMotion && !lowPower} />
          </Suspense>
        ) : plain}
      </Animated.View>
    </View>
  );
}

const s = StyleSheet.create({
  stage: { width: STAGE, height: STAGE, alignItems: "center", justifyContent: "center" },
  core: { width: CORE, height: CORE },
  plain: { width: CORE, height: CORE, borderRadius: CORE / 2 },
});
