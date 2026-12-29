import { useEffect } from "react";
import { Text } from "react-native";
import { fireEvent, render, within } from "@testing-library/react-native";

import { FormSheet } from "../FormSheet";

jest.mock("@/lib/theme/colorScheme", () => ({ useResolvedColorScheme: () => "light" }));

const props = { visible: true, title: "Rename chat", onClose: jest.fn(), onSave: jest.fn() };

it("puts Cancel, the title and Save under the fields, outside what scrolls", async () => {
  const view = await render(<FormSheet {...props} pinned={<Text>note</Text>}><Text>field</Text></FormSheet>);
  const shown = JSON.stringify(view.toJSON());
  const at = ["field", "note", "common.cancel", "Rename chat", "common.save"].map((word) => shown.lastIndexOf(`"${word}"`));
  expect(at).toEqual([...at].sort((a, b) => a - b));
  const scroll = within(view.getByTestId("app-sheet-scroll"));
  expect(scroll.getByText("field")).toBeTruthy();
  expect(scroll.queryByTestId("sheet-form-save")).toBeNull();
});

it("saves nothing while there is nothing to save, but still closes", async () => {
  const view = await render(<FormSheet {...props} saveDisabled><Text>field</Text></FormSheet>);
  await fireEvent.press(view.getByTestId("sheet-form-save"));
  expect(props.onSave).not.toHaveBeenCalled();
  await fireEvent.press(view.getByTestId("sheet-form-cancel"));
  expect(props.onClose).toHaveBeenCalledTimes(1);
});

it("keeps the fields mounted, and their keyboard up, when a save starts", async () => {
  const mounted = jest.fn();
  const Field = () => { useEffect(() => { mounted(); }, []); return <Text>field</Text>; };
  const view = await render(<FormSheet {...props}><Field /></FormSheet>);
  await view.rerender(<FormSheet {...props} saving><Field /></FormSheet>);
  expect(mounted).toHaveBeenCalledTimes(1);
});
