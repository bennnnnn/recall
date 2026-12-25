import { useMemo, useRef, useState } from "react";
import {
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type AccessibilityActionEvent,
  type ScrollViewInstance,
} from "react-native";
import { useTranslation } from "react-i18next";

import { selection } from "@/lib/haptics";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { DYNAMIC_TYPE_PICKER_MAX, Type, Weight } from "@/lib/theme/type";

import { Dialog } from "../overlay/Dialog";
import { NoValueChoice } from "./NoValueChoice";

const ROW = Space.minTouch;
/** Rows in view: the picked one and two on each side. */
const ROWS = 5;

type Props = {
  visible: boolean;
  title: string;
  /** The number the wheel opens on. */
  value: number;
  min: number;
  max: number;
  /** A "none" switch under the wheel ("Not set"): on, Save answers `onConfirm`. */
  none?: { label: string; onConfirm: () => void };
  onConfirm: (value: number) => void;
  /** Cancel, scrim tap, or Android back. */
  onCancel: () => void;
  testID?: string;
};

/** Pick a whole number by flicking a wheel, or tapping a row. Nothing changes until Save. */
export function NumberWheelDialog({
  visible, title, value, min, max, none, onConfirm, onCancel, testID = "number-wheel",
}: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const [draft, setDraft] = useState(value);
  const [noneOn, setNoneOn] = useState(false);
  // Each opening starts from the caller's value, not the last draft.
  const [shown, setShown] = useState(visible);
  /** Counts openings: opened again while still sliding away, the wheel starts over too. */
  const [opening, setOpening] = useState(0);
  // Saved, the caller's "none" can come or go while the card fades: it closes as it opened.
  const [opened, setOpened] = useState(none);
  if (shown !== visible) {
    setShown(visible);
    if (visible) {
      setOpened(none);
      setDraft(value);
      setNoneOn(false);
      setOpening(opening + 1);
    }
  }

  return (
    <Dialog
      visible={visible}
      title={title}
      onClose={onCancel}
      testID={testID}
      actions={[
        { label: t("common.cancel"), style: "cancel", testID: `${testID}-cancel` },
        {
          label: t("common.save"),
          style: "primary",
          testID: `${testID}-save`,
          onPress: () => (opened && noneOn ? opened.onConfirm() : onConfirm(draft)),
        },
      ]}
    >
      <Wheel
        key={opening}
        label={title}
        value={draft}
        min={min}
        max={max}
        dimmed={noneOn}
        onChange={setDraft}
        onTouch={() => setNoneOn(false)}
        styles={s}
        testID={`${testID}-wheel`}
      />
      {opened ? (
        <View style={s.none}>
          <NoValueChoice
            label={opened.label}
            selected={noneOn}
            onPress={() => setNoneOn((on) => !on)}
            testID={`${testID}-none`}
          />
        </View>
      ) : null}
    </Dialog>
  );
}

/** The numbers, the one in the middle picked. A screen reader hears one adjustable value. */
function Wheel({ label, value, min, max, dimmed, onChange, onTouch, styles: s, testID }: {
  label: string;
  value: number;
  min: number;
  max: number;
  dimmed: boolean;
  onChange: (value: number) => void;
  /** The wheel is used, not still turning from before: that picks a number over "Not set". */
  onTouch: () => void;
  styles: ReturnType<typeof makeStyles>;
  testID: string;
}) {
  const scroll = useRef<ScrollViewInstance>(null);
  const [opening] = useState(value);
  const numbers = useMemo(() => Array.from({ length: max - min + 1 }, (_, i) => min + i), [min, max]);
  const placed = useRef(false);

  const pick = (next: number) => {
    const held = Math.min(max, Math.max(min, next));
    if (held === value) return;
    selection();
    onChange(held);
  };
  const goTo = (next: number, animated = true) =>
    scroll.current?.scrollTo({ y: (next - min) * ROW, animated });
  const onAction = (event: AccessibilityActionEvent) => {
    const next = value + (event.nativeEvent.actionName === "increment" ? 1 : -1);
    if (next < min || next > max) return;
    onTouch();
    pick(next);
    goTo(next, false);
  };

  return (
    <View
      style={[s.wheel, dimmed && s.dimmed]}
      accessible
      accessibilityRole="adjustable"
      accessibilityLabel={label}
      accessibilityValue={{ min, max, now: value, text: String(value) }}
      accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
      onAccessibilityAction={onAction}
      testID={testID}
    >
      <View style={s.band} pointerEvents="none" />
      <ScrollView
        ref={scroll}
        keyboardShouldPersistTaps="handled"
        contentOffset={{ x: 0, y: (opening - min) * ROW }}
        contentContainerStyle={s.numbers}
        // Android can drop the opening offset, set before the rows are laid out.
        onContentSizeChange={() => {
          if (placed.current) return;
          placed.current = true;
          goTo(opening, false);
        }}
        onScrollBeginDrag={onTouch}
        onScroll={(event) => pick(min + Math.round(event.nativeEvent.contentOffset.y / ROW))}
        scrollEventThrottle={16}
        snapToInterval={ROW}
        decelerationRate="fast"
        showsVerticalScrollIndicator={false}
        testID={`${testID}-scroll`}
      >
        {numbers.map((number) => (
          <Pressable
            key={number}
            style={s.row}
            // The wheel is one adjustable value; TalkBack would also stop on each number.
            accessible={false}
            accessibilityRole="button"
            onPress={() => {
              onTouch();
              goTo(number);
            }}
          >
            <Text style={[s.number, number === value && s.picked]} maxFontSizeMultiplier={DYNAMIC_TYPE_PICKER_MAX}>
              {number}
            </Text>
          </Pressable>
        ))}
      </ScrollView>
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    wheel: { height: ROW * ROWS, marginTop: Space.sm },
    dimmed: { opacity: 0.4 },
    band: {
      position: "absolute",
      top: (ROW * (ROWS - 1)) / 2,
      left: 0,
      right: 0,
      height: ROW,
      borderRadius: Radius.md,
      backgroundColor: theme.control,
    },
    numbers: { paddingVertical: (ROW * (ROWS - 1)) / 2 },
    // The row centres its number: a line height set to the row's own grows with the text size.
    row: { height: ROW, alignItems: "center", justifyContent: "center" },
    number: { ...Type.body, color: theme.textTertiary },
    picked: { ...Type.title, ...Weight.bold, color: theme.text },
    none: { alignItems: "center", marginTop: Space.sm },
  });
}
