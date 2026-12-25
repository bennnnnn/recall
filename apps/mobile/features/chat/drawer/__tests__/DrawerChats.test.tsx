import type { ComponentProps } from "react";
import { act, fireEvent, render } from "@testing-library/react-native";

import { DrawerChats } from "@/features/chat/drawer/DrawerChats";
import { setActiveChatIdGlobal } from "@/features/chat/drawer/drawer";

let mockOpen = true;
let mockChatId: string | undefined;
let mockBlur: () => void = () => {};
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("expo-router", () => {
  const { useEffect } = jest.requireActual<typeof import("react")>("react");
  return { useLocalSearchParams: () => ({ chatId: mockChatId }), useFocusEffect: (focus: () => () => void) => useEffect(() => { mockBlur = focus(); }, [focus]) };
});
jest.mock("@/contexts/DrawerContext", () => ({ useDrawerOpen: () => mockOpen }));
jest.mock("@/features/chat/drawer/DrawerChatFlashList", () => {
  const { Text } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    DrawerChatFlashList: ({ onOpenCalendar }: { onOpenCalendar: (day: Date) => void }) => (
      <Text onPress={() => onOpenCalendar(new Date(2026, 9, 20))}>October</Text>
    ),
  };
});
jest.mock("@/lib/api", () => ({
  api: { chatCalendar: async () => ({ days: { "2026-10-20": [{ id: "trip", title: "Seattle trip" }] } }) },
}));
jest.mock("@/contexts/accountSession", () => {
  const session = { account: "a", getToken: () => "tok" };
  return { useAccountSession: () => session };
});

const onOpenChat = jest.fn();
const drawer = () => <DrawerChats {...({ onOpenChat } as unknown as ComponentProps<typeof DrawerChats>)} />;

it("opens the calendar from a month's heading, and closes it with the drawer", async () => {
  const view = await render(drawer());
  expect(view.queryByTestId("chat-calendar-day-20")).toBeNull();
  await fireEvent.press(view.getByText("October"));
  expect(view.getByTestId("chat-calendar-day-20")).toBeTruthy();

  // A file shared into the app closes the drawer under it; the drawer opens again without it.
  mockOpen = false;
  await act(async () => { await view.rerender(drawer()); });
  mockOpen = true;
  await act(async () => { await view.rerender(drawer()); });
  expect(view.queryByTestId("chat-calendar-day-20")).toBeNull();
});

it("opens the chat tapped in the calendar, as a chat tapped in the drawer opens", async () => {
  mockOpen = true;
  const view = await render(drawer());
  await fireEvent.press(view.getByText("October"));
  await fireEvent.press(view.getByText("Seattle trip"));
  expect(onOpenChat).toHaveBeenCalledWith("trip");
});

it("closes the calendar when another screen comes over the drawer's", async () => {
  mockOpen = true;
  const view = await render(drawer());
  await fireEvent.press(view.getByText("October"));
  expect(view.getByTestId("chat-calendar-day-20")).toBeTruthy();
  await act(async () => mockBlur());
  expect(view.queryByTestId("chat-calendar-day-20")).toBeNull();
});

it.each([undefined, "b"])("closes the calendar when a tapped notification opens a chat over %s", async (open) => {
  mockOpen = true;
  mockChatId = open;
  const leave = setActiveChatIdGlobal(open ?? null);
  const view = await render(drawer());
  await fireEvent.press(view.getByText("October"));
  mockChatId = "pushed";
  await act(async () => { await view.rerender(drawer()); });
  expect(view.queryByTestId("chat-calendar-day-20")).toBeNull();
  leave();
});

it("keeps the calendar when the new chat behind it gets its id", async () => {
  mockOpen = true;
  mockChatId = undefined;
  const view = await render(drawer());
  await fireEvent.press(view.getByText("October"));
  const leave = setActiveChatIdGlobal("a");
  mockChatId = "a";
  await act(async () => { await view.rerender(drawer()); });
  expect(view.getByTestId("chat-calendar-day-20")).toBeTruthy();
  leave();
});
