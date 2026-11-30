import { fireEvent, render } from "@testing-library/react-native";

import { NoValueChoice } from "../NoValueChoice";

jest.mock("@/ui/controls/Chip", () => ({
  Chip: (props: { label: string; onPress: () => void; selected?: boolean; muted?: boolean; testID?: string }) => {
    const { Pressable, Text } = jest.requireActual("react-native") as typeof import("react-native");
    return (
      <Pressable testID={props.testID} onPress={props.onPress}>
        <Text>{`chip:${props.label}:${props.selected ? "on" : "off"}:${props.muted ? "grey" : "plain"}`}</Text>
      </Pressable>
    );
  },
}));

it("is a grey chip while off", async () => {
  const onPress = jest.fn();
  const ui = await render(<NoValueChoice label="No date" selected={false} onPress={onPress} testID="none" />);
  expect(ui.getByText("chip:No date:off:grey")).toBeTruthy();
  await fireEvent.press(ui.getByTestId("none"));
  expect(onPress).toHaveBeenCalledTimes(1);
});

it("is a lit chip while on", async () => {
  const ui = await render(<NoValueChoice label="No date" selected onPress={jest.fn()} testID="none" />);
  expect(ui.getByText("chip:No date:on:grey")).toBeTruthy();
});
