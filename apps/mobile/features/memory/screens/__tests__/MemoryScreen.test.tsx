import { act, fireEvent, render, within } from "@testing-library/react-native";

import MemoryScreen from "@/features/memory/screens/MemoryScreen";
import type { MemoryDocument } from "@/features/memory/types";

let mockToken: string | null = "token-a";
const mockLoad = jest.fn(async () => {});
const mockFeedback = { error: jest.fn(), success: jest.fn(), warning: jest.fn() };
const mockRouter = { push: jest.fn(), replace: jest.fn() };
let mockDocuments: MemoryDocument[] = [];
let mockScanning = false;
let mockFull = false;
let mockLoading = false;
let mockError = false;

jest.mock("@/lib/auth", () => ({ getSessionGeneration: () => 1 }));
const mockClearAll = jest.fn(async () => true);
jest.mock("@/features/memory/hooks/useClearAllMemories", () => ({
  useClearAllMemories: () => ({ clearAll: mockClearAll, busy: false }),
}));
jest.mock("@/features/memory/components/MemoryHeaderMenu", () => {
  const { Pressable, Text } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    MemoryHeaderMenu: ({
      items,
    }: {
      items: { key: string; label: string; onPress: () => void; testID?: string }[];
    }) =>
      items.map((item) => (
        <Pressable key={item.key} testID={item.testID ?? `menu-${item.key}`} onPress={item.onPress}>
          <Text>{item.label}</Text>
        </Pressable>
      )),
  };
});
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: mockToken }) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (_feedback: unknown, message: string) => mockFeedback.error(message),
}));
jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: { date?: string }) =>
      options?.date ? `${key}:${options.date}` : key,
    i18n: { language: "en" },
  }),
}));
jest.mock("@/lib/theme", () => ({ useTheme: () => ({}) }));
jest.mock("@/ui/icons/Icon", () => ({ Icon: () => null }));
jest.mock("@/ui/feedback/SkeletonLoader", () => ({ SkeletonList: () => null }));
jest.mock("@/ui/feedback/StateView", () => ({
  StateView: ({ title, onRetry }: { title: string; onRetry?: () => void }) => {
    const { Text } = jest.requireActual("react-native");
    return <Text onPress={onRetry}>{title}</Text>;
  },
}));
jest.mock("expo-router", () => ({
  Redirect: () => null,
  useRouter: () => mockRouter,
  useFocusEffect: (effect: () => void | (() => void)) => {
    const React = jest.requireActual("react");
    React.useEffect(() => effect(), [effect]);
  },
}));
jest.mock("@/features/memory/hooks/useMemoryDocuments", () => ({
  useMemoryDocuments: () => ({
    documents: mockDocuments,
    scanning: mockScanning,
    full: mockFull,
    loading: mockLoading,
    error: mockError,
    load: mockLoad,
  }),
}));

function doc(key: string, group: MemoryDocument["group"], title: string, updated_at: string | null = null) {
  return { key, group, title, summary: `${title} summary`, updated_at, facts: [] };
}

beforeEach(() => {
  jest.clearAllMocks();
  mockToken = "token-a";
  mockScanning = false;
  mockFull = false;
  mockLoading = false;
  mockError = false;
  mockDocuments = [
    doc("notes", "topics", "Other", "2026-08-30T12:00:00Z"),
    doc("profile", "you", "Profile"),
    doc("tech-stack", "topics", "Tech stack"),
    doc("preferences", "you", "Preferences"),
  ];
});

describe("MemoryScreen", () => {
  it("clears all memories from the menu at the top right, then reloads", async () => {
    const ui = await render(<MemoryScreen />);
    mockLoad.mockClear();
    await act(async () => {
      fireEvent.press(ui.getByTestId("menu-clear-all"));
    });
    expect(mockClearAll).toHaveBeenCalled();
    expect(ui.getByText("settings.memory_clear_all")).toBeTruthy();
    expect(mockLoad).toHaveBeenCalled();
  });

  it("lists each page as its own card, names only, in group order, and loads on open", async () => {
    const ui = await render(<MemoryScreen />);

    expect(mockLoad).toHaveBeenCalled();
    // You, then Topics; within a group by the shown title (standard pages use the app's
    // words), Other last. No page per subject: the server sends no areas (2026-11-28).
    const order = ui.getAllByTestId(/^memory-page-/).map((node) => node.props.testID);
    expect(order).toEqual([
      "memory-page-preferences",
      "memory-page-profile",
      "memory-page-tech-stack",
      "memory-page-notes",
    ]);
    expect(within(ui.getByTestId("memory-page-profile")).getByText("memory.doc.profile.title")).toBeTruthy();
    const notes = within(ui.getByTestId("memory-page-notes"));
    expect(notes.getByText("memory.doc.notes.title")).toBeTruthy();
    // A row is its page's name alone: no summary (the app's own line for a named page), no
    // date (Other changed on Aug 30), in its text or in what a screen reader hears.
    expect(notes.queryByText("memory.doc.notes.summary")).toBeNull();
    expect(notes.queryByText(/Aug/)).toBeNull();
    expect(ui.queryByLabelText(/memory\.updated/)).toBeNull();
    // No group headings.
    expect(ui.queryByText(/^memory\.group\./)).toBeNull();
    expect(ui.queryByTestId(/^memory-group-/)).toBeNull();
    // No composer on the list.
    expect(ui.queryByTestId("memory-composer-input")).toBeNull();
  });

  it("opens a page", async () => {
    const ui = await render(<MemoryScreen />);
    await fireEvent.press(ui.getByTestId("memory-document-notes"));
    expect(mockRouter.push).toHaveBeenCalledWith({
      pathname: "/memory/[key]",
      params: { key: "notes" },
    });
  });

  it("says when it is reading recent chats", async () => {
    mockScanning = true;
    mockDocuments = [];
    const ui = await render(<MemoryScreen />);
    expect(ui.getByTestId("memory-scanning")).toBeTruthy();
    expect(ui.queryByText("memory.empty_title")).toBeNull();
  });

  it("says when memory is full, and only then", async () => {
    const roomy = await render(<MemoryScreen />);
    expect(roomy.queryByTestId("memory-full")).toBeNull();
    roomy.unmount();
    mockFull = true;
    const full = await render(<MemoryScreen />);
    expect(full.getByTestId("memory-full")).toBeTruthy();
    expect(full.getByText("memory.full")).toBeTruthy();
  });

  it("shows the empty state and starts a chat from it", async () => {
    mockDocuments = [];
    const ui = await render(<MemoryScreen />);
    await fireEvent.press(ui.getByText("memory.empty_title"));
    expect(mockRouter.replace).toHaveBeenCalledWith("/");
  });

  it("retries after an error", async () => {
    mockError = true;
    mockDocuments = [];
    const ui = await render(<MemoryScreen />);
    mockLoad.mockClear();
    await fireEvent.press(ui.getByText("common.error"));
    expect(mockLoad).toHaveBeenCalledTimes(1);
  });
});
