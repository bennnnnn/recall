import type { ComponentProps } from "react";
import { fireEvent, render, within, type RenderResult } from "@testing-library/react-native";
import { ScrollView, StyleSheet, Text } from "react-native";

import { touchTargetHeight } from "@/lib/__tests__/support/touchTarget";
import { yearRange } from "@/lib/datetime/calendarGrid";
import { refreshPhoneClock } from "@/lib/datetime/format";
import type { Weekday } from "@/lib/datetime/phoneClock";
import { DatePickerDialog } from "../DatePickerDialog";

jest.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "en-US" } }),
}));
/** The phone's First Day of Week; undefined: a build that cannot read it. */
let mockWeekStart: Weekday | undefined;
jest.mock("@/lib/datetime/phoneClock", () => {
  const actual = jest.requireActual<typeof import("@/lib/datetime/phoneClock")>("@/lib/datetime/phoneClock");
  return { ...actual, readPhoneClock: () => ({ ...actual.readPhoneClock(), weekStart: mockWeekStart }) };
});

function setPhoneWeekStart(weekStart: Weekday | undefined): void {
  mockWeekStart = weekStart;
  refreshPhoneClock();
}

afterEach(() => setPhoneWeekStart(undefined));

const hidden = { includeHiddenElements: true };
const parts = (date: Date) => [
  date.getFullYear(),
  date.getMonth(),
  date.getDate(),
  date.getHours(),
  date.getMinutes(),
];

type Asking = Extract<ComponentProps<typeof DatePickerDialog>, { browse?: undefined }>;

async function open(props: Partial<Asking> = {}) {
  const onConfirm = jest.fn();
  const onCancel = jest.fn();
  const view = await render(
    <DatePickerDialog
      visible
      value={new Date(2026, 8, 26, 8, 30)}
      onConfirm={onConfirm}
      onCancel={onCancel}
      {...props}
    />,
  );
  return { view, onConfirm, onCancel };
}

/** The weekday column headers, left to right. */
function weekdayHeaders(view: RenderResult): string[] {
  return within(view.getByTestId("date-picker-month", hidden))
    .getAllByLabelText(/^[A-Z][a-z]+day$/, hidden)
    .map((node) => node.props.accessibilityLabel as string);
}

