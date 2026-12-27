import { act, render } from "@testing-library/react-native";

import { NavigationActionsProvider, useNavigationActions } from "@/contexts/NavigationActions";
import { ConversationList } from "@/features/chat/drawer/ConversationList";

const mockSetParams = jest.fn();
const mockPush = jest.fn();
const mockCloseDrawer = jest.fn();
const mockClearHighlight = jest.fn();
const mockOpenPlans = jest.fn();
const mockStartNewChat = jest.fn();
let mockHeader: { onNewChat: () => void };
let mockFooter: { onPlans: () => void; onSettings: () => void };
let mockList: { onOpenChat: (id: string) => void; contentPaddingTop: number };
const mockFades: { top?: number; height: number }[] = [];
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "token" }));
let mockOpen = true;
const mockMenu = jest.fn(() => null);
const mockRename = jest.fn(() => null);
jest.mock("@/contexts/DrawerContext", () => ({ useDrawerOpen: () => mockOpen }));
jest.mock("expo-router", () => ({ useLocalSearchParams: () => ({}), useFocusEffect: () => undefined, useRouter: () => ({ setParams: mockSetParams, push: mockPush }) }));
jest.mock("expo-linear-gradient", () => ({ LinearGradient: (props: { style: object[] }) => { mockFades.push(Object.assign({}, ...props.style)); return null; } }));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({ bg: "#ffffff" }), withAlpha: (color: string) => color }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
jest.mock("@/lib/api", () => ({ api: {} }));
jest.mock("@/features/attachments/model/galleryListCache", () => ({ prefetchGallery: jest.fn() }));
jest.mock("@/features/chat/drawer/drawer", () => ({
  clearChatHighlightGlobal: () => mockClearHighlight(),
  closeDrawer: () => mockCloseDrawer(),
  getActiveChatIdGlobal: () => null,
  isChatTitleGenerating: () => false,
  subscribeChatChanges: () => () => {},
  openPlansGlobal: () => mockOpenPlans(),
  startNewChatGlobal: () => mockStartNewChat(),
}));
jest.mock("@/features/chat/drawer/useDrawerChatList", () => ({ useDrawerChatList: () => ({
  groups: { pinned: [], today: [], yesterday: [], last_7_days: [], this_month: [], older: [], archived: [] },
  allChats: [], load: jest.fn(),
}) }));
jest.mock("@/features/chat/hooks/useChatBulkActions", () => ({ useChatBulkActions: () => ({}) }));
jest.mock("@/features/chat/hooks/useChatMenuActions", () => ({ useChatMenuActions: () => ({}) }));
jest.mock("@/features/chat/drawer/useDrawerChatSelection", () => ({ useDrawerChatSelection: () => ({ selectedIds: new Set(), selectedCount: 0 }) }));
jest.mock("@/features/todos/hooks/useReminderBadgeCount", () => ({ useReminderBadgeCount: () => ({}) }));
jest.mock("@/ui/feedback/ActionBanner", () => ({ ActionBanner: () => null }));
jest.mock("@/features/chat/components/ChatActionsMenu", () => ({ ChatActionsMenu: () => mockMenu() }));
jest.mock("@/features/chat/components/ChatRenameSheet", () => ({ ChatRenameSheet: () => mockRename() }));
jest.mock("@/features/chat/drawer/DrawerListHeader", () => ({ DrawerListHeader: () => null }));
jest.mock("@/features/chat/drawer/DrawerFooter", () => ({ DrawerFooter: (props: typeof mockFooter) => { mockFooter = props; return null; } }));
jest.mock("@/features/chat/drawer/DrawerNavLinks", () => ({ DrawerNavLinks: () => null }));
jest.mock("@/features/chat/drawer/DrawerSelectionBar", () => ({ DrawerSelectionBar: () => null }));
jest.mock("@/features/chat/drawer/DrawerHeader", () => ({ DrawerHeader: (props: typeof mockHeader) => { mockHeader = props; return null; } }));
jest.mock("@/features/chat/drawer/DrawerChatFlashList", () => ({ DrawerChatFlashList: (props: typeof mockList) => { mockList = props; return null; } }));

beforeEach(() => {
  jest.clearAllMocks();
  mockOpen = true;
});

