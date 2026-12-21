/**
 * Live talk's call is drawn over the thread, under the header: a screen reader swiped into
 * messages nobody could see. The real FlashList hands these props to its ScrollView; the shared
 * jest mock drops them, so this one keeps them.
 */
import { render, screen } from "@testing-library/react-native";
import { useContext, type ReactNode } from "react";
import { StyleSheet, Text } from "react-native";

import { ChatMessageList } from "@/features/chat/components/ChatMessageList";
import type { Message } from "@/lib/api";
import { RichViewportContext } from "@/lib/richViewport";

jest.mock("@shopify/flash-list", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    FlashList: (props: {
      data: Message[];
      renderItem: (info: { item: Message }) => ReactNode;
      accessibilityElementsHidden?: boolean;
      importantForAccessibility?: "auto" | "no-hide-descendants";
      style?: object;
    }) => (
      <MockView
        testID="thread"
        style={props.style}
        accessibilityElementsHidden={props.accessibilityElementsHidden}
        importantForAccessibility={props.importantForAccessibility}
      >
        {props.data.map((item) => <MockView key={item.id}>{props.renderItem({ item })}</MockView>)}
      </MockView>
    ),
  };
});
jest.mock("@/features/home/components/HomeContent", () => ({ HomeContent: () => null }));
jest.mock("@/features/chat/components/LastChatCard", () => ({ LastChatCard: () => null }));

const message: Message = { id: "m1", role: "user", content: "hello", model: null, created_at: "t" };

/** What a rich block in a row is told: whether anyone sees the thread. */
function ViewportProbe() {
  const viewport = useContext(RichViewportContext);
  return <Text>{viewport === null ? "no list" : viewport.active ? "seen" : "unseen"}</Text>;
}

function list(covered: boolean, row: (item: Message) => ReactNode = (item) => <Text>{item.content}</Text>, obscured = false) {
  return (
    <ChatMessageList
      listRef={{ current: null }}
      messages={[message]}
      headerInset={0}
      listBottomPad={0}
      hasMoreOlder={false}
      loadingOlder={false}
      chatLoading={false}
      emptyHeight={100}
      renderItem={({ item }) => <>{row(item)}</>}
      onLoadOlder={() => undefined}
      onScroll={() => undefined}
      onScrollEnd={() => undefined}
      header={<Text>header</Text>}
      covered={covered}
      obscured={obscured}
    />
  );
}

it("hides the thread, not the header, from a screen reader while live talk covers it", async () => {
  await render(list(false));
  expect(screen.getByText("hello")).toBeTruthy();

  await screen.rerender(list(true));
  expect(screen.queryByText("hello")).toBeNull();
  expect(screen.getByText("hello", { includeHiddenElements: true })).toBeTruthy();
  expect(screen.getByText("header")).toBeTruthy();
});

it("does not draw the thread under a call: the header strip above it is see-through", async () => {
  const opacity = () => StyleSheet.flatten(screen.getByTestId("thread", { includeHiddenElements: true }).props.style).opacity;
  await render(list(false));
  expect(opacity()).not.toBe(0);
  await screen.rerender(list(true));
  expect(opacity()).toBe(0);
  await screen.rerender(list(false));
  expect(opacity()).not.toBe(0);
});

it("tells the rows' rich blocks the thread is unseen while a call covers it, so their figures hold still", async () => {
  const probe = () => <ViewportProbe />;
  await render(list(false, probe));
  expect(screen.getByText("seen")).toBeTruthy();
  await screen.rerender(list(true, probe));
  expect(screen.getByText("unseen", { includeHiddenElements: true })).toBeTruthy();
});

// Review of #3173: the maths scanner and the plans page are full-screen sheets over a chat that
// stays focused; the thread is drawn as it was, but its rich blocks are told nobody sees it.
it("tells the rows' rich blocks the thread is unseen under a full-screen sheet, still drawing it", async () => {
  const probe = () => <ViewportProbe />;
  await render(list(false, probe));
  expect(screen.getByText("seen")).toBeTruthy();
  await screen.rerender(list(false, probe, true));
  expect(screen.getByText("unseen")).toBeTruthy();
  await screen.rerender(list(false, probe));
  expect(screen.getByText("seen")).toBeTruthy();
});
