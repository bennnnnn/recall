/**
 * The "Load earlier" row tells the thread whether it is on screen, measured as rich blocks are:
 * a page held for unsaved rows is read by itself only while the reader waits at the top
 * (review of #3166, round 7).
 */
import { act, render, waitFor } from "@testing-library/react-native";
import type { ReactElement, ReactNode } from "react";
import { View } from "react-native";

import { ChatMessageList } from "@/features/chat/components/ChatMessageList";
import type { Message } from "@/lib/api";

type ListProps = {
  data: Message[];
  renderItem: (info: { item: Message }) => ReactNode;
  ListHeaderComponent?: ReactElement | null;
  onContentSizeChange?: (width: number, height: number) => void;
  onViewableItemsChanged?: (info: { viewableItems: { item: Message; index: number | null }[] }) => void;
};
const mockList: { props: ListProps | null } = { props: null };
jest.mock("@shopify/flash-list", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    FlashList: (props: ListProps) => {
      mockList.props = props;
      return (
        <MockView>
          {props.ListHeaderComponent}
          {props.data.map((item) => <MockView key={item.id}>{props.renderItem({ item })}</MockView>)}
        </MockView>
      );
    },
  };
});
jest.mock("@/features/home/components/HomeContent", () => ({ HomeContent: () => null }));
jest.mock("@/features/chat/components/LastChatCard", () => ({ LastChatCard: () => null }));

/** Where the "Load earlier" row is in the window; the list's own area is everything else. */
const where = { row: 100 };

const message: Message = { id: "m1", role: "assistant", content: "hi", model: null, created_at: "t" };

function thread(onOlderSeen: (seen: boolean) => void, hasMoreOlder = true, onRowsSeen?: (rows: { oldest: string; newest: string } | null) => void) {
  return (
    <ChatMessageList
      listRef={{ current: null }}
      messages={[message]}
      onRowsSeen={onRowsSeen}
      headerInset={50}
      listBottomPad={120}
      hasMoreOlder={hasMoreOlder}
      loadingOlder
      chatLoading={false}
      emptyHeight={100}
      renderItem={() => null}
      onLoadOlder={() => undefined}
      onOlderSeen={onOlderSeen}
      onScroll={() => undefined}
      onScrollEnd={() => undefined}
    />
  );
}

beforeEach(() => {
  where.row = 100;
  jest.spyOn(View.prototype as unknown as { measureInWindow: () => void }, "measureInWindow").mockImplementation(
    function (this: { props: { testID?: string } }, ...args: unknown[]) {
      const callback = args[0] as (x: number, y: number, width: number, height: number) => void;
      if (this.props.testID === "load-earlier-row") callback(0, where.row, 300, 40);
      else callback(0, 0, 400, 800);
    },
  );
});
afterEach(() => jest.restoreAllMocks());

async function layOut() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 150));
    mockList.props?.onContentSizeChange?.(400, 4000);
  });
}

it("says the row is seen at the top, and not once scrolled away from it", async () => {
  const seen = jest.fn();
  await render(thread(seen));
  await waitFor(() => expect(seen).toHaveBeenLastCalledWith(true));

  where.row = -3000;
  await layOut();
  await waitFor(() => expect(seen).toHaveBeenLastCalledWith(false));
});

it("says it is not seen once it goes", async () => {
  const seen = jest.fn();
  const view = await render(thread(seen));
  await waitFor(() => expect(seen).toHaveBeenLastCalledWith(true));
  await view.rerender(thread(seen, false));
  expect(seen).toHaveBeenLastCalledWith(false);
});

// Review of #3166: the list tells the thread the oldest and newest rows on screen, whatever order
// the list reports them in, so no window the paging keeps drops a row the reader is reading.
it("tells the thread the rows on screen, and none when no row is", async () => {
  const seen = jest.fn();
  await render(thread(jest.fn(), true, seen));
  const row = (id: string, index: number) => ({ item: { ...message, id }, index });
  await act(async () => {
    mockList.props?.onViewableItemsChanged?.({ viewableItems: [row("m8", 8), row("m9", 9), row("m7", 7)] });
  });
  expect(seen).toHaveBeenLastCalledWith({ oldest: "m7", newest: "m9" });
  await act(async () => { mockList.props?.onViewableItemsChanged?.({ viewableItems: [] }); });
  expect(seen).toHaveBeenLastCalledWith(null);
});
