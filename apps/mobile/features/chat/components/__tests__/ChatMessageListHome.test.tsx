/**
 * An empty chat is the home: the screen's foot (first-run starters, last-chat card) sits
 * under its greeting, as `HomeContent`'s footer.
 */
import { render, screen } from "@testing-library/react-native";
import type { ReactNode } from "react";
import { Text } from "react-native";

import { ChatMessageList } from "@/features/chat/components/ChatMessageList";

jest.mock("@/features/home/components/HomeContent", () => ({
  HomeContent: ({ footer }: { footer?: ReactNode }) => footer ?? null,
}));

it("puts the screen's home foot under the home", async () => {
  await render(
    <ChatMessageList
      listRef={{ current: null }}
      messages={[]}
      headerInset={0}
      listBottomPad={0}
      hasMoreOlder={false}
      loadingOlder={false}
      chatLoading={false}
      emptyHeight={600}
      renderItem={() => null}
      onLoadOlder={() => undefined}
      onScroll={() => undefined}
      onScrollEnd={() => undefined}
      homeFoot={<Text>home foot</Text>}
    />,
  );
  expect(screen.getByText("home foot")).toBeOnTheScreen();
});
