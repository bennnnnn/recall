import { memo, useMemo } from "react";
import {
  Platform, Pressable, StyleSheet, Text, View,
  type AccessibilityActionEvent, type GestureResponderEvent, type StyleProp, type TextStyle, type ViewStyle,
} from "react-native";

import { MATH_FONT, MATH_SIZE1_FONT, MATH_SYMBOL_FONT, MATH_VARIABLE_FONT } from "@/lib/theme/fonts";
import { AMS_ONLY_CHARS, BLACKBOARD_LATIN, MATH_NOT_GLYPH } from "@/lib/math/glyphs";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Weight } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import type { IconName } from "@/ui/icons/names";
import { IconSize } from "@/ui/icons/sizes";

/**
 * Keys follow the reader's text size only a little. System keyboards do not
 * scale their keys at all; a key that grew with the text would wrap or clip.
 */
export const KEY_FONT_SCALE_MAX = 1.15;

/** Big operators: drawn in KaTeX_Size1, a little smaller than text. */
const BIG_OPERATORS = new Set(["∫", "∬", "∭", "∮", "∑", "∏"]);
const BIG_OPERATOR_SCALE = 0.8;
/** Symbols drawn in KaTeX_Main, so the keys match the maths they insert. */
const MAIN_FACE_CHARS = new Set([
  "∇", "∠", "⊥", "∥", "≅", "∼", "∈", "⊂", "⊆", "∪", "⇔", "⌊", "⌋", "⌈", "⌉", "∅",
]);
const SCRIPT_SCALE = 0.62;
const SCRIPT_SHIFT = 0.42;

type Script = "base" | "sup" | "sub";
type Segment = { text: string; script: Script };
type Run = { text: string; family: string; scale: number; negated?: boolean };

/** `sin^{−1}` → sin + raised −1. */
export function keyLabelSegments(label: string): Segment[] {
  const out: Segment[] = [];
  let i = 0;
  let base = "";
  while (i < label.length) {
    const mark = label[i];
    if ((mark === "^" || mark === "_") && label[i + 1] === "{") {
      const close = label.indexOf("}", i + 2);
      if (close !== -1) {
        if (base) out.push({ text: base, script: "base" });
        base = "";
        out.push({ text: label.slice(i + 2, close), script: mark === "^" ? "sup" : "sub" });
        i = close + 1;
        continue;
      }
    }
    base += label[i];
    i += 1;
  }
  if (base) out.push({ text: base, script: "base" });
  return out;
}

const UI_FAMILY = Weight.semibold.fontFamily as string;

function faceFor(ch: string): { family: string; scale: number; text: string; negated?: boolean } {
  if (BIG_OPERATORS.has(ch)) return { family: MATH_SIZE1_FONT, scale: BIG_OPERATOR_SCALE, text: ch };
  if (BLACKBOARD_LATIN[ch]) return { family: MATH_SYMBOL_FONT, scale: 1, text: BLACKBOARD_LATIN[ch]! };
  if (AMS_ONLY_CHARS.has(ch)) return { family: MATH_SYMBOL_FONT, scale: 1, text: ch };
  if (MAIN_FACE_CHARS.has(ch)) return { family: MATH_FONT, scale: 1, text: ch };
  // ∉ is ∈ with KaTeX's negating slash laid over it.
  if (ch === "∉") return { family: MATH_FONT, scale: 1, text: "∈", negated: true };
  return { family: UI_FAMILY, scale: 1, text: ch };
}

/** Each glyph in a face that has it, so Android never falls back to Roboto. */
export function keyLabelRuns(text: string, variable: boolean): Run[] {
  if (variable) return [{ text, family: MATH_VARIABLE_FONT, scale: 1.1 }];
  const runs: Run[] = [];
  for (const ch of Array.from(text)) {
    const face = faceFor(ch);
    const last = runs[runs.length - 1];
    if (last && !face.negated && !last.negated && last.family === face.family && last.scale === face.scale) {
      last.text += face.text;
    } else {
      runs.push({ text: face.text, family: face.family, scale: face.scale, negated: face.negated });
    }
  }
  return runs;
}

