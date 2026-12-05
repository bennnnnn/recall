/**
 * The drawer's date headings are plain headings (the owner, 2026-12-05): no count, no
 * chevron, nothing to tap, and every section's chats are listed under it.
 */
import { render } from "@testing-library/react-native";

import { DrawerChatFlashList } from "@/features/chat/drawer/DrawerChatFlashList";
import type { DrawerChatListItem } from "@/features/chat/drawer/drawerListItems";
import type { Chat, ChatList } from "@/lib/api";

type ListProps = {
  data: DrawerChatListItem[];
  renderItem: (info: { item: DrawerChatListItem }) => React.ReactElement;
  keyExtractor: (item: DrawerChatListItem) => string;
};

jest.mock("@shopify/flash-list", () => {
  const { View } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    FlashList: ({ data, renderItem, keyExtractor }: ListProps) => (
      <View>{data.map((item) => <View key={keyExtractor(item)}>{renderItem({ item })}</View>)}</View>
    ),
  };
});
jest.mock("@/lib/api", () => ({}));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));

const chat = (id: string, extra: Partial<Chat> = {}): Chat =>
  ({ id, title: `Title ${id}`, model: "auto", pinned: false, archived: false,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...extra }) as Chat;

const groups: ChatList = {
  pinned: [chat("p", { pinned: true })],
  today: [chat("t1"), chat("t2")],
  yesterday: [chat("y")],
  last_7_days: [chat("w")],
  this_month: [chat("m")],
  older: [chat("o1"), chat("o2"), chat("o3")],
  archived: [chat("a", { archived: true })],
};

const noop = () => undefined;

async function drawer() {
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
    />,
  );
}

it("shows each section's title as a plain heading, with no count and no chevron", async () => {
  const view = await drawer();

  const headings = view.getAllByRole("header").map((heading) => heading.props.children);
  expect(headings).toEqual([
    "drawer.pinned",
    "drawer.today",
    "drawer.yesterday",
    "drawer.last_7_days",
    "drawer.this_month",
    "drawer.older",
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
