import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  PanResponder,
  Pressable,
  ScrollView,
  type ScrollViewInstance,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from "react-native";
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withTiming,
} from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import {
  addMonths,
  firstDayOfWeek,
  isSameDay,
  monthGrid,
  monthYearLabel,
  weekdayLabels,
  withDay,
  yearRange,
  type YearMonth,
} from "@/lib/datetime/calendarGrid";
import type { Weekday } from "@/lib/datetime/phoneClock";
import { formatDate, userWeekStart } from "@/lib/datetime/format";
import { selection } from "@/lib/haptics";
import { Motion, useReduceMotion } from "@/lib/theme/motion";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { DYNAMIC_TYPE_PICKER_MAX, Type, Weight } from "@/lib/theme/type";

import { NoValueChoice } from "./NoValueChoice";
import { IconButton } from "../controls/IconButton";
import { Icon } from "../icons/Icon";
import { IconSize } from "../icons/sizes";
import { Dialog } from "../overlay/Dialog";
import { useLatestRef } from "@/lib/latestRef";

const DATE_PICKER_WIDTH = 328;
const CELL = 40;
/**
 * A week's height: each day is a target this tall around its circle. The circle is `CELL` or
 * less (32pt on a narrow phone), and it alone was the target.
 */
const DAY_ROW = Space.minTouch;
const YEAR_ROW = 52;
const SWIPE = 40;

/** Asks for a day (`onConfirm`), or shows the days that hold something (`browse`). */
type Purpose =
  | { browse?: undefined; onConfirm: (date: Date) => void }
  | { browse: Browse; onConfirm?: undefined };

/**
 * A calendar to look through, not to answer (the drawer's chats by day): a dot under each
 * `marked` day, spoken as `markedLabel`; Close in place of Cancel and OK. `onMonth` says the
 * month moved to.
 */
type Browse = {
  title: string;
  marked: (date: Date) => boolean;
  markedLabel: string;
  onMonth: (month: YearMonth) => void;
};

type Props = Purpose & {
  visible: boolean;
  /** The day to start from. Its time of day is kept in the result. */
  value: Date;
  /**
   * A "none" switch under the month ("No date"): a grey chip at first; tapped, a lit chip, no day
   * selected, and OK answers `onConfirmNone`; tapped again, or a day tapped, grey again.
   */
  none?: { label: string; onConfirm: () => void };
  /** Cancel, scrim tap, or Android back. */
  onCancel: () => void;
  /**
   * More under the days (a to-do's time and repeat), given the day picked so far: a row that
   * opens something else keeps it. Drawn after the month, before the buttons.
   */
  footer?: (draft: Date, none: boolean) => ReactNode;
  testID?: string;
};

/**
 * What is picked and shown, from the caller's `value` at each opening, not from the last draft
 * nor from a new `value` while it is open.
 */
