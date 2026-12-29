import { memo, useMemo, useState, type ReactNode } from "react";
import { StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";
import { useTranslation } from "react-i18next";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { FadingHorizontalScroll } from "@/components/markdown/FadingHorizontalScroll";
import { MathConverterPad } from "@/features/chat/components/MathConverterPad";
import type { UnitConverter } from "@/features/chat/hooks/useUnitConverter";
import { MathKey, type KeyHold } from "@/features/chat/components/MathKey";
import { MathKeyChoices } from "@/features/chat/components/MathKeyChoices";
import { useHeldKey, type HoldHandlers } from "@/features/chat/hooks/useHeldKey";
import { CHAT_COMPOSER_MIN_BOTTOM_PAD } from "@/features/chat/model/composerLogic";
import { selection as hapticSelection } from "@/lib/haptics";
import { heldKeys } from "@/lib/math/keyboard/holds";
import { PAD_GAP, TAB_ROW_HEIGHT, converterKeyHeight, padKeyHeight } from "@/lib/math/keyboard/pad";
import {
  MATH_KEYBOARD_GROUPS,
  padRows,
  symbolA11yLabel,
  type MathKeyboardGroup,
  type MathKeyboardSymbol,
  type PadCell,
  type SymbolPage,
} from "@/lib/math/keyboard/symbols";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Chip } from "@/ui/controls/Chip";

type Props = {
  open: boolean;
  height: number;
  onInsert: (spec: MathKeyboardSymbol) => void;
  onCaret: (direction: "left" | "right") => void;
  onAsk: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  askHeld: boolean;
  onBackspace: () => void;
  onEnter: () => void;
  group: MathKeyboardGroup;
  onGroupChange: (group: MathKeyboardGroup) => void;
  converter: UnitConverter;
};

type Place = { page: SymbolPage; row: number; col: number };

/** What the key opens when held, for a key that holds more. */
function keyHold(spec: MathKeyboardSymbol, { page, row, col }: Place, handlers: HoldHandlers, onInsert: Props["onInsert"]): KeyHold | undefined {
  const choices = heldKeys(page, spec.id);
  if (choices.length === 0) return undefined;
  return {
    onHold: () => handlers.onHold(choices, row, col),
    onSlide: handlers.onSlide,
    onRelease: handlers.onRelease,
    onCancel: handlers.onCancel,
    choices: choices.map((choice) => ({ name: choice.id, label: symbolA11yLabel(choice) })),
    onChoice: (name) => {
      const choice = choices.find((one) => one.id === name);
      if (choice) onInsert(choice);
    },
  };
}

/** On a page with the digits, every key but them and the letters; Symbols and Greek are all symbols to type. */
const isFunctionKey = (page: SymbolPage, spec: MathKeyboardSymbol) =>
  page !== "symbols" && page !== "greek" && spec.group !== "pad";

function PadKey({ cell, keyHeight, place, handlers, onInsert, onBackspace, onEnter, onCaret }: {
  cell: PadCell;
  keyHeight: number;
  place: Place;
  handlers: HoldHandlers;
} & Pick<Props, "onInsert" | "onBackspace" | "onEnter" | "onCaret">) {
  const { t } = useTranslation();
  if (cell.kind === "insert") {
    return (
      <MathKey
        label={cell.spec.label}
        testID={`math-key-${cell.spec.id}`}
        accessibilityLabel={cell.spec.group === "stats"
          ? t(`chat.math_keyboard_${cell.spec.id}`)
          : symbolA11yLabel(cell.spec)}
        onPress={() => {
          hapticSelection();
          onInsert(cell.spec);
        }}
        hold={keyHold(cell.spec, place, handlers, onInsert)}
        tinted={isFunctionKey(place.page, cell.spec)}
        height={keyHeight}
      />
    );
  }
  if (cell.kind === "backspace" || cell.kind === "enter") {
    return (
      <MathKey
        icon={cell.kind === "enter" ? "new-line" : "backspace"} tinted
        testID={`math-key-${cell.kind}`}
        accessibilityLabel={t(`chat.math_keyboard_${cell.kind}`)}
        onPress={() => {
          hapticSelection();
          (cell.kind === "enter" ? onEnter : onBackspace)();
        }}
        height={keyHeight}
      />
    );
  }
  const direction = cell.kind;
  return (
    <MathKey
      icon={direction === "left" ? "caret-left" : "caret-right"} tinted
      testID={`math-key-${direction}`}
      accessibilityLabel={t(`chat.math_keyboard_${direction}`)}
      onPress={() => {
        hapticSelection();
        onCaret(direction);
      }}
      height={keyHeight}
    />
  );
}

/** How far past the composer's bottom strip the pad's ground runs: off screen, never seen. */
const GROUND_OVERRUN = Space.lg;

/**
 * The pad's key size and its frame. Its ground runs on through the composer's strip under it
 * (the home indicator) and past the screen's bottom edge, as the system keyboard's does, so
 * no message shows under the keys (2026-11-07); the keys keep their place.
 */
