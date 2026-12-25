import { act, fireEvent, render, waitFor } from "@testing-library/react-native";
import { StyleSheet, type ViewStyle } from "react-native";

import { ChatCalendar } from "@/features/chat/drawer/ChatCalendar";
import { publishChatChange, setChatTitleGenerating } from "@/features/chat/drawer/drawer";
import { invalidateChatListCache } from "@/features/chat/model/chatListCache";
import { emitAppEvent } from "@/lib/appEvents";
import { reportFailure } from "@/lib/sentry";
import { Space } from "@/lib/theme/space";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

const mockCalendar = jest.fn();
jest.mock("@/lib/api", () => ({ api: { chatCalendar: (...args: unknown[]) => mockCalendar(...args) } }));
jest.mock("@/contexts/accountSession", () => {
  const session = { account: "a", getToken: () => "tok" };
  return { useAccountSession: () => session };
});

let mockHeight = 1334;
jest.mock("react-native/Libraries/Utilities/useWindowDimensions", () => ({
  __esModule: true,
  default: () => ({ width: 375, height: mockHeight, scale: 2, fontScale: 1 }),
}));
let mockZone = "UTC";
jest.mock("@/lib/datetime/deviceTimezone", () => ({ getDeviceTimezone: () => mockZone }));

const chat = (id: string) => ({ id, title: `Title ${id}` });
const MONTHS: Record<string, unknown> = {
  "2026-10": { days: { "2026-10-12": [chat("a"), chat("b")], "2026-10-20": [chat("a")] } },
  "2026-09": { days: { "2026-09-03": [chat("c")] } },
};
const onOpenChat = jest.fn();
const onClose = jest.fn();
const calendar = (day: Date | null) => <ChatCalendar day={day} onOpenChat={onOpenChat} onClose={onClose} />;
const day = (view: Awaited<ReturnType<typeof render>>, n: number) => view.getByTestId(`chat-calendar-day-${n}`);

beforeEach(() => {
  jest.clearAllMocks();
  mockZone = "UTC";
  mockHeight = 1334;
  mockCalendar.mockImplementation(async (_token: string, month: string) => MONTHS[month] ?? { days: {} });
});

it("opens on the day it is given, dots the days written on, and lists a tapped day's chats", async () => {
  const view = await render(calendar(new Date(2026, 9, 20, 15)));
  await waitFor(() => expect(view.getByText("Title a")).toBeTruthy());
  expect(mockCalendar).toHaveBeenCalledTimes(1);
  expect(mockCalendar).toHaveBeenCalledWith("tok", "2026-10");
  expect(view.queryByText("Title b")).toBeNull();
  expect(day(view, 12).props.accessibilityLabel).toContain("drawer.calendar_marked");
  expect(day(view, 13).props.accessibilityLabel).not.toContain("drawer.calendar_marked");
  expect(view.getByTestId("chat-calendar-day-12-mark")).toBeTruthy();
  expect(view.queryByTestId("chat-calendar-day-13-mark")).toBeNull();

  const list = view.getByTestId("chat-calendar-chats");
  await fireEvent.press(day(view, 12));
  expect(view.getByTestId("chat-calendar-chats")).not.toBe(list); // a new list, at its top
  await fireEvent.press(view.getByText("Title b"));
  expect(onOpenChat).toHaveBeenCalledWith("b");
  expect(onClose).toHaveBeenCalled();
});

it.each([[667, 1.5], [844, 3]])("gives the chats less room on a short screen (%i tall)", async (height, rows) => {
  mockHeight = height;
  const view = await render(calendar(new Date(2026, 9, 20)));
  expect(view.getByTestId("chat-calendar-room")).toHaveStyle({ height: Space.minTouch * rows });
});