function usePicked(visible: boolean, value: Date) {
  const [draft, setDraft] = useState(() => new Date(value.getTime()));
  const [shown, setShown] = useState<YearMonth>({ year: draft.getFullYear(), month: draft.getMonth() });
  const [noneOn, setNoneOn] = useState(false);
  const [years, setYears] = useState(false);
  const confirmedRef = useRef(false);
  useEffect(() => {
    if (!visible) return;
    confirmedRef.current = false;
    const start = new Date(value.getTime());
    setDraft(start);
    setNoneOn(false);
    setShown({ year: start.getFullYear(), month: start.getMonth() });
    setYears(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- open on the caller's value each time, not on the last draft
  }, [visible]);
  return { draft, setDraft, shown, setShown, noneOn, setNoneOn, years, setYears, confirmedRef };
}

/**
 * Month calendar in a dialog: arrows or a sideways swipe change the month,
 * tapping "September 2026" opens the years. Today has a ring. Nothing changes until OK;
 * `browse` has only Close.
 */
export function DatePickerDialog({
  visible,
  value,
  none,
  browse,
  onConfirm,
  onCancel,
  footer,
  testID = "date-picker",
}: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const screen = useWindowDimensions();
  const reduceMotion = useReduceMotion();

  const { draft, setDraft, shown, setShown, noneOn, setNoneOn, years, setYears, confirmedRef } =
    usePicked(visible, value);
  const slide = useSharedValue(0);
  const fade = useSharedValue(1);

  const cardWidth = Math.min(DATE_PICKER_WIDTH, screen.width - Space.lg * 2);
  const cell = Math.min(CELL, Math.floor((cardWidth - Space.lg * 2) / 7));
  // The phone's First Day of Week, which its clock reads again (a change re-renders this);
  // worked out once from the locale's region when the phone cannot say.
  const phoneWeekStart = userWeekStart();
  const weekStart = useMemo(() => phoneWeekStart ?? firstDayOfWeek(), [phoneWeekStart]);
  const weeks = useMemo(() => monthGrid(shown.year, shown.month, weekStart), [shown, weekStart]);
  // The grid pads a month to six weeks. With rows or No date under the days, only the weeks that
  // hold a day are drawn, so what follows sits after the month's last day. Browsing goes from
  // month to month: the card keeps still.
  const compact = Boolean(footer || none) && !browse && !years;
  const shownWeeks = compact ? weeks.filter((week) => week.some((day) => day != null)) : weeks;
  // No date goes in the free cells after the last day when three or more are free; else a row.
  const noneSpot: NoneSpot = !none || years ? null : 6 - lastColumnOf(shownWeeks) >= 3 ? "inline" : "row";
  const noneChoice = none ? (
    <NoValueChoice
      label={none.label}
      selected={noneOn}
      onPress={() => setNoneOn((on) => !on)}
      testID={`${testID}-none`}
    />
  ) : null;
  const today = new Date();

  const go = (delta: number) => {
    selection();
    const next = addMonths(shown, delta);
    setShown(next);
    browse?.onMonth(next);
    if (!reduceMotion) {
      slide.value = delta * 24;
      fade.value = 0.3;
      slide.value = withTiming(0, { duration: Motion.duration.standard });
      fade.value = withTiming(1, { duration: Motion.duration.standard });
    }
  };

  const goRef = useLatestRef(go);
  /* eslint-disable react-hooks/refs -- the swipe's callbacks read refs on touch, not in render */
  const swipe = useMemo(
    () =>
      PanResponder.create({
        onMoveShouldSetPanResponderCapture: (_event, gesture) =>
          Math.abs(gesture.dx) > 12 && Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.5,
        onPanResponderRelease: (_event, gesture) => {
          if (gesture.dx <= -SWIPE) goRef.current(1);
          else if (gesture.dx >= SWIPE) goRef.current(-1);
        },
      }),
    [goRef],
  /* eslint-enable react-hooks/refs */
  );

  const monthStyle = useAnimatedStyle(() => ({
    opacity: fade.value,
    transform: [{ translateX: slide.value }],
  }));

  const pickYear = (year: number) => {
    selection();
    const next = { year, month: shown.month };
    setShown(next);
    browse?.onMonth(next);
    setYears(false);
  };

  const handleClose = () => {
    if (!confirmedRef.current) onCancel();
  };

  return (
    <Dialog
      visible={visible}
      title={browse?.title ?? t("picker.select_date")}
      titleVariant="label"
      width={DATE_PICKER_WIDTH} scrolls={Boolean(browse)}
      onClose={handleClose}
      testID={testID}
      actions={browse ? [{ label: t("common.close"), style: "cancel", testID: `${testID}-close` }] : [
        { label: t("common.cancel"), style: "cancel", testID: `${testID}-cancel` },
        { label: t("common.ok"), style: "primary", testID: `${testID}-ok`, onPress: () => {
          confirmedRef.current = true;
          if (none && noneOn) none.onConfirm();
          else onConfirm?.(draft);
        } },
      ]}
    >
      {browse ? null : <Headline text={none && noneOn ? none.label : formatDate(draft, "weekdayDate")} styles={s} testID={`${testID}-headline`} />}
      <View style={s.divider} />

      <MonthHeader
        label={monthYearLabel(shown)}
        years={years}
        onToggleYears={() => setYears((open) => !open)}
        onMonth={go}
        styles={s}
        testID={testID}
      />

      {/* Six weeks' room keeps the card still from month to month; with rows under it, they
          follow the month's last day instead. The years keep the full room. */}
      <View style={{ height: cell + DAY_ROW * (compact ? shownWeeks.length + (noneSpot === "row" ? 1 : 0) : 6) }}>
        {years ? (
          <YearGrid
            selected={shown.year}
            current={today.getFullYear()}
            years={yearRange(shown.year)}
            onPick={pickYear}
            styles={s}
            testID={`${testID}-year`}
          />
        ) : (
          <Animated.View style={monthStyle} {...swipe.panHandlers} testID={`${testID}-month`}>
            <MonthDays
              weeks={shownWeeks}
              weekStart={weekStart}
              cell={cell}
              draft={draft}
              shown={shown}
              today={today}
              browse={browse}
              noneOn={noneOn}
              noneSpot={noneSpot}
              noneChoice={noneChoice}
              onPick={(picked) => {
                setDraft(picked);
                setNoneOn(false);
              }}
              styles={s}
              testID={testID}
            />
          </Animated.View>
        )}
      </View>
      {footer && (browse || !years) ? <Footer unseen={years} styles={s} testID={`${testID}-footer`}>{footer(draft, noneOn)}</Footer> : null}
    </Dialog>
  );
}

/** Browsing, its room stays under the open years: the button that opened them does not move. */
function Footer({ unseen, children, styles: s, testID }: {
  unseen: boolean;
  children: ReactNode;
  styles: ReturnType<typeof makeStyles>;
  testID: string;
}) {
  return (
    <View
      style={[s.footer, unseen && s.unseen]}
      pointerEvents={unseen ? "none" : "auto"}
      accessibilityElementsHidden={unseen}
      importantForAccessibility={unseen ? "no-hide-descendants" : "auto"}
      testID={testID}
    >
      {children}
    </View>
  );
}

/** The day picked so far, large over the month. */
function Headline({ text, styles: s, testID }: {
  text: string;
  styles: ReturnType<typeof makeStyles>;
  testID: string;
}) {
  return (
    <Text style={s.headline} accessibilityLiveRegion="polite" testID={testID}>
      {text}
    </Text>
  );
}

/** Where "No date" sits: in the last week's free cells, on a row of its own, or nowhere. */
type NoneSpot = "inline" | "row" | null;

/** The column of the month's last day in its last week. */
function lastColumnOf(weeks: (number | null)[][]): number {
  return (weeks[weeks.length - 1] ?? []).reduce<number>((last, day, column) => (day != null ? column : last), -1);
}

/** "September 2026", which opens the years, and the arrows to the months either side. */
function MonthHeader({ label, years, onToggleYears, onMonth, styles: s, testID }: {
  label: string;
  years: boolean;
  onToggleYears: () => void;
  onMonth: (delta: number) => void;
  styles: ReturnType<typeof makeStyles>;
  testID: string;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <View style={s.monthRow}>
      <Pressable
        onPress={() => {
          selection();
          onToggleYears();
        }}
        style={({ pressed }) => [s.monthButton, pressed && s.pressed]}
        accessibilityRole="button"
        accessibilityLabel={`${label}, ${t("picker.choose_year")}`}
        accessibilityState={{ expanded: years }}
        testID={`${testID}-years-toggle`}
      >
        <Text style={s.monthText}>{label}</Text>
        <Icon name={years ? "chevron-up" : "chevron-down"} size={IconSize.xs} color={theme.textSecondary} />
      </Pressable>
      {years ? null : (
        <View style={s.arrows}>
          <IconButton
            name="chevron-left"
            onPress={() => onMonth(-1)}
            color={theme.textSecondary}
            accessibilityLabel={t("picker.previous_month")}
            testID={`${testID}-previous`}
          />
          <IconButton
            name="chevron-right"
            onPress={() => onMonth(1)}
            color={theme.textSecondary}
            accessibilityLabel={t("picker.next_month")}
            testID={`${testID}-next`}
          />
        </View>
      )}
    </View>
  );
}

/** The weekday letters and the month's weeks, with "No date" after its last day. */
function MonthDays({
  weeks, weekStart, cell, draft, shown, today, browse, noneOn, noneSpot, noneChoice, onPick, styles: s, testID,
}: {
  weeks: (number | null)[][];
  weekStart: Weekday;
  cell: number;
  draft: Date;
  shown: YearMonth;
  today: Date;
  browse: Props["browse"];
  noneOn: boolean;
  noneSpot: NoneSpot;
  noneChoice: ReactNode;
  onPick: (date: Date) => void;
  styles: ReturnType<typeof makeStyles>;
  testID: string;
}) {
  // Cached formatters: the 14 labels cost microseconds, and a change of language or
  // clock (a re-render) redraws them.
  const weekdays = weekdayLabels(weekStart);
  const lastWeek = weeks.length - 1;
  const lastColumn = lastColumnOf(weeks);
  return (
    <>
      <View style={s.week}>
        {weekdays.map((day, index) => (
          <View key={index} style={[s.cellBox, { width: cell, height: cell }]}>
            <Text style={s.weekday} accessibilityLabel={day.long}>
              {day.narrow}
            </Text>
          </View>
        ))}
      </View>
      {weeks.map((week, row) => (
        <View key={row} style={s.week}>
          {week.map((day, column) => {
            // No date in the free cells after the month's last day, when they hold it.
            if (noneSpot === "inline" && row === lastWeek && column > lastColumn) {
              return column === lastColumn + 1 ? (
                <View key="none" style={[s.noneCell, { width: cell * (6 - lastColumn), height: DAY_ROW }]}>
                  {noneChoice}
                </View>
              ) : null;
            }
            if (day == null) return <View key={column} style={{ width: cell, height: DAY_ROW }} />;
            const date = withDay(draft, shown, day);
            return (
              <DayCell
                key={column}
                date={date}
                cell={cell}
                selected={!noneOn && isSameDay(date, draft)}
                isToday={isSameDay(date, today)}
                mark={browse?.marked(date) ? browse.markedLabel : undefined}
                onPick={onPick}
                styles={s}
                testID={`${testID}-day-${day}`}
              />
            );
          })}
        </View>
      ))}
      {noneSpot === "row" ? <View style={[s.noneCell, { height: DAY_ROW }]}>{noneChoice}</View> : null}
    </>
  );
}

/** One day: a circle `cell` across, drawn in the middle of a target the week's full height. */
function DayCell({
  date,
  cell,
  selected,
  isToday,
  mark,
  onPick,
  styles: s,
  testID,
}: {
  date: Date;
  cell: number;
  selected: boolean;
  isToday: boolean;
  /** Spoken for a day with a dot under it. */
  mark?: string;
  onPick: (date: Date) => void;
  styles: ReturnType<typeof makeStyles>;
  testID: string;
}) {
  const { t } = useTranslation();
  const spoken = formatDate(date, "fullDate");
  return (
    <Pressable
      onPress={() => {
        selection();
        onPick(date);
      }}
      style={[s.day, { width: cell, height: DAY_ROW }]}
      accessibilityRole="button"
      accessibilityLabel={[isToday && t("picker.today"), spoken, mark].filter(Boolean).join(", ")}
      accessibilityState={{ selected }}
      testID={testID}
    >
      <View
        style={[
          s.day,
          { width: cell, height: cell, borderRadius: cell / 2 },
          isToday && !selected && s.dayToday,
          selected && s.daySelected,
        ]}
      >
        <Text
          style={[
            s.dayText,
            isToday && s.dayTextToday,
            selected && s.dayTextSelected,
          ]}
          maxFontSizeMultiplier={DYNAMIC_TYPE_PICKER_MAX}
        >
          {date.getDate()}
        </Text>
        {mark ? <View style={[s.mark, selected && s.markSelected]} testID={`${testID}-mark`} /> : null}
      </View>
    </Pressable>
  );
}

function YearGrid({
  selected,
  current,
  years,
  onPick,
  styles: s,
  testID,
}: {
  selected: number;
  current: number;
  years: number[];
  onPick: (year: number) => void;
  styles: ReturnType<typeof makeStyles>;
  testID: string;
}) {
  const rows = useMemo(() => {
    const out: number[][] = [];
    for (let i = 0; i < years.length; i += 3) out.push(years.slice(i, i + 3));
    return out;
  }, [years]);
  const selectedRow = Math.max(0, rows.findIndex((row) => row.includes(selected)));
  const list = useRef<ScrollViewInstance>(null);
  const placed = useRef(false);
  const top = Math.max(0, selectedRow - 2) * YEAR_ROW;

  // Not a FlatList: the browsing card scrolls around it, which a FlatList may not sit in.
  return (
    <ScrollView
      ref={list}
      nestedScrollEnabled
      keyboardShouldPersistTaps="handled"
      contentOffset={{ x: 0, y: top }}
      // Android can drop the opening offset, set before the rows are laid out.
      onContentSizeChange={() => {
        if (placed.current) return;
        placed.current = true;
        list.current?.scrollTo({ y: top, animated: false });
      }}
      showsVerticalScrollIndicator={false}
      testID={`${testID}-list`}
    >
      {rows.map((row) => (
        <View key={row[0]} style={s.yearRow}>
          {row.map((year) => {
            const isSelected = year === selected;
            return (
              <Pressable
                key={year}
                onPress={() => onPick(year)}
                hitSlop={{ top: 4, bottom: 4 }}
                style={[s.year, year === current && !isSelected && s.yearCurrent, isSelected && s.yearSelected]}
                accessibilityRole="button"
                accessibilityState={{ selected: isSelected }}
                testID={`${testID}-${year}`}
              >
                <Text
                  style={[s.yearText, isSelected && s.yearTextSelected]}
                  maxFontSizeMultiplier={DYNAMIC_TYPE_PICKER_MAX}
                >
                  {year}
                </Text>
              </Pressable>
            );
          })}
        </View>
      ))}
    </ScrollView>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    headline: { ...Type.display, ...Weight.regular, color: t.text, marginTop: Space.xs },
    unseen: { opacity: 0 },
    noneCell: { alignItems: "center", justifyContent: "center" },
    footer: {
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: t.separator,
      paddingTop: Space.xs,
    },
    divider: {
      height: StyleSheet.hairlineWidth,
      backgroundColor: t.separator,
      marginHorizontal: -Space.lg,
      marginTop: Space.sm,
    },
    monthRow: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      marginTop: Space.xs,
      minHeight: Space.minTouch,
    },
    monthButton: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xxs,
      minHeight: Space.minTouch,
      paddingHorizontal: Space.xs,
      marginLeft: -Space.xs,
      borderRadius: Radius.full,
    },
    pressed: { backgroundColor: t.pressed },
    monthText: { ...Type.label, ...Weight.semibold, color: t.textSecondary },
    arrows: { flexDirection: "row", marginRight: -Space.sm },
    week: { flexDirection: "row", justifyContent: "space-between" },
    cellBox: { alignItems: "center", justifyContent: "center" },
    weekday: { ...Type.caption, color: t.textSecondary },
    day: { alignItems: "center", justifyContent: "center" },
    dayToday: { borderWidth: 1, borderColor: t.primary },
    daySelected: { backgroundColor: t.primary },
    dayText: { ...Type.secondary, color: t.text, fontVariant: ["tabular-nums"] },
    dayTextToday: { color: t.primary },
    dayTextSelected: { color: t.onPrimary, ...Weight.semibold },
    mark: {
      position: "absolute",
      bottom: Space.xxs,
      width: 4,
      height: 4,
      borderRadius: Radius.full,
      backgroundColor: t.primary,
    },
    markSelected: { backgroundColor: t.onPrimary },
    yearRow: { height: YEAR_ROW, flexDirection: "row", justifyContent: "space-around", alignItems: "center" },
    year: {
      width: 72,
      height: 36,
      borderRadius: Radius.full,
      alignItems: "center",
      justifyContent: "center",
    },
    yearCurrent: { borderWidth: 1, borderColor: t.primary },
    yearSelected: { backgroundColor: t.primary },
    yearText: { ...Type.secondary, color: t.text },
    yearTextSelected: { color: t.onPrimary, ...Weight.semibold },
  });
}
