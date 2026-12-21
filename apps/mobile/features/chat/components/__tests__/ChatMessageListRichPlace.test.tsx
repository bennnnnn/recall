/**
 * A rich block in the thread learns where it is when the list lays out, not only when it
 * scrolls: a card above it expanding, or a reply growing, moves it with no scroll at all.
 * A figure pushed off screen that way must hold still, and one pulled into view must play.
 */
import { act, render, screen, waitFor } from "@testing-library/react-native";
import type { ReactNode } from "react";
import { Text, View } from "react-native";

import { ChatMessageList } from "@/features/chat/components/ChatMessageList";
import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import type { Message } from "@/lib/api";

type ListProps = {
  data: Message[];
  renderItem: (info: { item: Message }) => ReactNode;
  onContentSizeChange?: (width: number, height: number) => void;
  onCommitLayoutEffect?: () => void;
  onViewableItemsChanged?: (info: { viewableItems: { item: Message }[] }) => void;
};
const mockList: { props: ListProps | null } = { props: null };
jest.mock("@shopify/flash-list", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    FlashList: (props: ListProps) => {
      mockList.props = props;
      return <MockView>{props.data.map((item) => <MockView key={item.id}>{props.renderItem({ item })}</MockView>)}</MockView>;
    },
  };
});
jest.mock("@/features/home/components/HomeContent", () => ({ HomeContent: () => null }));
jest.mock("@/features/chat/components/LastChatCard", () => ({ LastChatCard: () => null }));

/** Where each measured view is in the window; the list's own area is everything else. */
const mockWhere: Record<string, number> = {};
const AREA = { top: 0, height: 800 };

function Figure() {
  const place = useRichBlockPlace();
  return (
    <View ref={place.ref} testID="figure">
      <Text>{!place.measured ? "unmeasured" : place.onScreen ? "seen" : "unseen"}</Text>
    </View>
  );
}

const message: Message = { id: "m1", role: "assistant", content: "scene", model: null, created_at: "t" };

function thread(seenBottomPad?: number) {
  return (
    <ChatMessageList
      seenBottomPad={seenBottomPad}
      listRef={{ current: null }}
      messages={[message]}
      headerInset={50}
      listBottomPad={120}
      hasMoreOlder={false}
      loadingOlder={false}
      chatLoading={false}
      emptyHeight={100}
      renderItem={() => <Figure />}
      onLoadOlder={() => undefined}
      onScroll={() => undefined}
      onScrollEnd={() => undefined}
    />
  );
}

beforeEach(() => {
  mockWhere.figure = 2000;
  jest.spyOn(View.prototype as unknown as { measureInWindow: () => void }, "measureInWindow").mockImplementation(
    function (this: { props: { testID?: string } }, ...args: unknown[]) {
      const callback = args[0] as (x: number, y: number, width: number, height: number) => void;
      const id = this.props.testID;
      if (id && id in mockWhere) callback(0, mockWhere[id]!, 300, 200);
      else callback(0, AREA.top, 400, AREA.height);
    },
  );
});
afterEach(() => jest.restoreAllMocks());

it("moves a figure on or off screen when the thread lays out, with no scroll", async () => {
  await render(thread());
  // Measured over its first frames: well below the screen.
  await waitFor(() => expect(screen.getByText("unseen")).toBeTruthy());

  // A diagram above it collapses: the figure is pulled into view.
  mockWhere.figure = 300;
  await act(async () => mockList.props?.onContentSizeChange?.(400, 1600));
  await waitFor(() => expect(screen.getByText("seen")).toBeTruthy());

  // It expands again: the figure is pushed behind the composer (the bottom 120 points).
  mockWhere.figure = 700;
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 150));
    mockList.props?.onCommitLayoutEffect?.();
  });
  await waitFor(() => expect(screen.getByText("unseen")).toBeTruthy());
});

it("measures its figures again when the rows on screen change", async () => {
  await render(thread());
  await waitFor(() => expect(screen.getByText("unseen")).toBeTruthy());

  mockWhere.figure = 300;
  await act(async () => mockList.props?.onViewableItemsChanged?.({ viewableItems: [{ item: message }] }));
  await waitFor(() => expect(screen.getByText("seen")).toBeTruthy());
});


// Review of #3165: the list keeps its resting pad with the keyboard up, so the band a row
// counts as seen ran to the resting composer, and a scene behind the keyboard played unseen.
it("counts a figure behind the keyboard as not seen", async () => {
  mockWhere.figure = 450;
  await render(thread());
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 150));
    mockList.props?.onContentSizeChange?.(400, 1600);
  });
  await waitFor(() => expect(screen.getByText("seen")).toBeTruthy());
  screen.unmount();

  // The keyboard up: the composer covers the bottom 400 points.
  await render(thread(400));
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 150));
    mockList.props?.onContentSizeChange?.(400, 1600);
  });
  await waitFor(() => expect(screen.getByText("unseen")).toBeTruthy());
});