it("scrolls, its years too, and keeps the chats' room under them", async () => {
  const view = await render(calendar(new Date(2026, 9, 20)));
  expect(view.getByTestId("app-dialog-scroll")).toBeTruthy();
  await fireEvent.press(view.getByTestId("chat-calendar-years-toggle"));
  expect(view.getByTestId("app-dialog-scroll")).toBeTruthy();
  expect(view.getByTestId("chat-calendar-year-2026")).toBeTruthy();
  // The chats' room is still there, unseen: the card keeps its height.
  expect(view.queryByTestId("chat-calendar-footer")).toBeNull();
  expect(view.getByTestId("chat-calendar-footer", { includeHiddenElements: true })).toBeTruthy();
});

it("keeps six weeks' room under a month of five, so the card stays still", async () => {
  const view = await render(calendar(new Date(2026, 9, 20))); // October 2026: five weeks
  const room = () => {
    for (let at = view.getByTestId("chat-calendar-month").parent; at; at = at.parent) {
      const { height } = StyleSheet.flatten(at.props.style as ViewStyle) ?? {};
      if (typeof height === "number") return height;
    }
  };
  const five = room();
  await fireEvent.press(view.getByTestId("chat-calendar-previous"));
  await fireEvent.press(view.getByTestId("chat-calendar-previous")); // August 2026: six
  expect(room()).toBe(five);
  expect(five).toBeGreaterThan(Space.minTouch * 6);
});

it("says when a day or a month has no chats, and reads each month once", async () => {
  const view = await render(calendar(new Date(2026, 9, 20)));
  await waitFor(() => expect(view.getByText("Title a")).toBeTruthy());
  await fireEvent.press(day(view, 13));
  expect(view.getByText("drawer.calendar_empty_day")).toBeTruthy();

  await fireEvent.press(view.getByTestId("chat-calendar-previous"));
  await waitFor(() => expect(view.getByText("drawer.calendar_pick")).toBeTruthy());
  await fireEvent.press(view.getByTestId("chat-calendar-previous"));
  await waitFor(() => expect(view.getByText("drawer.calendar_empty_month")).toBeTruthy());
  await fireEvent.press(view.getByTestId("chat-calendar-next"));
  expect(view.getByText("drawer.calendar_pick")).toBeTruthy();
  expect(mockCalendar.mock.calls.map(([, month]) => month)).toEqual(["2026-10", "2026-09", "2026-08"]);
});

it("offers Retry when a month cannot be read", async () => {
  const offline = new Error("offline");
  mockCalendar.mockRejectedValueOnce(offline);
  const view = await render(calendar(new Date(2026, 9, 20)));
  await waitFor(() => expect(view.getByText("drawer.cant_reach")).toBeTruthy());
  expect(reportFailure).toHaveBeenCalledWith("chat_calendar", offline);
  await fireEvent.press(view.getByText("common.retry"));
  await waitFor(() => expect(view.getByText("Title a")).toBeTruthy());
});

it("reads afresh at each opening, on the month it is opened on", async () => {
  const view = await render(calendar(new Date(2026, 9, 20)));
  await waitFor(() => expect(view.getByText("Title a")).toBeTruthy());
  await act(async () => { await view.rerender(calendar(null)); });
  expect(mockCalendar).toHaveBeenCalledTimes(1);
  await act(async () => { await view.rerender(calendar(new Date(2026, 9, 12))); });
  await waitFor(() => expect(view.getByText("Title b")).toBeTruthy());
  await act(async () => { await view.rerender(calendar(null)); });
  await act(async () => { await view.rerender(calendar(new Date(2026, 8, 3))); });
  await waitFor(() => expect(view.getByText("Title c")).toBeTruthy());
  expect(mockCalendar.mock.calls.map(([, month]) => month)).toEqual(["2026-10", "2026-10", "2026-09"]);
});