// Review of #3163: a closed drawer mounts neither the chat menu nor the rename sheet.
it("mounts the chat menu and the rename sheet only while the drawer is open", async () => {
  mockOpen = false;
  const screen = await render(<ConversationList />);
  expect(mockMenu).not.toHaveBeenCalled();
  expect(mockRename).not.toHaveBeenCalled();
  mockOpen = true;
  await screen.rerender(<ConversationList />);
  expect(mockMenu).toHaveBeenCalled();
  expect(mockRename).toHaveBeenCalled();
});

/** Each call happened, the drawer's close first. */
function closedFirst(call: jest.Mock) {
  expect(mockCloseDrawer).toHaveBeenCalledTimes(1);
  expect(call).toHaveBeenCalledTimes(1);
  expect(mockCloseDrawer.mock.invocationCallOrder[0]).toBeLessThan(call.mock.invocationCallOrder[0]);
}

it("closes the drawer before opening Settings", async () => {
  await render(<ConversationList />);
  await act(async () => { mockFooter.onSettings(); });
  closedFirst(mockPush);
  expect(mockPush).toHaveBeenCalledWith("/settings");
});

it("closes the drawer over the chat's plans page", async () => {
  await render(<ConversationList />);
  await act(async () => { mockFooter.onPlans(); });
  closedFirst(mockOpenPlans);
  expect(mockPush).not.toHaveBeenCalled();
});

it("starts a new chat from the top bar", async () => {
  await render(<ConversationList />);
  await act(async () => { mockHeader.onNewChat(); });
  closedFirst(mockStartNewChat);
});

it("opens a chat with no message highlighted, clearing the last one", async () => {
  await render(<ConversationList />);
  await act(async () => { mockList.onOpenChat("chat"); });
  closedFirst(mockSetParams);
  expect(mockSetParams).toHaveBeenCalledWith({ chatId: "chat", highlightMessage: undefined });
  expect(mockClearHighlight).toHaveBeenCalledTimes(1);
});

it("only closes and pushes once when tapped twice before navigation commits", async () => {
  await render(<ConversationList />);
  await act(async () => { mockFooter.onSettings(); mockFooter.onSettings(); });
  closedFirst(mockPush);
});

// Review of #3163: the push commits its path before a second tap ~150 ms later, and the claim
// used to end there, so the screen was pushed twice.
it("holds the claim through its own push's commit", async () => {
  const now = jest.spyOn(Date, "now").mockReturnValue(100);
  let next!: ReturnType<typeof useNavigationActions>;
  function Settings() {
    next = useNavigationActions();
    return null;
  }
  const screen = (path: string) => (
    <NavigationActionsProvider path={path}>
      <ConversationList />
      {path === "/settings" && <Settings />}
    </NavigationActionsProvider>
  );
  try {
    const view = await render(screen("/"));
    await act(async () => mockFooter.onSettings());
    await view.rerender(screen("/settings"));
    now.mockReturnValue(250);
    await act(async () => mockFooter.onSettings());
    expect(mockPush).toHaveBeenCalledTimes(1);
    now.mockReturnValue(500);
    next.run(() => mockPush("/profile"));
    expect(mockPush).toHaveBeenCalledWith("/profile");
  } finally {
    now.mockRestore();
  }
});

it("releases the navigation guard on a later route change, push failure or silent cancellation", async () => {
  const now = jest.spyOn(Date, "now").mockReturnValue(100);
  const screen = (path: string) => (
    <NavigationActionsProvider path={path}><ConversationList /></NavigationActionsProvider>
  );
  try {
    const view = await render(screen("/"));
    await act(async () => mockFooter.onSettings());
    await view.rerender(screen("/settings"));
    // Back: the claim's push has landed, so this change lets the next tap through.
    await view.rerender(screen("/"));
    mockPush.mockImplementationOnce(() => { throw new Error("unavailable"); });
    expect(() => mockFooter.onSettings()).toThrow("unavailable");
    await act(async () => { mockFooter.onSettings(); mockFooter.onSettings(); });
    expect(mockPush).toHaveBeenCalledTimes(3);
    now.mockReturnValue(800);
    await act(async () => mockFooter.onSettings());
    expect(mockPush).toHaveBeenCalledTimes(4);
  } finally {
    now.mockRestore();
  }
});

// The owner, 2026-12-27: To-do read fainter than Library, under the header's fade.
it("ends the header's fade where the list starts", async () => {
  mockFades.length = 0;
  await render(<ConversationList />);
  const top = mockFades.find((fade) => fade.top === 0);
  expect(top?.height).toBe(mockList.contentPaddingTop);
});