describe("DatePickerDialog", () => {
  it("starts the week on the phone's First Day of Week, and on a new one while it stays open", async () => {
    setPhoneWeekStart(1);
    const { view } = await open();
    expect(weekdayHeaders(view)).toEqual(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]);

    // Changed in Settings: the clock is read again and the view re-renders (DATE_FORMAT_CHANGED).
    setPhoneWeekStart(6);
    await view.rerender(
      <DatePickerDialog visible value={new Date(2026, 8, 26, 8, 30)} onConfirm={jest.fn()} onCancel={jest.fn()} />,
    );
    expect(weekdayHeaders(view)[0]).toBe("Saturday");
  });

  it("opens on the value's month with the day selected", async () => {
    const { view } = await open();
    expect(view.getByText("September 2026", hidden)).toBeTruthy();
    expect(view.getByTestId("date-picker-headline", hidden)).toHaveTextContent("Sat, Sep 26");
    expect(view.getByTestId("date-picker-day-26", hidden).props.accessibilityState).toEqual({ selected: true });
  });

  // A day's circle alone was the target: 40pt, 32pt on a narrow phone.
  it("makes each day a 44pt target around a circle that keeps its size", async () => {
    const { view } = await open();
    const day = view.getByTestId("date-picker-day-26", hidden);
    expect(touchTargetHeight(day)).toBeGreaterThanOrEqual(44);
    const circle = day.children[0] as typeof day;
    expect(StyleSheet.flatten(circle.props.style)).toEqual(
      expect.objectContaining({ width: 40, height: 40, borderRadius: 20 }),
    );
  });

  it("draws its footer under the days, given the day picked so far", async () => {
    const footer = jest.fn((draft: Date) => <Text testID="footer-day">{String(draft.getDate())}</Text>);
    const { view } = await open({ footer });
    expect(view.getByTestId("footer-day", hidden)).toHaveTextContent("26");
    await fireEvent.press(view.getByTestId("date-picker-day-3", hidden));
    expect(view.getByTestId("footer-day", hidden)).toHaveTextContent("3");
  });

  it("with a footer, ends the month at its last week, so the footer follows the last day", async () => {
    const heightOf = (view: RenderResult) =>
      StyleSheet.flatten(view.getByTestId("date-picker-month", hidden).parent?.props.style).height as number;
    // September 2026 fills five weeks (Sunday first).
    setPhoneWeekStart(0);
    const plain = await open();
    const sixWeeks = heightOf(plain.view);
    await plain.view.unmount();
    const withFooter = await open({ footer: () => <Text>rows</Text> });
    expect(heightOf(withFooter.view)).toBeLessThan(sixWeeks);
  });

  it("has a No date switch: words at first; on, no day selected and OK answers none; the window stays open", async () => {
    const onNone = jest.fn();
    const { view, onConfirm, onCancel } = await open({ none: { label: "No date", onConfirm: onNone } });
    const sw = () => view.getByTestId("date-picker-none", hidden);
    expect(sw()).toHaveTextContent("No date");
    await fireEvent.press(sw());
    expect(onCancel).not.toHaveBeenCalled();
    expect(view.getByTestId("date-picker-headline", hidden)).toHaveTextContent("No date");
    expect(view.getByTestId("date-picker-day-26", hidden).props.accessibilityState).toMatchObject({ selected: false });
    await fireEvent.press(view.getByTestId("date-picker-ok", hidden));
    expect(onNone).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("puts No date in the free cells right after the month's last day", async () => {
    // September 2026 ends on a Wednesday (Sunday first): three cells free after the 30th.
    setPhoneWeekStart(0);
    const { view } = await open({ none: { label: "No date", onConfirm: jest.fn() } });
    const lastDay = view.getByTestId("date-picker-day-30", hidden);
    const chip = view.getByTestId("date-picker-none", hidden);
    const rowOf = (node: typeof chip) => {
      let at: typeof chip | null = node;
      while (at && StyleSheet.flatten(at.props.style ?? {}).flexDirection !== "row") at = at.parent;
      return at;
    };
    expect(rowOf(chip.parent!)).toBe(rowOf(lastDay));
  });

  it("gives No date its own row when the last week has too little room", async () => {
    // October 2026 ends on a Saturday (Sunday first): no cell free after the 31st.
    setPhoneWeekStart(0);
    const { view } = await open({ value: new Date(2026, 9, 10), none: { label: "No date", onConfirm: jest.fn() } });
    const lastDay = view.getByTestId("date-picker-day-31", hidden);
    const chip = view.getByTestId("date-picker-none", hidden);
    let row: typeof chip | null = lastDay;
    while (row && StyleSheet.flatten(row.props.style ?? {}).flexDirection !== "row") row = row.parent;
    expect(row?.queryAll((node) => node === chip)).toHaveLength(0);
    expect(chip).toBeTruthy();
  });

  it("turns No date off again when it is tapped twice, or a day is tapped", async () => {
    const onNone = jest.fn();
    const { view, onConfirm } = await open({ none: { label: "No date", onConfirm: onNone } });
    await fireEvent.press(view.getByTestId("date-picker-none", hidden));
    await fireEvent.press(view.getByTestId("date-picker-none", hidden));
    expect(view.getByTestId("date-picker-headline", hidden)).toHaveTextContent("Sat, Sep 26");
    await fireEvent.press(view.getByTestId("date-picker-none", hidden));
    await fireEvent.press(view.getByTestId("date-picker-day-3", hidden));
    await fireEvent.press(view.getByTestId("date-picker-ok", hidden));
    expect(onNone).not.toHaveBeenCalled();
    expect(parts(onConfirm.mock.calls[0][0])).toEqual([2026, 8, 3, 8, 30]);
  });

  it("returns the picked day with the original time of day", async () => {
    const { view, onConfirm } = await open();
    await fireEvent.press(view.getByTestId("date-picker-day-3", hidden));
    expect(view.getByTestId("date-picker-headline", hidden)).toHaveTextContent("Thu, Sep 3");
    await fireEvent.press(view.getByTestId("date-picker-ok", hidden));
    expect(parts(onConfirm.mock.calls[0][0])).toEqual([2026, 8, 3, 8, 30]);
  });

  it("moves between months with the arrows", async () => {
    const { view, onConfirm } = await open();
    await fireEvent.press(view.getByTestId("date-picker-next", hidden));
    expect(view.getByText("October 2026", hidden)).toBeTruthy();
    await fireEvent.press(view.getByTestId("date-picker-day-1", hidden));
    await fireEvent.press(view.getByTestId("date-picker-previous", hidden));
    await fireEvent.press(view.getByTestId("date-picker-previous", hidden));
    expect(view.getByText("August 2026", hidden)).toBeTruthy();
    await fireEvent.press(view.getByTestId("date-picker-ok", hidden));
    expect(parts(onConfirm.mock.calls[0][0])).toEqual([2026, 9, 1, 8, 30]);
  });

  it("jumps to another year from the year list", async () => {
    const { view, onConfirm } = await open();
    await fireEvent.press(view.getByTestId("date-picker-years-toggle", hidden));
    expect(view.getByTestId("date-picker-year-2026", hidden).props.accessibilityState).toEqual({ selected: true });
    expect(view.queryByTestId("date-picker-next", hidden)).toBeNull();
    await fireEvent.press(view.getByTestId("date-picker-year-2030", hidden));
    expect(view.getByText("September 2030", hidden)).toBeTruthy();
    await fireEvent.press(view.getByTestId("date-picker-day-14", hidden));
    await fireEvent.press(view.getByTestId("date-picker-ok", hidden));
    expect(parts(onConfirm.mock.calls[0][0])).toEqual([2030, 8, 14, 8, 30]);
  });

  it("opens the years two rows above the picked one", async () => {
    const { view } = await open(); // September 2026
    await fireEvent.press(view.getByTestId("date-picker-years-toggle", hidden));
    const row = Math.floor(yearRange(2026).indexOf(2026) / 3);
    expect(row).toBeGreaterThan(2);
    expect(view.getByTestId("date-picker-year-list", hidden).props.contentOffset).toEqual({ x: 0, y: (row - 2) * 52 });
  });

  it("goes there again once the rows are laid out, and only once", async () => {
    const scrollTo = jest.spyOn(ScrollView.prototype, "scrollTo").mockImplementation(() => undefined);
    try {
      const { view } = await open();
      await fireEvent.press(view.getByTestId("date-picker-years-toggle", hidden));
      const list = view.getByTestId("date-picker-year-list", hidden);
      await fireEvent(list, "contentSizeChange", 300, 4000);
      expect(scrollTo.mock.calls).toEqual([[{ ...list.props.contentOffset, x: undefined, animated: false }]]);
      await fireEvent(list, "contentSizeChange", 300, 4000); // the reader has scrolled since
      expect(scrollTo).toHaveBeenCalledTimes(1);
    } finally {
      scrollTo.mockRestore();
    }
  });

  // The picker built a formatter for each day cell's spoken date: 99 to open, 32 per
  // re-render. Its labels now come from the shared cache.
  it("opens with a few date formatters and draws again with none", async () => {
    const built = jest.spyOn(Intl, "DateTimeFormat");
    try {
      const { view } = await open({ value: new Date(2027, 2, 9, 8, 30) });
      expect(built.mock.calls.length).toBeLessThanOrEqual(6);
      built.mockClear();
      await fireEvent.press(view.getByTestId("date-picker-day-3", hidden));
      expect(built).not.toHaveBeenCalled();
    } finally {
      built.mockRestore();
    }
  });

  it("keeps the day picked when the caller's own value changes under it", async () => {
    const { view, onConfirm } = await open();
    await fireEvent.press(view.getByTestId("date-picker-day-3", hidden));
    await view.rerender(
      <DatePickerDialog visible value={new Date(2026, 9, 9, 8, 30)} onConfirm={onConfirm} onCancel={jest.fn()} />,
    );
    await fireEvent.press(view.getByTestId("date-picker-ok", hidden));
    expect(parts(onConfirm.mock.calls[0][0])).toEqual([2026, 8, 3, 8, 30]);
  });

  it("for looking only, says each month and year shown, marks days, and has only Close", async () => {
    const browse = { title: "Chats", onMonth: jest.fn(), marked: (date: Date) => date.getDate() === 4, markedLabel: "has chats" };
    const onCancel = jest.fn();
    const view = await render(
      <DatePickerDialog visible value={new Date(2026, 8, 26)} browse={browse} onCancel={onCancel} />,
    );
    expect(view.queryByTestId("date-picker-headline", hidden)).toBeNull();
    expect(view.queryByTestId("date-picker-ok", hidden)).toBeNull();
    const dot = () => StyleSheet.flatten(view.getByTestId("date-picker-day-4-mark", hidden).props.style);
    expect(view.queryByTestId("date-picker-day-5-mark", hidden)).toBeNull();
    const unpicked = dot().backgroundColor;
    await fireEvent.press(view.getByTestId("date-picker-day-4", hidden));
    expect(dot().backgroundColor).not.toBe(unpicked); // seen on the picked day's own colour
    await fireEvent.press(view.getByTestId("date-picker-next", hidden));
    await fireEvent.press(view.getByTestId("date-picker-years-toggle", hidden));
    await fireEvent.press(view.getByTestId("date-picker-year-2027", hidden));
    expect(browse.onMonth.mock.calls.map(([shown]) => shown)).toEqual([{ year: 2026, month: 9 }, { year: 2027, month: 9 }]);
    await fireEvent.press(view.getByTestId("date-picker-close", hidden));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("cancels without a value", async () => {
    const { view, onConfirm, onCancel } = await open();
    await fireEvent.press(view.getByTestId("date-picker-day-3", hidden));
    await fireEvent.press(view.getByTestId("date-picker-cancel", hidden));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
