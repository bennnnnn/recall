import { fireEvent, render } from "@testing-library/react-native";
import { View } from "react-native";

import { selection } from "@/lib/haptics";
import { lightTheme } from "@/lib/theme/colors";
import { Weight } from "@/lib/theme/type";
import { ListGroup, ListSeparator } from "../ListGroup";
import { ListRow } from "../ListRow";

jest.mock("@/lib/haptics", () => ({ selection: jest.fn() }));

describe("ListRow", () => {
  // A disliked reply's reasons: one choice of several, read as a radio that is checked or not.
  it("reads a radio row as checked or not, and plays its haptic", async () => {
    const onPress = jest.fn();
    const view = await render(
      <View accessibilityRole="radiogroup">
        <ListRow appearance="plain" title="Too long" radioChecked onPress={jest.fn()} />
        <ListRow appearance="plain" title="Something else" radioChecked={false} onPress={onPress} />
      </View>,
    );
    const [chosen, other] = view.getAllByRole("radio");
    expect(chosen?.props.accessibilityState).toMatchObject({ checked: true });
    expect(other?.props.accessibilityState).toMatchObject({ checked: false });
    expect(other?.props.accessibilityState.selected).toBeUndefined();
    await fireEvent.press(view.getByText("Something else"));
    expect(onPress).toHaveBeenCalledTimes(1);
    expect(selection).toHaveBeenCalledTimes(1);
  });

  it("opens from a grouped row with its value under the title", async () => {
    const onPress = jest.fn();
    const view = await render(
      <ListGroup label="Experience">
        <ListRow icon="languages" title="Language" value="English" onPress={onPress} />
        <ListSeparator />
        <ListRow icon="palette" title="Appearance" value="System" onPress={jest.fn()} />
      </ListGroup>,
    );
    expect(view.getByRole("header", { name: "Experience" })).toBeTruthy();
    const row = view.getByRole("button", { name: "Language English" });
    expect(row).toHaveStyle({ minHeight: 56, backgroundColor: lightTheme.settingsSurface });
    await fireEvent.press(row);
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  // The drawer's To-do and Library read as navigation, in the chat titles' weight and ink.
  it("sets a strong row's title at medium weight in the text ink", async () => {
    const view = await render(
      <>
        <ListRow appearance="plain" title="To-do" strong onPress={jest.fn()} />
        <ListRow appearance="plain" title="Library" onPress={jest.fn()} />
      </>,
    );
    expect(view.getByText("To-do")).toHaveStyle({ ...Weight.medium, color: lightTheme.text });
    expect(view.getByText("Library")).toHaveStyle({ ...Weight.regular, color: lightTheme.text });
  });

  it("toggles as a switch from the whole row", async () => {
    const onSwitchChange = jest.fn();
    const view = await render(
      <ListRow title="Quiet hours" subtitle="Mute at night" switchValue={false} onSwitchChange={onSwitchChange} />,
    );
    const row = view.getByRole("switch", { name: "Quiet hours" });
    expect(row.props.accessibilityState).toEqual({ checked: false, disabled: false });
    await fireEvent.press(row);
    expect(onSwitchChange).toHaveBeenCalledWith(true);
  });

  // The off track was `border`: in dark mode the switch all but vanished (1.4:1 on its row).
  it("draws an off switch's track in switchOff, on iOS too, around a bg thumb", async () => {
    const view = await render(<ListRow title="Haptics" switchValue={false} onSwitchChange={jest.fn()} />);
    const row = view.getByRole("switch", { name: "Haptics" });
    const [track] = row.queryAll((node) => node.props.onTintColor !== undefined);
    expect(track!.props).toEqual(
      expect.objectContaining({
        tintColor: lightTheme.switchOff,
        onTintColor: lightTheme.primary,
        thumbTintColor: lightTheme.bg,
      }),
    );
    // iOS takes no colour for the off track but the switch's own background.
    expect(track).toHaveStyle({ backgroundColor: lightTheme.switchOff });
  });

  it("shows a spinner instead of the switch while saving", async () => {
    const view = await render(
      <ListRow title="Push" switchValue onSwitchChange={jest.fn()} busy />,
    );
    expect(view.queryByRole("switch")).toBeNull();
    expect(view.getByRole("progressbar")).toBeTruthy();
  });

  it("blocks presses while busy and reports it", async () => {
    const onPress = jest.fn();
    const view = await render(<ListRow title="Sign out" danger busy onPress={onPress} />);
    const row = view.getByRole("button");
    expect(row.props.accessibilityState).toEqual({ disabled: true, busy: true });
    await fireEvent.press(row);
    expect(onPress).not.toHaveBeenCalled();
  });

  it("puts a detail capsule on the right of a plain row", async () => {
    const view = await render(
      <ListRow appearance="plain" icon="clock" title="Time" detail="9:30 AM" detailStyle="pill" onPress={jest.fn()} />,
    );
    expect(view.getByText("9:30 AM")).toBeTruthy();
    expect(view.getByRole("button", { name: "Time 9:30 AM" })).toHaveStyle({ minHeight: 44 });
  });

  it("reads a still row with its own label and says when a popover row is open", async () => {
    const view = await render(
      <>
        <ListRow title="Plan" value="Pro" accessibilityLabel="Plan, Pro" />
        <ListRow title="Tone" value="Warm" expanded onPress={jest.fn()} />
      </>,
    );
    expect(view.getByLabelText("Plan, Pro")).toBeTruthy();
    expect(view.getByRole("button", { name: "Tone Warm" }).props.accessibilityState.expanded).toBe(true);
  });

  it("caps lines, cuts a file name in the middle and passes the touch to long press", async () => {
    const onLongPress = jest.fn();
    const view = await render(
      <ListRow
        appearance="plain"
        title="quarterly-report-final.pdf"
        subtitle="Trip planning"
        numberOfLines={1}
        ellipsizeMode="middle"
        onPress={jest.fn()}
        onLongPress={onLongPress}
        accessibilityLabel="quarterly-report-final.pdf"
        accessibilityActions={[{ name: "share", label: "Share" }]}
      />,
    );
    const title = view.getByText("quarterly-report-final.pdf");
    expect(title.props.numberOfLines).toBe(1);
    expect(title.props.ellipsizeMode).toBe("middle");
    expect(view.getByText("Trip planning").props.numberOfLines).toBe(1);
    const row = view.getByRole("button", { name: "quarterly-report-final.pdf" });
    expect(row.props.accessibilityActions).toEqual([{ name: "share", label: "Share" }]);
    await fireEvent(row, "longPress", { nativeEvent: { pageX: 5, pageY: 6 } });
    expect(onLongPress).toHaveBeenCalledWith({ nativeEvent: { pageX: 5, pageY: 6 } });
  });
});

describe("ListSeparator", () => {
  it("is a thin page-colored gap in a group and a 1pt inset line between plain rows", async () => {
    const view = await render(
      <View testID="separators">
        <ListSeparator />
        <ListSeparator appearance="plain" inset={92} />
      </View>,
    );
    const [grouped, plain] = view.getByTestId("separators").children.filter(
      (child) => typeof child !== "string",
    );
    expect(grouped).toHaveStyle({ height: 2, backgroundColor: lightTheme.bg });
    expect(plain).toHaveStyle({ height: 1, marginLeft: 92, backgroundColor: lightTheme.separator });
  });
});
