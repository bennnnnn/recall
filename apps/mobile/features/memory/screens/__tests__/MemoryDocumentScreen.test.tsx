import { act, fireEvent, render } from "@testing-library/react-native";
import { registerConnectionCheck } from "@/lib/network/connectionLine";

import MemoryDocumentScreen from "@/features/memory/screens/MemoryDocumentScreen";
import type { MemoryDocument } from "@/features/memory/types";

let mockKey = "side-projects";
const mockLoad = jest.fn(async () => {});
const mockDeleteDocument = jest.fn();
const mockDeleteFact = jest.fn();
const mockEditFact = jest.fn();
const mockConfirm = jest.fn(async (..._args: unknown[]) => true);
const mockFeedback = { error: jest.fn(), success: jest.fn(), warning: jest.fn() };
const mockRouter = { back: jest.fn(), push: jest.fn() };
let mockDocuments: MemoryDocument[] = [];
let mockLoading = false;
let mockError = false;

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
const mockDestructive = jest.fn();
jest.mock("@/lib/haptics", () => ({
  ...jest.requireActual("@/lib/haptics"),
  notifyDestructive: (...args: unknown[]) => mockDestructive(...args),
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
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: "token-a" }) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (_feedback: unknown, message: string) => mockFeedback.error(message),
}));
jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: { title?: string }) =>
      options?.title ? `${key}:${options.title}` : key,
    i18n: { language: "en" },
  }),
}));
// One palette object, as the real hook keeps (its identity keys the screen's styles).
const mockTheme = {};
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => mockTheme }));
jest.mock("@/ui/icons/Icon", () => ({ Icon: () => null }));
jest.mock("@/ui/feedback/SkeletonLoader", () => ({ SkeletonList: () => null }));
jest.mock("@/ui/feedback/StateView", () => ({
  StateView: ({ title, onRetry }: { title: string; onRetry?: () => void }) => {
    const { Text } = jest.requireActual("react-native");
    return <Text onPress={onRetry}>{title}</Text>;
  },
}));
jest.mock("@/ui/overlay/dialogs", () => ({ confirmDialog: (...args: unknown[]) => mockConfirm(...args) }));
jest.mock("expo-router", () => ({
  Redirect: () => null,
  useRouter: () => mockRouter,
  useLocalSearchParams: () => ({ key: mockKey }),
  useFocusEffect: (effect: () => void | (() => void)) => {
    const React = jest.requireActual("react");
    React.useEffect(() => effect(), [effect]);
  },
}));
jest.mock("@/features/memory/hooks/useMemoryDocuments", () => ({
  useMemoryDocuments: () => ({
    documents: mockDocuments,
    loading: mockLoading,
    error: mockError,
    load: mockLoad,
    deleteDocument: mockDeleteDocument,
    deleteFact: mockDeleteFact,
    editFact: mockEditFact,
  }),
}));

const fact = (id: string, text: string) => ({
  id,
  type: "project",
  topic: "side-projects",
  text,
  created_at: "2026-08-01T00:00:00Z",
  updated_at: "2026-08-21T00:00:00Z",
});

async function flush() {
  await new Promise<void>((resolve) => setImmediate(resolve));
}

beforeEach(() => {
  jest.clearAllMocks();
  mockKey = "side-projects";
  mockLoading = false;
  mockError = false;
  mockConfirm.mockResolvedValue(true);
  mockDocuments = [
    {
      key: "side-projects",
      group: "topics",
      title: "Side projects",
      summary: "Personal AI chat app",
      updated_at: "2026-08-21T00:00:00Z",
      facts: [
        fact("f1", "As of 2026-08-01: User is building Recall with Expo"),
        fact("f2", "Recall uses FastAPI"),
      ],
    },
  ];
});