it("keeps the newer opening's chats when an older one's read lands last", async () => {
  const reads: ((value: unknown) => void)[] = [];
  mockCalendar.mockImplementation(() => new Promise((resolve) => { reads.push(resolve); }));
  const view = await render(calendar(new Date(2026, 9, 12)));
  await act(async () => { await view.rerender(calendar(null)); });
  await act(async () => { await view.rerender(calendar(new Date(2026, 9, 12))); });
  await act(async () => reads[1]({ days: { "2026-10-12": [chat("b")] } }));
  await act(async () => reads[0]({ days: { "2026-10-12": [chat("gone")] } }));
  expect(view.getByText("Title b")).toBeTruthy();
  expect(view.queryByText("Title gone")).toBeNull();
});

it("opens on its month again after another was looked at, from the same heading", async () => {
  const same = new Date(2026, 9, 20);
  const view = await render(calendar(same));
  await waitFor(() => expect(view.getByText("Title a")).toBeTruthy());
  await fireEvent.press(view.getByTestId("chat-calendar-previous"));
  await act(async () => { await view.rerender(calendar(null)); });
  await act(async () => { await view.rerender(calendar(same)); });
  await waitFor(() => expect(view.getByText("Title a")).toBeTruthy());
  expect(day(view, 12).props.accessibilityLabel).toContain("drawer.calendar_marked");
});

it("reads its months again when the phone's zone changes under it", async () => {
  const view = await render(calendar(new Date(2026, 9, 12)));
  await waitFor(() => expect(view.getByText("Title b")).toBeTruthy());
  // Changed in Settings: a message near midnight is on another day now.
  mockZone = "America/Los_Angeles";
  mockCalendar.mockResolvedValue({ days: { "2026-10-11": [chat("b")] } });
  await act(async () => { await view.rerender(calendar(new Date(2026, 9, 12))); });
  await waitFor(() => expect(view.getByText("drawer.calendar_empty_day")).toBeTruthy());
  await fireEvent.press(day(view, 11));
  expect(view.getByText("Title b")).toBeTruthy();
  expect(mockCalendar).toHaveBeenCalledTimes(2);
});

