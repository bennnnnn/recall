/**
 * The drawer's date headings are plain headings (the owner, 2026-12-05): no count, no
 * chevron, and every section's chats are listed under it. Only a month's is tapped: it opens
 * the calendar (the owner, 2026-12-24).
 */
import { fireEvent, render } from "@testing-library/react-native";

import { DrawerChatFlashList } from "@/features/chat/drawer/DrawerChatFlashList";
import type { DrawerChatListItem } from "@/features/chat/drawer/drawerListItems";
import type { Chat, ChatList } from "@/lib/api";

type ListProps = {
  data: DrawerChatListItem[];
  renderItem: (info: { item: DrawerChatListItem }) => React.ReactElement;
  keyExtractor: (item: DrawerChatListItem) => string;
  onViewableItemsChanged?: (info: { viewableItems: { item: DrawerChatListItem }[] }) => void;
};

/** The list as last drawn, and its viewability callback: a test says which items are on screen. */
const mockList: { data: DrawerChatListItem[]; onViewable?: ListProps["onViewableItemsChanged"] } = { data: [] };
jest.mock("@shopify/flash-list", () => {
  const { View } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    FlashList: ({ data, renderItem, keyExtractor, onViewableItemsChanged }: ListProps) => {
      mockList.data = data;
      mockList.onViewable = onViewableItemsChanged;
      return <View>{data.map((item) => <View key={keyExtractor(item)}>{renderItem({ item })}</View>)}</View>;
    },
  };
});
let mockWeekStart = 0;
jest.mock("@/lib/datetime/calendarGrid", () => ({
  ...jest.requireActual("@/lib/datetime/calendarGrid"),
  firstDayOfWeek: () => mockWeekStart,
}));
jest.mock("@/lib/api", () => ({}));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));

const chat = (id: string, extra: Partial<Chat> = {}): Chat =>
  ({ id, title: `Title ${id}`, model: "auto", pinned: false, archived: false,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...extra }) as Chat;

const on = (day: string) => ({ updated_at: `${day}T12:00:00` });

const groups: ChatList = {
  pinned: [chat("p", { pinned: true })],
  today: [chat("t1"), chat("t2")],
  yesterday: [chat("y")],
  last_7_days: [chat("w", on("2026-12-22")), chat("w2", on("2026-12-18"))],
  this_month: [chat("m", on("2026-12-03"))],
  older: [chat("o1", on("2026-11-30")), chat("o2", on("2026-11-02")), chat("o3", on("2025-11-20"))],
  archived: [chat("a", { archived: true })],
};

const noop = () => undefined;

type Overrides = Partial<React.ComponentProps<typeof DrawerChatFlashList>>;

async function drawer(overrides: Overrides = {}) {
  return render(
    <DrawerChatFlashList
      groups={groups}
      activeChatCount={9}
      loading={false}
      error={false}
      onOpenChat={noop}
      onShowRowMenu={noop}
      listHeader={<></>}
      contentPaddingTop={0}
      contentPaddingBottom={0}
      refreshing={false}
      onRefresh={noop}
      {...overrides}
    />,
  );
}

// Thursday; the week it is in began on Sunday the 20th.
beforeEach(() => { jest.useFakeTimers({ now: new Date("2026-12-24T12:00:00"), doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] }); });
afterEach(() => { jest.useRealTimers(); mockWeekStart = 0; });