function usePadLayout(height: number): { keyHeight: number; frame: ViewStyle } {
  const below = Math.max(useSafeAreaInsets().bottom, CHAT_COMPOSER_MIN_BOTTOM_PAD) + GROUND_OVERRUN;
  return {
    keyHeight: padKeyHeight(height),
    frame: { height: height + below, marginBottom: -below, paddingBottom: Space.sm + below },
  };
}

/** The pad exists only while open, so a held key's choices never outlive it. */
export const MathKeyboardBar = memo(function MathKeyboardBar({ open, ...props }: Props) {
  return open ? <MathPad {...props} /> : null;
});

function MathPad({
  height,
  onInsert,
  onCaret,
  onAsk,
  onStop,
  streaming,
  askHeld,
  onBackspace,
  onEnter,
  group,
  onGroupChange,
  converter,
}: Omit<Props, "open">) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { keyHeight, frame } = usePadLayout(height);
  const page: SymbolPage = group === "converter" || group === "pad" ? "basics" : group;
  const rows = useMemo(() => padRows(page), [page]);

  const { padRef, onPadWidth, held, handlers, choose, close } = useHeldKey(keyHeight, onInsert);
  const changeGroup = (next: MathKeyboardGroup) => {
    close();
    onGroupChange(next);
  };
  const choices: ReactNode = held && (
    <MathKeyChoices frame={held.frame} choices={held.choices} picked={held.picked} onChoose={choose} onClose={close} />
  );

  return (
    <View
      ref={padRef}
      onLayout={(event) => onPadWidth(event.nativeEvent.layout.width)}
      style={[s.pad, frame]}
      accessibilityLabel={t("chat.math_keyboard_a11y")}
      testID="math-keyboard-pad"
    >
      <View style={s.tabs}>
        <GroupTabs group={group} onGroupChange={changeGroup} style={s.tabScroll} contentStyle={s.tabRow} />
      </View>
      <View style={s.keys}>
        {group === "converter" ? (
          <MathConverterPad
            keyHeight={converterKeyHeight(height)}
            converter={converter}
            onAsk={onAsk}
            onStop={onStop}
            streaming={streaming} askHeld={askHeld}
          />
        ) : (
          rows.map((row, r) => (
            <View key={r} style={s.row}>
              {row.map((cell, c) => (
                <PadKey
                  key={`${r}-${c}`}
                  cell={cell}
                  keyHeight={keyHeight}
                  place={{ page, row: r, col: c }}
                  handlers={handlers}
                  onInsert={onInsert}
                  onBackspace={onBackspace}
                  onEnter={onEnter}
                  onCaret={onCaret}
                />
              ))}
            </View>
          ))
        )}
      </View>
      {choices}
    </View>
  );
}

/** How much of the tab before the open one shows: past the row's fade. */
const TAB_PEEK = Space.minTouch;

/** The pad's groups (Basics, Algebra, Greek…): a row of tabs over the keys, faded where more scroll. */
function GroupTabs({
  group,
  onGroupChange,
  style,
  contentStyle,
}: {
  group: MathKeyboardGroup;
  onGroupChange: (group: MathKeyboardGroup) => void;
  style: StyleProp<ViewStyle>;
  contentStyle: StyleProp<ViewStyle>;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  // The keyboard opens on the page last used: its tab is in sight, the one before it peeking in.
  const [openedOn] = useState(group);
  const [startAt, setStartAt] = useState(0);
  return (
    <FadingHorizontalScroll
      testID="math-keyboard-tabs"
      fadeColor={theme.surfaceAlt}
      startAt={startAt}
      style={style}
      contentContainerStyle={contentStyle}
      accessibilityRole="tablist"
    >
      {MATH_KEYBOARD_GROUPS.map((id) => (
        <View
          key={id}
          onLayout={id === openedOn ? (e) => setStartAt(Math.max(0, e.nativeEvent.layout.x - TAB_PEEK)) : undefined}
          testID={`math-keyboard-tab-place-${id}`}
        >
          <Chip
            label={t(`chat.math_keyboard_group_${id}`)}
            selected={id === group}
            onPress={() => onGroupChange(id)}
            accessibilityRole="tab"
            compact
            onPage
            testID={`math-keyboard-tab-${id}`}
          />
        </View>
      ))}
    </FadingHorizontalScroll>
  );
}

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    pad: {
      marginTop: Space.xs,
      // Edge to edge, as the system keyboard is: this cancels the composer's own side gutter.
      marginHorizontal: -Space.md,
      paddingHorizontal: Space.xs,
      paddingTop: Space.xs,
      paddingBottom: Space.sm,
      backgroundColor: theme.surfaceAlt,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: theme.border,
      overflow: "hidden",
      gap: PAD_GAP,
    },
    tabs: {
      height: TAB_ROW_HEIGHT,
    },
    // The tabs run past the edge: it fades, so the last ones read as more.
    tabScroll: { flex: 1 },
    tabRow: { flexDirection: "row", alignItems: "center", gap: Space.xxs },
    keys: { flex: 1, gap: PAD_GAP },
    row: { flexDirection: "row", gap: PAD_GAP },
  });