/** Wider labels get a smaller face, so the widest one fits a 52pt key. */
export function keyLabelSize(segments: Segment[]): number {
  const units = segments.reduce(
    (sum, seg) => sum + Array.from(seg.text).length * (seg.script === "base" ? 1 : SCRIPT_SCALE),
    0,
  );
  if (units <= 1.5) return 20;
  if (units <= 2.5) return 18;
  if (units <= 3.5) return 17;
  if (units <= 4.5) return 15;
  return 14;
}

/** Letters for unknowns are set in math italic; e and i are constants and stay upright. */
const VARIABLE_LABEL = /^[abcntxyz]$/;

export function KeyLabel({ label, color }: { label: string; color: string }) {
  return label === "□/□" ? <FractionLabel color={color} /> : <TextLabel label={label} color={color} />;
}

/** A box over a box, as the key draws. */
function FractionLabel({ color }: { color: string }) {
  const box = <View style={[styles.box, { borderColor: color }]} />;
  return (
    <View style={styles.fraction} pointerEvents="none" testID="math-key-fraction">
      {box}
      <View style={[styles.bar, { backgroundColor: color }]} />
      {box}
    </View>
  );
}

/** Raises or lowers a script by part of the base size, from the base's midline. */
const scriptShift = (script: Script, size: number) =>
  script === "sup" ? { marginBottom: size * SCRIPT_SHIFT } : script === "sub" ? { marginTop: size * SCRIPT_SHIFT } : null;

function TextLabel({ label, color }: { label: string; color: string }) {
  const segments = useMemo(() => keyLabelSegments(label), [label]);
  const size = keyLabelSize(segments);
  const variable = VARIABLE_LABEL.test(label);
  const draw = (seg: Segment, style: StyleProp<ViewStyle>) => (
    <View key={seg.script + seg.text} style={[styles.segment, style]}>
      {keyLabelRuns(seg.text, variable).map((run, r) => (
        <RunText key={r} run={run} size={seg.script === "base" ? size : Math.round(size * SCRIPT_SCALE)} color={color} />
      ))}
    </View>
  );
  const lower = segments.findIndex((seg, k) => seg.script === "sub" && segments[k + 1]?.script === "sup");
  return (
    <View style={styles.labelRow} pointerEvents="none">
      {segments.map((seg, k) => {
        if (lower < 0 || k < lower || k > lower + 1) return draw(seg, scriptShift(seg.script, size));
        // Both limits of one sign (`∫_{a}^{b}`): one over the other, each against the sign.
        return k === lower ? (
          <View key="limits" style={styles.limits} testID="math-key-limits">
            {draw(segments[lower + 1]!, styles.upper)}
            {draw(seg, null)}
          </View>
        ) : null;
      })}
    </View>
  );
}

function RunText({ run, size, color }: { run: Run; size: number; color: string }) {
  const fontSize = Math.round(size * run.scale);
  const face: TextStyle = {
    // The UI face carries its weight beside it; a math face's file is its only weight.
    ...(run.family === UI_FAMILY ? Weight.semibold : { ...Weight.regular, fontFamily: run.family }),
    fontSize,
    lineHeight: Math.round(fontSize * 1.25),
    color,
  };
  const text = (
    <Text
      style={[styles.text, face]}
      numberOfLines={1}
      maxFontSizeMultiplier={KEY_FONT_SCALE_MAX}
    >
      {run.text}
    </Text>
  );
  if (!run.negated) return text;
  return (
    <View>
      {text}
      <Text
        style={[styles.text, face, styles.notGlyph]}
        numberOfLines={1}
        maxFontSizeMultiplier={KEY_FONT_SCALE_MAX}
      >
        {MATH_NOT_GLYPH}
      </Text>
    </View>
  );
}

type Props = {
  /** Key face; `^{…}` / `_{…}` draw raised / lowered text. */
  label?: string;
  icon?: IconName;
  testID: string;
  accessibilityLabel: string;
  onPress: () => void;
  height: number;
  /** Keys a row is divided into; the converter's Send key spans two. */
  span?: number;
  /** The key that sends to the chat: the accent, as the composer's Send. */
  accent?: boolean;
  /** An operation or a key that edits: on the light theme a darker grey. */
  tinted?: boolean;
  /** Greyed as the composer's held Send. */
  disabled?: boolean;
  hold?: KeyHold;
};

