import { act, fireEvent, render } from "@testing-library/react-native";
import { AccessibilityInfo, Platform, Text, TextInput } from "react-native";
import type { SharedValue } from "react-native-reanimated";

import { ChatMessageList } from "@/features/chat/components/ChatMessageList";
import { ChatQuotaReply, useThreadFeet } from "@/features/chat/components/ChatQuotaReply";
import { ComposerDraftProvider, useComposerDraftApi, useComposerDraftValueOptional } from "@/features/chat/context/ComposerDraftContext";

jest.mock("expo-router", () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ user: { id: "free-user", name: "Bini" }, token: "token" }),
}));
jest.mock("@/features/todos/context/TodosContext", () => ({
  useTodos: () => ({ todos: [], loading: false, remindersReady: true, homeNudgeDismissed: new Set() }),
}));
jest.mock("@/features/todos/hooks/useTodosActions", () => ({
  useTodosActions: () => ({ handleMarkDone: jest.fn() }),
}));
// The offline foot's bubble is the sent message's own body (`UserMessageContent`'s tests).
jest.mock("@/features/chat/components/UserMessageContent", () => ({ UserMessageContent: () => null }));
jest.mock("@/features/chat/components/HomeFoot", () => {
  const { Text: MockText } = jest.requireActual("react-native") as typeof import("react-native");
  return { HomeFoot: () => <MockText>home foot</MockText> };
});
jest.mock("@/features/chat/hooks/useSavedComposerDrafts", () => ({
  useSavedComposerDrafts: () => ({ loaded: true, saveSoon: jest.fn(), noteEdited: jest.fn() }),
}));

const lift = { value: 0 } as SharedValue<number>;
const upgrade = jest.fn();

/** The real list, HomeContent and composer activity context: a draft hides only the home. */
function EmptyChat() {
  const { typeInput, setInput } = useComposerDraftApi();
  const draft = useComposerDraftValueOptional();
  const { listFooter, homeFoot, emptyReply } = useThreadFeet({
    lift, hasMessages: false, padOpen: false,
    chrome: { quotaOut: true, quotaOutLabel: "Daily limit reached", onQuotaUpgrade: upgrade },
  });
  return (
    <>
      <ChatMessageList
        listRef={{ current: null }} messages={[]} headerInset={0} listBottomPad={0}
        hasMoreOlder={false} loadingOlder={false} chatLoading={false} emptyHeight={600}
        renderItem={() => null} onLoadOlder={() => {}} onScroll={() => {}} onScrollEnd={() => {}}
        footer={listFooter} homeFoot={homeFoot} emptyReply={emptyReply}
      />
      <TextInput testID="draft-editor" value={draft?.input ?? ""} onChangeText={typeInput} />
      <Text onPress={() => setInput("returned draft")} accessibilityRole="button">Restore draft</Text>
    </>
  );
}

it.each(["type", "restore"])("keeps the quota explanation and Upgrade on an empty chat after %s", async (action) => {
  upgrade.mockClear();
  const view = await render(<ComposerDraftProvider><EmptyChat /></ComposerDraftProvider>);
  expect(view.getByText("home foot")).toBeOnTheScreen();
  expect(view.getAllByTestId("chat-quota-reply")).toHaveLength(1);
  await act(async () => {
    if (action === "type") fireEvent.changeText(view.getByTestId("draft-editor"), "x");
    else fireEvent.press(view.getByText("Restore draft"));
  });
  expect(view.getByTestId("draft-editor").props.value).toBe(action === "type" ? "x" : "returned draft");
  expect(view.queryByText("home foot")).toBeNull();
  expect(view.getByText("Daily limit reached")).toBeOnTheScreen();
  expect(view.getAllByTestId("chat-quota-reply")).toHaveLength(1);
  fireEvent.press(view.getByTestId("chat-quota-reply-upgrade"));
  expect(upgrade).toHaveBeenCalledTimes(1);
});

it("announces the quota explanation to iOS VoiceOver when it appears or changes", async () => {
  jest.replaceProperty(Platform, "OS", "ios");
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => {});
  announce.mockClear();
  try {
    const view = await render(<ChatQuotaReply label="Daily limit reached" />);
    await view.rerender(<ChatQuotaReply label="Daily limit reached" />);
    await view.rerender(<ChatQuotaReply label="Free messages used up" />);
    expect(announce.mock.calls).toEqual([["Daily limit reached"], ["Free messages used up"]]);
  } finally {
    jest.restoreAllMocks();
  }
});
