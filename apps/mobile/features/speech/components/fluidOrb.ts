/**
 * The shader of the live talk orb: soft clouds of colour drifting inside a glass ball.
 *
 * Nothing here imports Skia at load time: `fluidOrbEffect()` asks the repo's probe first (false
 * in Expo Go), then requires Skia and compiles the shader, once. Without it the orb is a plain
 * gradient (`LiveTalkOrb.tsx`).
 */
import type { SkRuntimeEffect } from "@shopify/react-native-skia";

import { reportFailure } from "@/lib/sentry";
import { isSkiaAvailable } from "@/lib/skiaAvailability";

/** Seconds of one whole `uTurn`: the clouds go round two or three times in it, and it has no seam. */
export const ORB_TURN_S = 48;

/** `uTurn` 0 to 1 is where the clouds are; `uLevel` 0 to 1 how loud Raylem's voice is. */
const FLUID_ORB_SKSL = `
uniform float2 uSize;
uniform float uTurn;
uniform float uLevel;
uniform float3 uDeep;
uniform float3 uMain;
uniform float3 uWarm;
uniform float3 uCool;
uniform float uAa;

const float TAU = 6.28318530718;

// How much of one drifting cloud of colour is at q.
float cloud(float2 q, float2 at, float size) {
  float2 d = (q - at) / size;
  return exp(-dot(d, d));
}

half4 main(float2 pos) {
  float2 p = (pos / uSize - 0.5) * 2.0;
  float r = length(p);
  float cover = 1.0 - smoothstep(1.0 - uAa, 1.0, r);
  if (cover <= 0.0) return half4(0.0);
  float t = uTurn * TAU;
  float z = sqrt(max(0.0, 1.0 - r * r));
  // The glass bends what is inside it, more toward the rim.
  float2 q = p * (1.25 - 0.35 * z);
  // Whole turns of uTurn only, so the loop has no seam.
  q += 0.22 * float2(sin(2.1 * q.y + 2.0 * t), cos(1.9 * q.x - 3.0 * t));
  q += 0.10 * float2(sin(4.0 * q.y - 3.0 * t + 1.3), cos(3.6 * q.x + 4.0 * t));
  float3 color = mix(uMain, uDeep, smoothstep(-0.6, 1.0, q.y + 0.35 * sin(1.6 * q.x + 2.0 * t)));
  color = mix(color, uCool, 0.95 * cloud(q, 0.62 * float2(cos(2.0 * t), sin(3.0 * t)), 0.62));
  color = mix(color, uWarm, 0.95 * cloud(q, 0.62 * float2(cos(3.0 * t + 2.6), sin(2.0 * t + 2.2)), 0.58));
  color = mix(color, uMain, 0.60 * cloud(q, 0.45 * float2(sin(4.0 * t), cos(3.0 * t + 1.0)), 0.45));
  // Light inside the glass, brighter with the voice.
  float silk = 0.5 + 0.5 * sin(3.2 * q.x + 2.4 * q.y + 1.4 * sin(2.2 * q.y - 2.0 * t) + 3.0 * t);
  color = mix(color, float3(1.0), silk * silk * silk * (0.16 + 0.26 * uLevel));
  float core = cloud(p, float2(0.0, 0.05), 0.55);
  color = mix(color, float3(1.0), core * 0.42 * uLevel);
  // The glass itself: a light rim, one soft window at the top.
  float rim = smoothstep(0.70, 1.0, r);
  color = mix(color, float3(1.0), rim * rim * (0.34 + 0.24 * uLevel) * (0.70 - 0.30 * p.y));
  float window = smoothstep(0.60, 0.0, length((p - float2(-0.26, -0.58)) * float2(0.80, 1.60)));
  color = mix(color, float3(1.0), window * window * 0.42);
  return half4(half3(clamp(color, 0.0, 1.0) * cover), half(cover));
}
`;

let compiled: SkRuntimeEffect | null | undefined;

/** The compiled shader, or null when this build must not use Skia. */
export function fluidOrbEffect(): SkRuntimeEffect | null {
  if (!isSkiaAvailable()) return null;
  if (compiled !== undefined) return compiled;
  try {
    const { Skia } =
      // eslint-disable-next-line @typescript-eslint/no-require-imports -- lazy: keeps Skia out of the chat's start-up
      require("@shopify/react-native-skia") as typeof import("@shopify/react-native-skia");
    compiled = Skia.RuntimeEffect.Make(FLUID_ORB_SKSL) ?? null;
  } catch (error) {
    reportFailure("live_talk", error);
    compiled = null;
  }
  return compiled;
}
