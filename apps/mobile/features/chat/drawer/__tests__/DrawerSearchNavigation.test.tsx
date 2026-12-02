import React from "react";
import { Keyboard, Platform, type KeyboardEvent } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { act, render } from "@testing-library/react-native";
import { ConversationList } from "@/features/chat/drawer/ConversationList";
import { FOOTER_CHROME } from "@/features/chat/drawer/conversationListStyles";
import { api, type SearchResult } from "@/lib/api";

let mockSession = 0;
let mockToken = "token";
let mockDrawerOpen = true;
const mockSetParams = jest.fn();
const mockPush = jest.fn();
const mockCloseDrawer = jest.fn();
const mockClearHighlight = jest.fn();
let mockHeader: { onOpenSearch: () => void; onSearchChange: (value: string) => void; searchOpen: boolean };
let mockFooter: { onAccount: () => void };
let mockList: {
  onOpenChat: (id: string, messageId?: string | null) => void;
  onOpenSearchResult?: (id: string, messageId?: string | null) => void;
  contentPaddingBottom: number;
};
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => mockToken }));
jest.mock("@/contexts/DrawerContext", () => ({ useDrawerOpen: () => mockDrawerOpen }));
jest.mock("expo-router", () => ({ useRouter: () => ({ setParams: mockSetParams, push: mockPush }) }));
jest.mock("expo-linear-gradient", () => ({ LinearGradient: () => null }));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({ bg: "#ffffff" }), withAlpha: (color: string) => color }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
jest.mock("@/lib/api", () => ({ api: { search: jest.fn() } }));
jest.mock("@/features/attachments/model/galleryListCache", () => ({ prefetchGallery: jest.fn() }));
jest.mock("@/features/chat/drawer/drawer", () => ({ clearChatHighlightGlobal: () => mockClearHighlight(), closeDrawer: () => mockCloseDrawer(), getActiveChatIdGlobal: () => null, startNewChatGlobal: jest.fn() }));
jest.mock("@/features/chat/drawer/useDrawerChatList", () => ({ useDrawerChatList: () => ({
  groups: { pinned: [], today: [], yesterday: [], last_7_days: [], this_month: [], older: [], archived: [] },
  allChats: [], load: jest.fn(), isSectionCollapsed: () => false,
}) }));
jest.mock("@/features/chat/hooks/useChatBulkActions", () => ({ useChatBulkActions: () => ({}) }));
jest.mock("@/features/chat/hooks/useChatMenuActions", () => ({ useChatMenuActions: () => ({}) }));
jest.mock("@/features/chat/drawer/useDrawerChatSelection", () => ({ useDrawerChatSelection: () => ({ selectedIds: new Set(), selectedCount: 0 }) }));
jest.mock("@/features/todos/hooks/useReminderBadgeCount", () => ({ useReminderBadgeCount: () => ({}) }));
jest.mock("@/ui/feedback/ActionBanner", () => ({ ActionBanner: () => null }));
jest.mock("@/features/chat/components/ChatActionsMenu", () => ({ ChatActionsMenu: () => null }));
jest.mock("@/features/chat/components/ChatRenameSheet", () => ({ ChatRenameSheet: () => null }));
jest.mock("@/features/chat/drawer/DrawerListHeader", () => ({ DrawerListHeader: () => null }));
jest.mock("@/features/chat/drawer/DrawerFooter", () => ({ DrawerFooter: (props: typeof mockFooter) => { mockFooter = props; return null; } }));
jest.mock("@/features/chat/drawer/DrawerNavLinks", () => ({ DrawerNavLinks: () => null }));
jest.mock("@/features/chat/drawer/DrawerSelectionBar", () => ({ DrawerSelectionBar: () => null }));
jest.mock("@/features/chat/drawer/DrawerHeader", () => ({ DrawerHeader: (props: typeof mockHeader) => { mockHeader = props; return null; } }));
jest.mock("@/features/chat/drawer/DrawerChatFlashList", () => ({ DrawerChatFlashList: (props: typeof mockList) => { mockList = props; return null; } }));
const result: SearchResult = { chat_id: "chat", message_id: "message", chat_title: "Chat", content: "match",
  match_type: "message", role: "user", created_at: "2026-01-01" };

