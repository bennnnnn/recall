/**
 * The shader of the live talk orb: clouds of colour folding into each other inside a glass ball.
 *
 * Nothing here imports Skia at load time: `fluidOrbEffect()` asks the repo's probe first (false
 * in Expo Go), then requires Skia and compiles the shader, once. Without it the orb is a plain
 * gradient (`LiveTalkOrb.tsx`).
 */
import type { SkRuntimeEffect } from "@shopify/react-native-skia";

import { reportFailure } from "@/lib/sentry";
import { isSkiaAvailable } from "@/lib/skiaAvailability";

/** Seconds the clouds run before they start over: longer than any call, so no one sees the seam. */
export const ORB_RUN_S = 3600;

/** `uTime` is seconds since the orb showed; `uLevel` 0 to 1 how loud Raylem's voice is. */
const FLUID_ORB_SKSL = `
uniform float2 uSize;
uniform float uTime;
uniform float uLevel;
uniform float3 uDeep;
uniform float3 uMain;
uniform float3 uLight;
uniform float3 uPale;
uniform float uAa;

float2 slope(float2 p) {
  float3 q = fract(float3(p.xyx) * float3(0.1031, 0.1030, 0.0973));
  q += dot(q, q.yzx + 33.33);
  return 2.0 * fract((q.xx + q.yz) * q.zy) - 1.0;
}

// Smooth noise, about 0 to 1, made of slopes so no squares show.
float noise(float2 p) {
  float2 i = floor(p);
  float2 f = p - i;
  float2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  float2 x = float2(1.0, 0.0);
  float n = mix(mix(dot(slope(i), f), dot(slope(i + x), f - x), u.x),
                mix(dot(slope(i + x.yx), f - x.yx), dot(slope(i + x.xx), f - x.xx), u.x), u.y);
  return 0.5 + 0.85 * n;
}

// Cloud: two sizes of noise, each turned so no grid shows.
float cloud(float2 p) {
  float sum = 0.0;
  float share = 0.72;
  for (int i = 0; i < 2; i++) {
    sum += share * noise(p);
    p = float2(1.6 * p.x + 1.2 * p.y, -1.2 * p.x + 1.6 * p.y) + 7.3;
    share *= 0.39;
  }
  return sum;
}

half4 main(float2 pos) {
  float2 p = (pos / uSize - 0.5) * 2.0;
  float r = length(p);
  float cover = 1.0 - smoothstep(1.0 - uAa, 1.0, r);
  if (cover <= 0.0) return half4(0.0);
  float t = uTime;
  float z = sqrt(max(0.0, 1.0 - r * r));
  // The glass bends what is inside it, more toward the rim; the whole of it turns slowly.
  float2 q = p * (1.30 - 0.40 * z);
  float s = sin(0.16 * t);
  float c = cos(0.16 * t);
  q = float2(c * q.x - s * q.y, s * q.x + c * q.y) + 40.0;
  // Clouds carried by clouds: each layer is pushed along by the one before.
  float2 push = float2(cloud(q * 1.0 + float2(0.0, 0.26 * t)), cloud(q * 1.0 + float2(5.2, 1.3 - 0.22 * t)));
  float2 swirl = float2(cloud(1.1 * q + 1.3 * push + float2(1.7 - 0.20 * t, 9.2)), cloud(1.1 * q + 1.3 * push + float2(8.3, 2.8 + 0.23 * t)));
  float mist = cloud(q * 1.25 + 1.6 * swirl);
  float3 color = mix(uDeep, uMain, smoothstep(0.15, 0.55, mist));
  color = mix(color, uPale, 0.95 * smoothstep(0.44, 0.80, swirl.x));
  color = mix(color, uLight, 0.95 * smoothstep(0.44, 0.80, swirl.y));
  // White wisps along the thickest cloud, brighter with the voice.
  float wisp = smoothstep(0.48, 0.88, mist);
  color = mix(color, float3(1.0), wisp * (0.62 + 0.30 * uLevel));
  color = mix(color, float3(1.0), 0.34 * uLevel * exp(-3.3 * r * r));
  // The glass itself: a light rim, one soft window at the top.
  float rim = smoothstep(0.72, 1.0, r);
  color = mix(color, float3(1.0), rim * rim * (0.34 + 0.24 * uLevel) * (0.70 - 0.30 * p.y));
  float window = smoothstep(0.60, 0.0, length((p - float2(-0.26, -0.58)) * float2(0.80, 1.60)));
  color = mix(color, float3(1.0), window * window * 0.34);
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
