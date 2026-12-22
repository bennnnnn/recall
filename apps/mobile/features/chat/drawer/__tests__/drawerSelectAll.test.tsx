/**
 * Select all in the drawer picks the pinned and dated chats, never an archived one, though
 * the archived chats are listed under them.
 */
import { act, render } from "@testing-library/react-native";

import { ConversationList } from "@/features/chat/drawer/ConversationList";
import type { Chat } from "@/lib/api";

const mockChat = (id: string, extra: Partial<Chat> = {}): Chat =>
  ({ id, title: id, model: "auto", pinned: false, archived: false,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...extra }) as Chat;
const mockGroups = {
  pinned: [mockChat("p", { pinned: true })],
  today: [mockChat("t")],
  yesterday: [],
  last_7_days: [],
  this_month: [],
  older: [mockChat("o")],
  archived: [mockChat("a", { archived: true })],
};
const mockAllChats = [...mockGroups.pinned, ...mockGroups.today, ...mockGroups.older];
const mockCloseMenu = jest.fn();
let mockHeader: { onSelectAll?: () => void; selectedCount?: number; selectionMode?: boolean };
let mockMenu: { onSelectChats: () => void };
let mockList: { selectedIds?: Set<string> };
// Every header the drawer drew: what it said while chats were being picked.
const mockHeaders: { selectedCount?: number; selectionMode?: boolean }[] = [];
let mockOpen = true;

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "token" }));
jest.mock("@/contexts/DrawerContext", () => ({ useDrawerOpen: () => mockOpen }));
jest.mock("expo-router", () => ({ useRouter: () => ({ setParams: jest.fn(), push: jest.fn() }) }));
jest.mock("expo-linear-gradient", () => ({ LinearGradient: () => null }));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({ bg: "#ffffff" }), withAlpha: (color: string) => color }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
jest.mock("@/lib/api", () => ({ api: {} }));
jest.mock("@/features/attachments/model/galleryListCache", () => ({ prefetchGallery: jest.fn() }));
jest.mock("@/features/chat/drawer/drawer", () => ({
  clearChatHighlightGlobal: jest.fn(),
  closeDrawer: jest.fn(),
  getActiveChatIdGlobal: () => null,
  openPlansGlobal: jest.fn(),
  startNewChatGlobal: jest.fn(),
}));
jest.mock("@/features/chat/drawer/useDrawerChatList", () => ({ useDrawerChatList: () => ({
  groups: mockGroups, allChats: mockAllChats, load: jest.fn(),
}) }));
jest.mock("@/features/chat/hooks/useChatBulkActions", () => ({ useChatBulkActions: () => ({}) }));
// The row menu's "Select" started on the pinned chat.
jest.mock("@/features/chat/hooks/useChatMenuActions", () => ({ useChatMenuActions: () => ({
  menuChat: mockGroups.pinned[0], closeMenu: mockCloseMenu,
}) }));
jest.mock("@/features/todos/hooks/useReminderBadgeCount", () => ({ useReminderBadgeCount: () => ({}) }));
jest.mock("@/ui/feedback/ActionBanner", () => ({ ActionBanner: () => null }));
jest.mock("@/features/chat/components/ChatActionsMenu", () => ({
  ChatActionsMenu: (props: typeof mockMenu) => { mockMenu = props; return null; },
}));
jest.mock("@/features/chat/components/ChatRenameSheet", () => ({ ChatRenameSheet: () => null }));
jest.mock("@/features/chat/drawer/DrawerListHeader", () => ({ DrawerListHeader: () => null }));
jest.mock("@/features/chat/drawer/DrawerFooter", () => ({ DrawerFooter: () => null }));
jest.mock("@/features/chat/drawer/DrawerNavLinks", () => ({ DrawerNavLinks: () => null }));
jest.mock("@/features/chat/drawer/DrawerSelectionBar", () => ({ DrawerSelectionBar: () => null }));
jest.mock("@/features/chat/drawer/DrawerHeader", () => ({
  DrawerHeader: (props: typeof mockHeader) => {
    mockHeader = props;
    mockHeaders.push({ selectedCount: props.selectedCount, selectionMode: props.selectionMode });
    return null;
  },
}));
jest.mock("@/features/chat/drawer/DrawerChatFlashList", () => ({
  DrawerChatFlashList: (props: typeof mockList) => { mockList = props; return null; },
}));

it("selects the pinned and dated chats, never the archived one", async () => {
  await render(<ConversationList />);
  await act(async () => { mockMenu.onSelectChats(); });
  expect(mockHeader.selectionMode).toBe(true);

  await act(async () => { mockHeader.onSelectAll?.(); });

  expect([...(mockList.selectedIds ?? [])].sort()).toEqual(["o", "p", "t"]);
  expect(mockHeader.selectedCount).toBe(3);
});

// Closing the drawer with chats picked emptied the list at once: for a frame before the selection
// reset, the sliding-out header said "0 selected" (review of #3163). It keeps its count.
it("keeps the count picked while the drawer closes", async () => {
  mockOpen = true;
  const screen = await render(<ConversationList />);
  await act(async () => { mockMenu.onSelectChats(); });
  await act(async () => { mockHeader.onSelectAll?.(); });
  mockHeaders.length = 0;
  mockOpen = false;
  await screen.rerender(<ConversationList />);
  expect(mockHeaders.length).toBeGreaterThan(0);
  expect(mockHeaders.filter((header) => header.selectionMode && header.selectedCount === 0)).toEqual([]);
});