it("shows each section's title as a plain heading, with no count and no chevron", async () => {
  const view = await drawer();

  const headings = view.getAllByRole("header").map((heading) => heading.props.children);
  expect(headings).toEqual([
    "drawer.pinned",
    "drawer.today",
    "drawer.yesterday",
    "drawer.this_week",
    "December",
    "November",
    "November 2025",
    "drawer.archived",
  ]);
  for (const count of ["1", "2", "3"]) expect(view.queryByText(count)).toBeNull();
  // An icon's host view names its glyph: no chevron is drawn anywhere in the list.
  expect(JSON.stringify(view.toJSON())).not.toMatch(/"name":"chevron-/);
  // Nothing about a heading is tapped: no section opens or closes.
  for (const heading of view.getAllByRole("header")) expect(heading.props.onPress).toBeUndefined();
});

it("lists every section's chats, older and archived ones included", async () => {
  const view = await drawer();

  for (const id of ["p", "t1", "y", "w", "m", "o3", "a"]) {
    expect(view.getByText(`Title ${id}`)).toBeTruthy();
  }
});

it("holds archived chats back until every dated page is read, so the next page loads at the end", async () => {
  // More than one page (200) of dated chats: the list's end must be the last dated chat.
  const older = Array.from({ length: 201 }, (_, i) => chat(`o${i}`, on("2025-11-20")));
  const paged: ChatList = { ...groups, older, next_cursor: "after-o200",
    archived: [chat("a", { archived: true }), chat("b", { archived: true })], archived_next_cursor: "after-b" };
  const loadOlder = jest.fn();
  const view = await drawer({ groups: paged, activeChatCount: 207, onLoadOlderChats: loadOlder,
    onLoadMoreArchived: noop });

  expect(view.getByText("Title o200")).toBeTruthy();
  expect(view.queryByText("drawer.archived")).toBeNull();
  expect(view.queryByText("Title a")).toBeNull();
  expect(view.queryByRole("button", { name: "drawer.archived_show_more" })).toBeNull();
  const headings = mockList.data.filter((item) => item.type === "sectionHeader").map((item) => item.title);
  expect(headings[headings.length - 1]).toBe("November 2025");

  // The last dated page read: Archived follows the dated chats, with its own Show more.
  const done = await drawer({ groups: { ...paged, next_cursor: null }, activeChatCount: 207,
    onLoadMoreArchived: noop });
  expect(done.getByText("drawer.archived")).toBeTruthy();
  expect(done.getByText("Title b")).toBeTruthy();
  expect(done.getByRole("button", { name: "drawer.archived_show_more" })).toBeTruthy();
});

it("keeps a month's heading a heading, as tall as the others, where the calendar opens from it", async () => {
  const { StyleSheet } = jest.requireActual<typeof import("react-native")>("react-native");
  const view = await drawer({ onOpenCalendar: noop });
  const month = view.getByRole("header", { name: "November" });
  const box = StyleSheet.flatten(month.props.style);
  const plain = StyleSheet.flatten(view.getByText("drawer.yesterday").props.style);
  for (const key of ["marginTop", "marginBottom", "paddingTop", "paddingHorizontal", "borderTopWidth"] as const) {
    expect(box[key]).toBe(plain[key]);
  }
  expect(box.minHeight).toBeUndefined();
  const title = StyleSheet.flatten(view.getByText("November").props.style);
  expect([title.fontSize, title.fontWeight, title.color]).toEqual([plain.fontSize, plain.fontWeight, plain.color]);
});

it("gives a month at the top of the list room to be tapped inside its own cell", async () => {
  const { StyleSheet } = jest.requireActual<typeof import("react-native")>("react-native");
  const only: ChatList = { ...groups, pinned: [], today: [], yesterday: [], last_7_days: [] };
  const view = await drawer({ groups: only, onOpenCalendar: noop });
  const box = StyleSheet.flatten(view.getByRole("header", { name: "December" }).props.style);
  const title = StyleSheet.flatten(view.getByText("December").props.style);
  expect(box.paddingTop + title.lineHeight + box.marginBottom).toBeGreaterThanOrEqual(44);
});

it("sets each heading off from the chats: smaller, semibold, and a line before every group but the first", async () => {
  const { StyleSheet } = jest.requireActual<typeof import("react-native")>("react-native");
  const view = await drawer();
  const headings = view.getAllByRole("header").map((heading) => StyleSheet.flatten(heading.props.style));
  const row = StyleSheet.flatten(view.getByText("Title t1").props.style);
  for (const style of headings) {
    // Smaller and lighter than a chat's title, and in sentence case (no uppercase overline).
    expect(style.fontSize).toBeLessThan(row.fontSize);
    expect(style.textTransform).toBeUndefined();
  }
  // The nav's own line sets off the first group; each later one opens on a hairline.
  expect(headings[0].borderTopWidth).toBeUndefined();
  for (const style of headings.slice(1)) expect(style.borderTopWidth).toBeGreaterThan(0);
});

// Review of #3168: a re-read's cut spares the rows on screen, so the list says where it is.
it("tells where it is scrolled to: the last dated chat on screen, and whether the end is", async () => {
  const onListView = jest.fn();
  await drawer({ groups: { ...groups, next_cursor: "more" }, onListView });
  const shown = (keys: string[]) => mockList.data.filter((item) => keys.includes(item.key)).map((item) => ({ item }));
  mockList.onViewable?.({ viewableItems: shown(["p", "t1", "y"]) });
  expect(onListView).toHaveBeenLastCalledWith({ lastDated: "y", atEnd: false });
  mockList.onViewable?.({ viewableItems: shown(["o3", "older-more"]) });
  expect(onListView).toHaveBeenLastCalledWith({ lastDated: "o3", atEnd: true });
});

it("opens the calendar from a month's heading, on its newest chat's day, but not while selecting", async () => {
  const onOpenCalendar = jest.fn();
  const view = await drawer({ onOpenCalendar });
  // The icon says which headings open it: the three months', not Yesterday's.
  const icons = (from: typeof view) => JSON.stringify(from.toJSON()).match(/"name":"calendar"/g)?.length ?? 0;
  expect(icons(view)).toBe(3);
  await fireEvent.press(view.getByLabelText("November"));
  expect(onOpenCalendar).toHaveBeenCalledWith(new Date("2026-11-30T12:00:00"));
  expect(view.queryByLabelText("drawer.this_week")).toBeNull();

  const selecting = await drawer({ onOpenCalendar, selectionMode: true });
  expect(selecting.queryByLabelText("November")).toBeNull();
  expect(icons(selecting)).toBe(0);
});

it("files a chat from before this week under its month, one heading a month", async () => {
  await drawer();
  const keys = mockList.data.map((item) => item.key);
  const under = (from: string, to: string) => keys.slice(keys.indexOf(from) + 1, keys.indexOf(to));
  expect(under("this_week", "2026-12")).toEqual(["w"]);
  expect(under("2026-12", "2026-11")).toEqual(["w2", "m"]);
  expect(under("2026-11", "2025-11")).toEqual(["o1", "o2"]);
});

it.each([
  [0, "drawer.this_week"],
  [1, "December"],
])("starts This week on the phone's first day of the week (%i)", async (weekStart, heading) => {
  mockWeekStart = weekStart;
  const sunday = { ...groups, pinned: [], today: [], yesterday: [], this_month: [], older: [], archived: [] };
  await drawer({ groups: { ...sunday, last_7_days: [chat("sun", on("2026-12-20"))] } });
  expect(mockList.data[0]).toMatchObject({ type: "sectionHeader", title: heading });
});
