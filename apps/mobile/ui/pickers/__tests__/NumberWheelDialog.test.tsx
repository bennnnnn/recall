import { act, fireEvent, render, within } from "@testing-library/react-native";
import { ScrollView } from "react-native";

import { Space } from "@/lib/theme/space";

import { NumberWheelDialog } from "../NumberWheelDialog";

const ROW = Space.minTouch;
const hidden = { includeHiddenElements: true };

async function open(props: Partial<React.ComponentProps<typeof NumberWheelDialog>> = {}) {
  const onConfirm = jest.fn();
  const onNone = jest.fn();
  const dialog = (visible = true) => (
    <NumberWheelDialog
      visible={visible}
      title="Age"
      value={54}
      min={13}
      max={120}
      none={{ label: "Not set", onConfirm: onNone }}
      onConfirm={onConfirm}
      onCancel={jest.fn()}
      {...props}
    />
  );
  const view = await render(dialog());
  const wheel = () => view.getByTestId("number-wheel-wheel", hidden);
  return {
    view, wheel, onConfirm, onNone,
    show: (visible: boolean) => view.rerender(dialog(visible)),
    now: () => wheel().props.accessibilityValue.now as number,
    spinTo: (n: number) =>
      fireEvent.scroll(view.getByTestId("number-wheel-wheel-scroll", hidden), {
        nativeEvent: { contentOffset: { x: 0, y: (n - 13) * ROW } },
      }),
    drag: () => fireEvent(view.getByTestId("number-wheel-wheel-scroll", hidden), "scrollBeginDrag"),
    step: (actionName: "increment" | "decrement") =>
      fireEvent(wheel(), "accessibilityAction", { nativeEvent: { actionName } }),
    press: (id: string) => fireEvent.press(view.getByTestId(`number-wheel-${id}`, hidden)),
  };
}

it("saves the number the wheel stops on", async () => {
  const { spinTo, now, press, onConfirm } = await open();
  await spinTo(30);
  expect(now()).toBe(30);
  await press("save");
  expect(onConfirm).toHaveBeenCalledWith(30);
});

it("steps for a screen reader, and stops at each end", async () => {
  const { wheel, step, now } = await open({ value: 119 });
  // One adjustable value: no stop on each number.
  expect(wheel().props).toMatchObject({ accessible: true, accessibilityRole: "adjustable" });
  expect(within(wheel()).queryAllByRole("button", hidden)).toEqual([]);
  await step("increment");
  await step("increment");
  expect(now()).toBe(120);
  await step("decrement");
  expect(now()).toBe(119);
});

it("closes as it opened when the save takes its none choice away", async () => {
  const { view } = await open();
  // "Not set" saved: the caller has no value left to unset while the card fades out.
  await view.rerender(
    <NumberWheelDialog visible={false} title="Age" value={54} min={13} max={120} onConfirm={jest.fn()} onCancel={jest.fn()} />,
  );
  expect(view.getByText("Not set", hidden)).toBeTruthy();
});

it("stops at the lowest number", async () => {
  const { step, now } = await open({ value: 13 });
  await step("decrement");
  expect(now()).toBe(13);
});

it("saves none, until the wheel is spun or its number tapped", async () => {
  const { view, drag, spinTo, step, press, onConfirm, onNone } = await open();
  await press("none");
  await press("save");
  expect(onNone).toHaveBeenCalledTimes(1);

  // The number in the middle does not move when tapped: the tap alone picks it.
  await fireEvent.press(view.getByText("54", hidden));
  await press("save");
  expect(onConfirm).toHaveBeenLastCalledWith(54);

  await press("none");
  await drag();
  await spinTo(55);
  await press("save");
  expect(onConfirm).toHaveBeenLastCalledWith(55);

  await press("none");
  await step("increment");
  await press("save");
  expect(onConfirm).toHaveBeenLastCalledWith(56);
  expect(onNone).toHaveBeenCalledTimes(1);
});

it("saves none picked while the wheel is still turning", async () => {
  const { drag, spinTo, now, press, onConfirm, onNone } = await open();
  await drag();
  await spinTo(60);
  await press("none");
  await spinTo(63); // the flick runs on
  await press("save");
  expect(onNone).toHaveBeenCalledTimes(1);
  expect(onConfirm).not.toHaveBeenCalled();
  expect(now()).toBe(63); // the wheel says where it stands
});

it("opens on its number once more when the rows are laid out, and never again", async () => {
  // Android can drop the offset the wheel opens with.
  const { view, spinTo, now } = await open();
  const scrollTo = jest.spyOn(ScrollView.prototype as { scrollTo: (to: object) => void }, "scrollTo");
  scrollTo.mockClear(); // the double is shared by the file's tests
  const laidOut = () => fireEvent(view.getByTestId("number-wheel-wheel-scroll", hidden), "contentSizeChange", 300, 5000);
  await laidOut();
  expect(scrollTo).toHaveBeenCalledWith({ y: (54 - 13) * ROW, animated: false });
  await spinTo(30);
  await laidOut();
  expect(scrollTo.mock.calls).toEqual([[{ y: (54 - 13) * ROW, animated: false }]]);
  expect(now()).toBe(30);
  scrollTo.mockRestore();
});

it("spins to a number tapped away from the middle, and saves it", async () => {
  const { view, press, onConfirm } = await open();
  const scrollTo = jest.spyOn(ScrollView.prototype as { scrollTo: (to: object) => void }, "scrollTo");
  await fireEvent.press(view.getByText("56", hidden));
  const to = scrollTo.mock.lastCall?.[0] as { y: number };
  expect(to).toEqual({ y: (56 - 13) * ROW, animated: true });
  await fireEvent.scroll(view.getByTestId("number-wheel-wheel-scroll", hidden), { nativeEvent: { contentOffset: { x: 0, y: to.y } } });
  await press("save");
  expect(onConfirm).toHaveBeenCalledWith(56);
  scrollTo.mockRestore();
});

it("starts the wheel over when opened again before it has slid away", async () => {
  const { view, spinTo, show, now } = await open();
  await spinTo(30);
  const before = view.getByTestId("number-wheel-wheel-scroll", hidden);
  await act(async () => { show(false); });
  await act(async () => { show(true); });
  expect(now()).toBe(54);
  const after = view.getByTestId("number-wheel-wheel-scroll", hidden);
  expect(after).not.toBe(before);
  expect(after.props.contentOffset).toEqual({ x: 0, y: (54 - 13) * ROW });
});
