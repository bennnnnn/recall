/**
 * The drawer's page reads: the archived section's Show more (a press reads the next page, a
 * failed page offers Retry, no row with no page left) and the dated chats' end row.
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
  ListEmptyComponent?: React.ReactElement | null;
};

jest.mock("@shopify/flash-list", () => {
  const { View } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    FlashList: ({ data, renderItem, keyExtractor, ListEmptyComponent }: ListProps) => (
      <View>
        {data.length === 0 ? ListEmptyComponent : null}
        {data.map((item) => <View key={keyExtractor(item)}>{renderItem({ item })}</View>)}
      </View>
    ),
  };
});
jest.mock("@/lib/api", () => ({}));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));

const archivedChat = { id: "a1", title: "Archived one", model: "auto", pinned: false, archived: true,
  created_at: "2025-01-01T00:00:00Z", updated_at: "2025-01-01T00:00:00Z" } as Chat;

type FlashListProps = React.ComponentProps<typeof DrawerChatFlashList>;

function listProps(props: Partial<FlashListProps>): FlashListProps {
  const noop = () => undefined;
  return {
    groups: { ...emptyChatList(), archived: [archivedChat], archived_next_cursor: "after-a1" },
    activeChatCount: 0,
    loading: false,
    error: false,
    onOpenChat: noop,
    onShowRowMenu: noop,
    listHeader: <></>,
    contentPaddingTop: 0,
    contentPaddingBottom: 0,
    refreshing: false,
    onRefresh: noop,
    ...props,
  };
}

function list(props: Partial<FlashListProps>) {
  return render(<DrawerChatFlashList {...listProps(props)} />);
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

  expect(view.getByText("common.load_more_failed")).toBeTruthy();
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

describe("the dated chats' end while a page of them remains", () => {
  // Select all, then Archive: the dated sections are empty, a page of them remains, and the
  // read of it failed.
  const archivedAll = { ...emptyChatList(), archived: [archivedChat], next_cursor: "after-o" };

  it("shows Retry, never No conversations, and Retry reads the page again", async () => {
    const older = jest.fn();
    const view = await list({ groups: archivedAll, onLoadOlderChats: older, olderPaging: "failed" });

    expect(view.queryByText("drawer.no_conversations")).toBeNull();
    expect(view.getByText("common.load_more_failed")).toBeTruthy();
    // Archived waits for the dated pages, so the Retry is the list's end.
    expect(view.queryByText("Archived one")).toBeNull();
    expect(older).not.toHaveBeenCalled();
    await fireEvent.press(view.getByRole("button", { name: "common.retry" }));
    expect(older).toHaveBeenCalledTimes(1);
  });

  it("reads each page once as it comes into view, even where the list is too short to scroll", async () => {
    const older = jest.fn();
    const view = await list({ groups: archivedAll, onLoadOlderChats: older });
    expect(view.queryByText("drawer.no_conversations")).toBeNull();
    expect(older).toHaveBeenCalledTimes(1);

    // A read that lands no new page does not read it again; the next page is read once.
    await view.rerender(<DrawerChatFlashList {...listProps({ groups: archivedAll, onLoadOlderChats: older })} />);
    expect(older).toHaveBeenCalledTimes(1);
    await view.rerender(<DrawerChatFlashList {...listProps({ groups: { ...archivedAll, next_cursor: "after-p" }, onLoadOlderChats: older })} />);
    expect(older).toHaveBeenCalledTimes(2);
  });

  it("shows No conversations once no page remains", async () => {
    const view = await list({ groups: { ...emptyChatList() } });
    expect(view.getByText("drawer.no_conversations")).toBeTruthy();
  });
});
