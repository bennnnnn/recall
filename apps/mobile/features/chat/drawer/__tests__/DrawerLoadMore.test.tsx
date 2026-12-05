/**
 * The archived section's Show more: a press reads the next page, a failed page offers Retry,
 * and with no page left there is no row.
 */
import { fireEvent, render } from "@testing-library/react-native";

import { DrawerChatFlashList } from "@/features/chat/drawer/DrawerChatFlashList";
import { DrawerLoadMore } from "@/features/chat/drawer/DrawerLoadMore";
import type { DrawerChatListItem } from "@/features/chat/drawer/drawerListItems";
import { emptyChatList } from "@/features/chat/model/listSections";
import type { Chat } from "@/lib/api";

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

const archivedChat = { id: "a1", title: "Archived one", model: "auto", pinned: false, archived: true,
  created_at: "2025-01-01T00:00:00Z", updated_at: "2025-01-01T00:00:00Z" } as Chat;

function list(props: Partial<React.ComponentProps<typeof DrawerChatFlashList>>) {
  const noop = () => undefined;
  return render(
    <DrawerChatFlashList
      groups={{ ...emptyChatList(), archived: [archivedChat], archived_next_cursor: "after-a1" }}
      activeChatCount={0}
      loading={false}
      error={false}
      onOpenChat={noop}
      onShowRowMenu={noop}
      listHeader={<></>}
      contentPaddingTop={0}
      contentPaddingBottom={0}
      refreshing={false}
      onRefresh={noop}
      {...props}
    />,
  );
}

it("reads the next archived page when Show more is pressed", async () => {
  const more = jest.fn();
  const view = await list({ onLoadMoreArchived: more });

  await fireEvent.press(view.getByRole("button", { name: "drawer.archived_show_more" }));
  expect(more).toHaveBeenCalledTimes(1);
});

it("offers Retry after a failed archived page, and Retry reads it again", async () => {
  const more = jest.fn();
  const view = await list({ onLoadMoreArchived: more, archivedPaging: "failed" });

  expect(view.getByText("common.error")).toBeTruthy();
  expect(view.queryByRole("button", { name: "drawer.archived_show_more" })).toBeNull();
  await fireEvent.press(view.getByRole("button", { name: "common.retry" }));
  expect(more).toHaveBeenCalledTimes(1);
});

it("shows a spinner, not a second press, while the page reads", async () => {
  const more = jest.fn();
  const view = await render(<DrawerLoadMore label="More" loadingMore loadingMoreError={false} onLoadMore={more} />);

  expect(view.queryByText("More")).toBeNull();
  await fireEvent.press(view.getByRole("button", { name: "More" }));
  expect(more).not.toHaveBeenCalled();
});

it("has no Show more row when no archived page is left", async () => {
  const view = await list({ onLoadMoreArchived: undefined });

  expect(view.getByText("Archived one")).toBeTruthy();
  expect(view.queryByRole("button", { name: "drawer.archived_show_more" })).toBeNull();
});