/** What a key that holds more needs: a dot marks it, and a screen reader lists the choices. */
export type KeyHold = {
  onHold: () => void;
  onSlide: (event: GestureResponderEvent) => void;
  onRelease: () => void;
  onCancel: () => void;
  choices: readonly { name: string; label: string }[];
  onChoice: (name: string) => void;
};

/** How long a key is held before its choices open: the system's own long press, so a slow tap still types the key. */
const HOLD_MS = 500;

/** One key for every page of the math pad, the converter included. */
export const MathKey = memo(function MathKey({
  label,
  icon,
  testID,
  accessibilityLabel,
  onPress,
  height,
  span = 1,
  accent = false,
  tinted = false,
  disabled = false,
  hold,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const ink = disabled ? theme.textTertiary : icon === "backspace" ? theme.danger : accent ? theme.onPrimary : theme.text;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      android_ripple={{ color: theme.pressed, foreground: true }}
      style={({ pressed }) => [
        s.key,
        { height, flex: span },
        tinted && s.tinted,
        accent && s.accent,
        disabled && s.disabled,
        Platform.OS === "ios" && pressed && (accent ? s.accentPressed : tinted ? s.tintedPressed : s.pressed),
      ]}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled }}
      testID={testID}
      {...(hold && {
        onLongPress: hold.onHold,
        delayLongPress: HOLD_MS,
        onTouchMove: hold.onSlide,
        onTouchEnd: hold.onRelease,
        onTouchCancel: hold.onCancel,
        accessibilityActions: [...hold.choices],
        onAccessibilityAction: (event: AccessibilityActionEvent) => hold.onChoice(event.nativeEvent.actionName),
      })}
    >
      {hold ? <View style={s.more} testID={`${testID}-more`} /> : null}
      {icon ? (
        <Icon name={icon} size={IconSize.sm} color={ink} testID={`${testID}-icon`} />
      ) : label ? (
        <KeyLabel label={label} color={ink} />
      ) : null}
    </Pressable>
  );
});

/** The corner dot of a key that holds more. */
const MORE_DOT = Space.xxs;

const styles = StyleSheet.create({
  labelRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: Space.xxs,
    maxWidth: "100%",
  },
  segment: { flexDirection: "row", alignItems: "center" },
  fraction: { alignItems: "center", gap: 2 },
  box: { width: 9, height: 9, borderWidth: 1.25, borderRadius: 1 },
  bar: { width: 16, height: 1.5 },
  // `∫` leans: its upper limit stands a little further right than its lower one.
  limits: { justifyContent: "center" },
  upper: { marginLeft: Space.xxs },
  text: {
    textAlign: "center",
    ...(Platform.OS === "android" ? { includeFontPadding: false, textAlignVertical: "center" } : null),
  },
  notGlyph: { position: "absolute", left: 0, right: 0 },
});

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    key: {
      minHeight: Space.minTouch,
      borderRadius: Radius.xs,
      alignItems: "center",
      justifyContent: "center",
      overflow: "hidden",
      backgroundColor: theme.surface,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
    },
    pressed: { backgroundColor: theme.control },
    tinted: theme.isDark ? {} : { backgroundColor: theme.border },
    tintedPressed: { backgroundColor: theme.isDark ? theme.control : theme.borderStrong },
    accent: { backgroundColor: theme.primary, borderColor: theme.primary },
    more: {
      position: "absolute",
      top: MORE_DOT,
      right: MORE_DOT,
      width: MORE_DOT,
      height: MORE_DOT,
      borderRadius: MORE_DOT / 2,
      // The accent, as Send: grey read as a speck on the key (the owner, 2026-12-29).
      backgroundColor: theme.primary,
    },
    accentPressed: { opacity: 0.8 },
    disabled: { backgroundColor: theme.border, borderColor: theme.border },
  });
