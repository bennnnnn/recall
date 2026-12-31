import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import type { TeachingSpec } from "@/lib/math/teachingBlock";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { useReduceMotionSetting } from "@/lib/theme/reduceMotion";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";

import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

const STEP_MS = 600;

export function CountingPicture({ spec }: { spec: TeachingSpec }) {
  return <Board key={JSON.stringify(spec)} spec={spec} />;
}

function useCountingProgress(steps: number, startManual: boolean) {
  const reduced = useReduceMotionSetting();
  const { ref, onScreen } = useRichBlockPlace();
  const [step, setStep] = useState(0);
  const [mode, setMode] = useState<"auto" | "manual" | "replay">(
    startManual ? "manual" : "auto",
  );
  const progress = mode === "auto" && reduced ? steps : step;
  const done = progress === steps;
  const playing = onScreen && !done && (mode === "replay" || (mode === "auto" && reduced === false));
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => setStep(step + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, step]);

  const advance = () => {
    setMode("manual");
    setStep(done ? 1 : Math.min(step + 1, steps));
  };
  const replay = () => {
    setStep(0);
    setMode("replay");
  };

  return { ref, progress, done, advance, replay, manual: mode === "manual" };
}

/** One set of objects throughout. A step counts one, crosses one out, or deals
 * one to the next group. Only the server supplies the final answer. */
function Board({ spec }: { spec: TeachingSpec }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { operation, object } = spec;
  const first = Number(spec.first);
  const second = Number(spec.second);
  const result = Number(spec.result);
  const subtract = operation === "subtract";
  const share = operation === "divide";
  const rows = operation === "multiply";
  const symbol = subtract ? "−" : share ? "÷" : rows ? "×" : "+";
  const steps = subtract ? second : share ? first : result;
  const { ref, progress, done, advance, replay, manual } = useCountingProgress(
    steps,
    spec.manual === true,
  );
  const currentCount = subtract ? first - progress : progress;
  const spoken = done ? String(spec.speech) : share ? progress + " / " + first : String(currentCount);
  useLiveAnnouncement(manual && progress > 0 ? spoken : null);

  const group = (size: number, groupIndex: number) => (
    <View
      key={groupIndex}
      style={[s.group, (share || rows) && s.frame, !share && !rows && groupIndex === 1 && s.extra]}
      testID={share ? "counting-group" : rows ? "counting-row" : "counting-part"}
    >
      {size === 0 ? (
        <Text style={s.number} testID="counting-empty">
          0
        </Text>
      ) : null}
      {Array.from({ length: size }, (_, i) => {
        // Share in rounds so no two groups ever differ by more than one.
        const index = share
          ? i * second + groupIndex
          : rows
            ? groupIndex * second + i
            : groupIndex === 0
              ? i
              : first + i;
        const crossed = subtract && index >= first - progress;
        const visible = subtract || index < progress;
        const current = subtract ? crossed && index === first - progress : index === progress - 1;
        return (
          <View
            key={i}
            style={[s.cell, current && s.current]}
            testID={crossed ? "counting-crossed" : visible ? "counting-object" : "counting-slot"}
          >
            <Text style={[s.object, crossed && s.faded]}>{visible ? String(object) : "·"}</Text>
            {crossed ? <Text style={s.cross}>✕</Text> : null}
          </View>
        );
      })}
    </View>
  );

  return (
    <View ref={ref} collapsable={false} style={s.board}>
      <View style={s.header}>
        <Text style={s.label}>
          {first} {symbol} {second} = {done ? result : "?"}
        </Text>
        <Text style={s.number} testID="counting-progress" accessibilityLiveRegion="polite">
          {currentCount}
          {share ? " / " + first : ""}
        </Text>
      </View>
      <View style={[s.groups, rows && s.rows]} accessible accessibilityLabel={spec.speech}>
        {share || rows ? (
          Array.from({ length: share ? second : first }, (_, i) =>
            group(share ? result : second, i),
          )
        ) : (
          <>
            {group(first, 0)}
            {!subtract && group(second, 1)}
          </>
        )}
      </View>
      {steps > 0 ? <CountingControls s={s} advance={advance} replay={replay} /> : null}
    </View>
  );
}

function CountingControls({
  s,
  advance,
  replay,
}: {
  s: ReturnType<typeof makeStyles>;
  advance: () => void;
  replay: () => void;
}) {
  const { t } = useTranslation();
  return (
    <View style={s.controls}>
      <Pressable
        accessibilityRole="button"
        onPress={advance}
        style={s.button}
        testID="counting-step"
      >
        <Text style={s.action}>{t("chat.count_tap")}</Text>
      </Pressable>
      <Pressable
        accessibilityRole="button"
        onPress={replay}
        style={s.button}
        testID="counting-replay"
      >
        <Text style={s.action}>{t("chat.count_replay")}</Text>
      </Pressable>
    </View>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    board: { gap: Space.sm },
    header: {
      flexDirection: "row",
      justifyContent: "space-between",
      alignItems: "center",
      flexWrap: "wrap",
    },
    label: { ...Type.title, ...Weight.semibold, color: t.text },
    number: { ...Type.title, ...Weight.bold, color: t.accent, fontVariant: ["tabular-nums"] },
    groups: { flexDirection: "row", flexWrap: "wrap", gap: Space.xs, alignItems: "center" },
    rows: { flexDirection: "column", alignItems: "flex-start" },
    group: {
      flexDirection: "row",
      alignItems: "center",
      flexWrap: "wrap",
      maxWidth: "100%",
      padding: Space.xxs,
      borderRadius: Radius.md,
    },
    frame: { borderWidth: StyleSheet.hairlineWidth, borderColor: t.border },
    extra: { backgroundColor: t.surfaceAlt },
    cell: { width: Space.xl, height: Space.xl, alignItems: "center", justifyContent: "center" },
    current: { borderRadius: Radius.md, backgroundColor: t.accentLight },
    object: { ...Type.title, color: t.textSecondary },
    faded: { opacity: 0.35 },
    cross: { position: "absolute", ...Type.title, color: t.danger, ...Weight.bold },
    controls: { flexDirection: "row", flexWrap: "wrap", gap: Space.xs },
    button: {
      flexGrow: 1,
      minHeight: Space.minTouch,
      justifyContent: "center",
      alignItems: "center",
      borderRadius: Radius.md,
      backgroundColor: t.surfaceAlt,
      paddingHorizontal: Space.xs,
    },
    action: { ...Type.body, ...Weight.semibold, color: t.accent },
  });
}