beforeEach(() => {
  jest.clearAllMocks(); jest.useFakeTimers(); mockSession = 0; mockToken = "token"; mockDrawerOpen = true;
  jest.mocked(api.search).mockResolvedValue({ items: [result], next_cursor: null });
});
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });
async function search() {
  const view = await render(<ConversationList />);
  await act(async () => { mockHeader.onOpenSearch(); });
  await act(async () => { mockHeader.onSearchChange("hello"); });
  await act(async () => { jest.advanceTimersByTime(300); });
  return { view, press: mockList.onOpenSearchResult ?? mockList.onOpenChat };
}

it("closes the drawer before opening settings from the account at the bottom", async () => {
  await render(<ConversationList />);
  await act(async () => { mockFooter.onAccount(); });
  expect(mockCloseDrawer).toHaveBeenCalledTimes(1);
  expect(mockPush).toHaveBeenCalledWith("/settings");
  expect(mockCloseDrawer.mock.invocationCallOrder[0]).toBeLessThan(mockPush.mock.invocationCallOrder[0]);
});

it("rejects a retained result press immediately after account invalidation", async () => {
  const { press } = await search();
  mockSession++;
  await act(async () => { press("chat", "message"); });
  expect(mockSetParams).not.toHaveBeenCalled();
  expect(mockCloseDrawer).not.toHaveBeenCalled();
  expect(mockClearHighlight).not.toHaveBeenCalled();
});

it("rejects a retained result press after its query changes away and back", async () => {
  const { press } = await search();
  await act(async () => { mockHeader.onSearchChange("different"); });
  await act(async () => { mockHeader.onSearchChange("hello"); });
  await act(async () => { press("chat", "message"); });
  expect(mockSetParams).not.toHaveBeenCalled();
});

it("rejects a retained result press after the drawer closes and reopens", async () => {
  const { view, press } = await search();
  mockDrawerOpen = false;
  await view.rerender(<ConversationList />);
  mockDrawerOpen = true;
  await view.rerender(<ConversationList />);
  await act(async () => { press("chat", "message"); });
  expect(mockSetParams).not.toHaveBeenCalled();
});

it("preserves result presses across token refresh and passes the exact message target", async () => {
  const { view, press } = await search();
  mockToken = "refreshed";
  await view.rerender(<ConversationList />);
  await act(async () => { press("chat", "message"); });
  expect(mockSetParams).toHaveBeenCalledWith({ chatId: "chat", highlightMessage: "message" });
});

it("clears a previous message highlight when opening a title result", async () => {
  const { press } = await search();
  await act(async () => { press("chat", null); });
  expect(mockSetParams).toHaveBeenCalledWith({ chatId: "chat", highlightMessage: undefined });
  expect(mockClearHighlight).toHaveBeenCalledTimes(1);
});

it("on Android ends the search results above the keyboard, the navigation bar it is measured above included", async () => {
  const NAV_BAR = 48;
  jest.replaceProperty(Platform, "OS", "android");
  jest.mocked(useSafeAreaInsets).mockReturnValue({ top: 0, left: 0, right: 0, bottom: NAV_BAR });
  const listeners = new Map<string, (event: KeyboardEvent) => void>();
  jest.spyOn(Keyboard, "addListener").mockImplementation(((name: string, listener: (event: KeyboardEvent) => void) => {
    listeners.set(name, listener);
    return { remove: jest.fn() };
  }) as never);
  await render(<ConversationList />);
  await act(async () => { mockHeader.onOpenSearch(); });
  await act(async () => {
    listeners.get("keyboardDidShow")?.({ endCoordinates: { height: 252, screenX: 0, screenY: 0, width: 0 } } as KeyboardEvent);
  });
  // The field is at the top now (the owner's layout, 2026-11-11); the results end above the keyboard.
  expect(mockHeader.searchOpen).toBe(true);
  expect(mockList.contentPaddingBottom).toBeGreaterThanOrEqual(252 + NAV_BAR);
  // The bottom bar is under the keyboard: no room is kept for it above the keyboard.
  expect(mockList.contentPaddingBottom).toBeLessThan(252 + NAV_BAR + FOOTER_CHROME);
});