describe("MemoryDocumentScreen", () => {
  it("offers Edit and delete this page in the top-right menu, and no clear all", async () => {
    const ui = await render(<MemoryDocumentScreen />);
    expect(ui.getByTestId("memory-edit")).toBeTruthy();
    expect(ui.getByText("memory.edit_fact")).toBeTruthy();
    expect(ui.getByText("memory.clear_page:memory.doc.side-projects.title")).toBeTruthy();
    // Clear all memories lives on the list, not on a page.
    expect(ui.queryByTestId("menu-clear-all")).toBeNull();
    expect(ui.queryByText("settings.memory_clear_all")).toBeNull();
    // Only Cancel and Save sit beside the title, and only while editing.
    expect(ui.queryByTestId("memory-edit-save")).toBeNull();
    expect(ui.queryByTestId("memory-edit-cancel")).toBeNull();
  });

  it("shows the page: its name, when it changed and its facts, no summary", async () => {
    const ui = await render(<MemoryDocumentScreen />);
    expect(ui.getByText("memory.doc.side-projects.title")).toBeTruthy();
    expect(ui.getByText("memory.updated")).toBeTruthy();
    expect(ui.queryByText("Personal AI chat app")).toBeNull();
    // The freshness stamp is the server's, not part of the fact; "User" reads as a note.
    expect(ui.getByText("Is building Recall with Expo")).toBeTruthy();
    expect(ui.getByText("Recall uses FastAPI")).toBeTruthy();
  });

  it("deletes the whole page after confirming", async () => {
    mockDeleteDocument.mockResolvedValue({ ok: true });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-document-delete"));
    await flush();

    expect(mockConfirm).toHaveBeenCalledWith(expect.objectContaining({ destructive: true }));
    expect(mockDeleteDocument).toHaveBeenCalledWith("side-projects");
    expect(mockRouter.back).toHaveBeenCalled();
    // One destructive haptic once it is gone, as every delete plays.
    expect(mockDestructive).toHaveBeenCalledTimes(1);
  });

  describe("found offline (review of #3145)", () => {
    let unregister: () => void = () => undefined;
    afterEach(() => unregister());

    it("drops a failed save's toast once a later save began", async () => {
      let found!: (status: "no_internet") => void;
      unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
      mockEditFact.mockResolvedValueOnce({ ok: false, failure: "unreachable" }).mockResolvedValueOnce({ ok: true });
      const ui = await render(<MemoryDocumentScreen />);
      await fireEvent.press(ui.getByTestId("memory-edit"));
      await fireEvent.changeText(ui.getByTestId("memory-field-f1"), "Builds Recall");
      await act(async () => {
        fireEvent.press(ui.getByTestId("memory-edit-save"));
        await flush();
      });
      await act(async () => {
        fireEvent.press(ui.getByTestId("memory-edit-save"));
        await flush();
      });
      expect(mockEditFact).toHaveBeenCalledTimes(2);
      expect(ui.queryByTestId("memory-edit-save")).toBeNull();
      await act(async () => { found("no_internet"); await flush(); });
      expect(mockFeedback.error).not.toHaveBeenCalled();
    });

    it("says a page delete that got no answer is offline", async () => {
      unregister = registerConnectionCheck(async () => "no_internet");
      mockDeleteDocument.mockResolvedValue({ ok: false, failure: "unreachable" });
      const ui = await render(<MemoryDocumentScreen />);
      await fireEvent.press(ui.getByTestId("memory-document-delete"));
      await flush();
      expect(mockFeedback.error).toHaveBeenCalledWith("common.offline_try_again");
    });

    it("says a save that got no answer is offline, its buttons free before the check ends", async () => {
      let found!: (status: "no_internet") => void;
      unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
      mockEditFact.mockResolvedValue({ ok: false, failure: "unreachable" });
      const ui = await render(<MemoryDocumentScreen />);
      await fireEvent.press(ui.getByTestId("memory-edit"));
      await fireEvent.changeText(ui.getByTestId("memory-field-f1"), "Builds Recall");
      await act(async () => {
        fireEvent.press(ui.getByTestId("memory-edit-save"));
        await flush();
      });
      expect(ui.getByTestId("memory-edit-cancel").props.accessibilityState?.disabled).not.toBe(true);
      expect(mockFeedback.error).not.toHaveBeenCalled();
      await act(async () => { found("no_internet"); await flush(); });
      expect(mockFeedback.error).toHaveBeenCalledWith("common.offline_try_again");
    });
  });

  it("keeps the page when delete is cancelled", async () => {
    mockConfirm.mockResolvedValue(false);
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-document-delete"));
    await flush();
    expect(mockDeleteDocument).not.toHaveBeenCalled();
    expect(mockRouter.back).not.toHaveBeenCalled();
    expect(mockDestructive).not.toHaveBeenCalled();
  });

  it("shows no fact menu, no mute and no source chat line", async () => {
    mockDocuments[0].facts[0] = {
      ...mockDocuments[0].facts[0],
      // An older server's muted fact reads as a plain row: no Muted line, no Unmute.
      status: "muted",
      source_chat_id: "chat-9",
      source_chat_title: "Building Recall",
      source_message_id: "message-3",
    } as MemoryDocument["facts"][number];
    const ui = await render(<MemoryDocumentScreen />);
    expect(ui.queryByText(/^memory\.source_chat/)).toBeNull();
    expect(ui.queryByText("Building Recall")).toBeNull();
    expect(ui.queryByTestId("memory-fact-source-f1")).toBeNull();
    // No mute or unmute anywhere on the page (owner, 2026-12-05).
    expect(ui.queryByText(/mute/i)).toBeNull();
    expect(ui.queryByText("memory.muted_label")).toBeNull();
    expect(ui.queryByTestId("memory-unmute-f1")).toBeNull();
    expect(ui.getByText("Is building Recall with Expo")).toBeTruthy();
    // A tap on a fact opens nothing: no menu, no edit.
    await fireEvent.press(ui.getByText("Is building Recall with Expo"));
    // Only the page menu's own Edit: no per-fact Edit or Delete appeared.
    expect(ui.getAllByText("memory.edit_fact")).toHaveLength(1);
    expect(ui.queryByText("common.delete")).toBeNull();
    expect(ui.queryByTestId("memory-field-f1")).toBeNull();
  });

  // The field holds the fact as saved: "Is building …" saved as is would lose its subject.
  it("edits the fact as saved, not as the page words it, and hides Edit while editing", async () => {
    mockEditFact.mockResolvedValue({ ok: true });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    expect(ui.getByTestId("memory-field-f1").props.value).toBe("Is building Recall with Expo");
    expect(ui.queryByTestId("memory-edit")).toBeNull();
    await fireEvent.changeText(ui.getByTestId("memory-field-f1"), "Is building Recall with Expo and Neon");
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });
    expect(mockEditFact).toHaveBeenCalledWith("f1", "User is building Recall with Expo and Neon");
  });

  it("never deletes a fact that arrived after Edit was tapped", async () => {
    mockDeleteFact.mockResolvedValue({ ok: true });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    mockDocuments = [
      { ...mockDocuments[0], facts: [...mockDocuments[0].facts, fact("f3", "User likes chess")] },
    ];
    await ui.rerender(<MemoryDocumentScreen />);
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });
    expect(mockDeleteFact).not.toHaveBeenCalled();
    expect(mockEditFact).not.toHaveBeenCalled();
  });

  it("leaves a fact changed elsewhere since Edit alone when its field was not touched", async () => {
    mockEditFact.mockResolvedValue({ ok: true });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    await fireEvent.changeText(ui.getByTestId("memory-field-f1"), "Is building Recall alone");
    mockDocuments = [
      { ...mockDocuments[0], facts: mockDocuments[0].facts.map((f) => (f.id === "f2" ? fact("f2", "Recall uses Django now") : f)) },
    ];
    await ui.rerender(<MemoryDocumentScreen />);
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });
    expect(mockEditFact.mock.calls).toEqual([["f1", "User is building Recall alone"]]);
  });

  it("puts a field back to its first words after a save that failed half way", async () => {
    mockEditFact.mockResolvedValueOnce({ ok: true }).mockResolvedValueOnce({ ok: false, failure: "refused" });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    await fireEvent.changeText(ui.getByTestId("memory-field-f1"), "Is building Recall alone");
    await fireEvent.changeText(ui.getByTestId("memory-field-f2"), "Recall uses Django");
    const save = () => act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });
    await save();
    // The first write landed: the page now holds it.
    mockDocuments = [
      { ...mockDocuments[0], facts: mockDocuments[0].facts.map((f) => (f.id === "f1" ? fact("f1", "User is building Recall alone") : f)) },
    ];
    await ui.rerender(<MemoryDocumentScreen />);
    mockEditFact.mockClear().mockResolvedValue({ ok: true });
    await fireEvent.changeText(ui.getByTestId("memory-field-f1"), "Is building Recall with Expo");
    await save();
    expect(mockEditFact.mock.calls).toEqual([
      ["f1", "User is building Recall with Expo"],
      ["f2", "Recall uses Django"],
    ]);
  });

  it("edits the page: a field per fact, one changed and one removed, saved in one go", async () => {
    mockEditFact.mockResolvedValue({ ok: true });
    mockDeleteFact.mockResolvedValue({ ok: true });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));

    // Edit, from the page menu: each field starts with the fact as saved, its date stamp off.
    expect(ui.getByTestId("memory-field-f1").props.value).toBe("Is building Recall with Expo");
    expect(ui.getByTestId("memory-field-f2").props.value).toBe("Recall uses FastAPI");

    await fireEvent.changeText(ui.getByTestId("memory-field-f2"), "Recall uses FastAPI and Neon");
    await fireEvent.press(ui.getByTestId("memory-field-remove-f1"));
    expect(ui.queryByTestId("memory-field-f1")).toBeNull();
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });

    expect(mockDeleteFact).toHaveBeenCalledTimes(1);
    expect(mockDeleteFact).toHaveBeenCalledWith("f1");
    expect(mockEditFact).toHaveBeenCalledTimes(1);
    expect(mockEditFact).toHaveBeenCalledWith("f2", "Recall uses FastAPI and Neon");
    // Saved: the edit ends, and a fact is left, so the page stays open.
    expect(ui.queryByTestId("memory-field-f2")).toBeNull();
    expect(ui.queryByTestId("memory-edit-save")).toBeNull();
    expect(mockRouter.back).not.toHaveBeenCalled();
  });

  it("writes nothing for a field left as it was", async () => {
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    // Spaces around the words are not a change.
    await fireEvent.changeText(ui.getByTestId("memory-field-f2"), "  Recall uses FastAPI ");
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });

    expect(mockEditFact).not.toHaveBeenCalled();
    expect(mockDeleteFact).not.toHaveBeenCalled();
    expect(ui.queryByTestId("memory-field-f2")).toBeNull();
  });

  it("deletes a fact whose field was cleared", async () => {
    mockDeleteFact.mockResolvedValue({ ok: true });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    await fireEvent.changeText(ui.getByTestId("memory-field-f2"), "   ");
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });

    expect(mockDeleteFact).toHaveBeenCalledTimes(1);
    expect(mockDeleteFact).toHaveBeenCalledWith("f2");
    expect(mockEditFact).not.toHaveBeenCalled();
  });

  it("stops at a failed write, says so and keeps the edit with what was typed", async () => {
    mockEditFact.mockResolvedValue({ ok: false, failure: "failed" });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    await fireEvent.changeText(ui.getByTestId("memory-field-f1"), "Builds Recall");
    await fireEvent.changeText(ui.getByTestId("memory-field-f2"), "Recall uses Neon");
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });

    expect(mockEditFact).toHaveBeenCalledTimes(1);
    expect(mockEditFact).toHaveBeenCalledWith("f1", "Builds Recall");
    expect(mockFeedback.error).toHaveBeenCalledWith("memory.save_failed");
    expect(ui.getByTestId("memory-field-f1").props.value).toBe("Builds Recall");
    expect(ui.getByTestId("memory-field-f2").props.value).toBe("Recall uses Neon");
    expect(ui.getByTestId("memory-edit-save")).toBeTruthy();
  });

  it("says why a write was refused in the failure's own words", async () => {
    mockEditFact.mockResolvedValue({ ok: false, failure: "busy" });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    await fireEvent.changeText(ui.getByTestId("memory-field-f2"), "Recall uses Neon");
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });
    expect(mockFeedback.error).toHaveBeenCalledWith("memory.busy");
  });

  it("discards the edit on Cancel", async () => {
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    await fireEvent.changeText(ui.getByTestId("memory-field-f2"), "Something else");
    await fireEvent.press(ui.getByTestId("memory-field-remove-f1"));
    await fireEvent.press(ui.getByTestId("memory-edit-cancel"));

    expect(mockEditFact).not.toHaveBeenCalled();
    expect(mockDeleteFact).not.toHaveBeenCalled();
    expect(ui.queryByTestId("memory-field-f2")).toBeNull();
    expect(ui.getByText("Is building Recall with Expo")).toBeTruthy();
    expect(ui.getByText("Recall uses FastAPI")).toBeTruthy();

    // A new edit starts from the saved facts, not the discarded words.
    await fireEvent.press(ui.getByTestId("memory-edit"));
    expect(ui.getByTestId("memory-field-f1")).toBeTruthy();
    expect(ui.getByTestId("memory-field-f2").props.value).toBe("Recall uses FastAPI");
  });

  it("goes back once every fact of the page is removed and saved", async () => {
    mockDeleteFact.mockResolvedValue({ ok: true });
    const ui = await render(<MemoryDocumentScreen />);
    await fireEvent.press(ui.getByTestId("memory-edit"));
    await fireEvent.press(ui.getByTestId("memory-field-remove-f1"));
    await fireEvent.press(ui.getByTestId("memory-field-remove-f2"));
    await act(async () => {
      fireEvent.press(ui.getByTestId("memory-edit-save"));
      await flush();
    });

    expect(mockDeleteFact).toHaveBeenCalledTimes(2);
    expect(mockDeleteFact).toHaveBeenCalledWith("f1");
    expect(mockDeleteFact).toHaveBeenCalledWith("f2");
    expect(mockRouter.back).toHaveBeenCalledTimes(1);
  });

  it("loads when opened from a link and says when the page is gone", async () => {
    mockKey = "area:unknown";
    const ui = await render(<MemoryDocumentScreen />);
    expect(mockLoad).toHaveBeenCalled();
    await fireEvent.press(ui.getByText("memory.document_gone"));
    expect(mockRouter.back).toHaveBeenCalled();
  });

  it("says the pages failed to load instead of calling the page gone, and retries", async () => {
    mockKey = "area:unknown";
    mockDocuments = [];
    mockError = true;
    const ui = await render(<MemoryDocumentScreen />);
    expect(ui.queryByText("memory.document_gone")).toBeNull();
    mockLoad.mockClear();
    await fireEvent.press(ui.getByText("common.load_failed"));
    expect(mockLoad).toHaveBeenCalledTimes(1);
  });
});
