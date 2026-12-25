import { StyleSheet } from "react-native";
import { render } from "@testing-library/react-native";

import { DrawerSectionHeading } from "@/features/chat/drawer/DrawerSectionHeading";

it.each([true, false])("keeps a month's room while chats are selected, when it does not open (first: %s)", async (first) => {
  const room = async (onOpenCalendar?: () => void) => {
    const view = await render(
      <DrawerSectionHeading title="October" first={first} opensOn={new Date(2026, 9, 31)} onOpenCalendar={onOpenCalendar} />);
    const { marginTop, paddingTop } = StyleSheet.flatten(view.getByRole("header").props.style);
    await view.unmount();
    return { marginTop, paddingTop };
  };
  expect(await room()).toEqual(await room(() => {}));
});