describe("while a month is still being read", () => {
  const waiting: Record<string, (value: unknown) => void> = {};
  const land = (month: string) => act(async () => waiting[month](MONTHS[month] ?? { days: {} }));
  beforeEach(() => {
    mockCalendar.mockImplementation((_token: string, month: string) => new Promise((resolve) => { waiting[month] = resolve; }));
  });

  it("keeps a day picked before it lands", async () => {
    const view = await render(calendar(new Date(2026, 9, 30)));
    await fireEvent.press(day(view, 12));
    await land("2026-10");
    expect(day(view, 12).props.accessibilityState).toMatchObject({ selected: true });
    expect(view.getByText("Title b")).toBeTruthy();
  });

  it("keeps a month that lands while another is shown, and leaves that one as it is", async () => {
    const view = await render(calendar(new Date(2026, 9, 20)));
    await fireEvent.press(view.getByTestId("chat-calendar-previous"));
    await fireEvent.press(view.getByTestId("chat-calendar-next"));
    await land("2026-10");
    await land("2026-09");
    expect(view.getByText("Title a")).toBeTruthy();
    expect(day(view, 12).props.accessibilityLabel).toContain("drawer.calendar_marked");
    await fireEvent.press(view.getByTestId("chat-calendar-previous"));
    expect(view.getByText("drawer.calendar_pick")).toBeTruthy(); // read: nothing is spinning
    expect(mockCalendar).toHaveBeenCalledTimes(2);
  });

  it("leaves out a chat deleted before or after its month lands", async () => {
    const view = await render(calendar(new Date(2026, 9, 12)));
    await act(async () => emitAppEvent("chatsDeleted", { chatIds: ["b"] }));
    await land("2026-10");
    expect(view.queryByText("Title b")).toBeNull();
    await fireEvent.press(day(view, 20));
    expect(view.getByText("Title a")).toBeTruthy();
    await act(async () => emitAppEvent("chatsDeleted", { chatIds: ["a"] }));
    expect(view.queryByText("Title a")).toBeNull();
    expect(day(view, 20).props.accessibilityLabel).not.toContain("drawer.calendar_marked");
  });

  it.each([true, false])("follows a chat archived while its month is read (it worked: %s)", async (worked) => {
    const view = await render(calendar(new Date(2026, 9, 12)));
    await act(async () => publishChatChange("b", { archived: true }));
    await land("2026-10");
    expect(view.queryByText("Title b")).toBeNull();
    if (!worked) await act(async () => publishChatChange("b", { archived: false }));
    expect(Boolean(view.queryByText("Title b"))).toBe(!worked);
  });

  it("shows a chat archived just before and brought back in Settings", async () => {
    const view = await render(calendar(null));
    await act(async () => publishChatChange("b", { archived: true }));
    await act(async () => { await invalidateChatListCache(); });
    await act(async () => { await view.rerender(calendar(new Date(2026, 9, 12))); });
    await land("2026-10");
    expect(view.getByText("Title b")).toBeTruthy();
  });

  it("reads its month again when a pin lands: the chat may leave a day or join one", async () => {
    const view = await render(calendar(new Date(2026, 9, 12)));
    await land("2026-10");
    await act(async () => publishChatChange("b", { pinned: true }));
    await act(async () => waiting["2026-10"]({ days: { "2026-10-12": [chat("a")] } }));
    expect(mockCalendar).toHaveBeenCalledTimes(2);
    expect(view.queryByText("Title b")).toBeNull();
    expect(view.getByText("Title a")).toBeTruthy();
  });

  it("reads nothing again for a new chat's row or an archived chat, whose pin did not change", async () => {
    const view = await render(calendar(new Date(2026, 9, 12)));
    await land("2026-10");
    await act(async () => publishChatChange("new", { ...chat("new"), pinned: false }));
    await act(async () => publishChatChange("b", { archived: true, pinned: false }));
    expect(mockCalendar).toHaveBeenCalledTimes(1);
    expect(view.getByText("Title a")).toBeTruthy();
  });

  it("forgets a change made well before the card opens: it may have been undone since", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(1_000_000);
    const view = await render(calendar(null));
    await act(async () => publishChatChange("b", { archived: true }));
    now.mockReturnValue(1_000_000 + 61_000);
    await act(async () => publishChatChange("a", { title: "Renamed since" })); // keeps only its own chat's
    await act(async () => { await view.rerender(calendar(new Date(2026, 9, 12))); });
    now.mockRestore();
    await land("2026-10");
    expect(view.getByText("Title b")).toBeTruthy();
    expect(view.getByText("Renamed since")).toBeTruthy();
  });

  it("names a chat as the drawer does: renamed, or its title being written", async () => {
    const view = await render(calendar(new Date(2026, 9, 12)));
    setChatTitleGenerating("b");
    await act(async () => publishChatChange("a", { title: "Tides" }));
    await act(async () => waiting["2026-10"]({ days: { "2026-10-12": [chat("a"), { id: "b", title: null }] } }));
    expect(view.getByText("Tides")).toBeTruthy();
    expect(view.getByText("chat.title_generating")).toBeTruthy();
    setChatTitleGenerating(null);
  });

  it("keeps what it reads when another month is looked at meanwhile, and asks for it once", async () => {
    const view = await render(calendar(new Date(2026, 9, 20)));
    await fireEvent.press(view.getByTestId("chat-calendar-previous"));
    await fireEvent.press(view.getByTestId("chat-calendar-next"));
    await land("2026-10");
    expect(view.getByText("Title a")).toBeTruthy();
    expect(mockCalendar.mock.calls.map(([, month]) => month)).toEqual(["2026-10", "2026-09"]);
  });
});

it("says the month has no chats when the heading's own month holds none", async () => {
  const view = await render(calendar(new Date(2026, 11, 1)));
  await waitFor(() => expect(view.getByText("drawer.calendar_empty_month")).toBeTruthy());
});
