import { fireEvent, render } from "@testing-library/react-native";

import SharedChatScreen from "@/features/sharing/screens/SharedChatScreen";
import { routeShareId, sharedMessageMarkdown } from "@/features/sharing/model/sharedMessage";
import { ApiRequestError } from "@/lib/api/errorBody";

const mockGet = jest.fn();
let mockParams: { id?: string } = {};

jest.mock("expo-router", () => ({ useLocalSearchParams: () => mockParams }));
let mockToken: string | null = "tok";
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: mockToken }) }));
jest.mock("@/hooks/useAccountViewOwner", () => ({
  useAccountViewOwner: () => ({ key: "view", isCurrent: () => true }),
}));
jest.mock("@/lib/api", () => ({ api: { getSharedChat: (...args: unknown[]) => mockGet(...args) } }));
// The chat's renderers, as plain text: what each message is handed is what is asserted.
jest.mock("@/components/markdown/MarkdownContent", () => {
  const { Text: MockText } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    MarkdownContent: ({ content }: { content: string }) => {
      if (content === "cannot be drawn") throw new Error("renderer failed");
      return <MockText testID="user-markdown">{content}</MockText>;
    },
  };
});
jest.mock("@/components/markdown/ReplyMarkdown", () => {
  const { Text: MockText } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    ReplyMarkdown: ({ content }: { content: string }) => {
      if (content === "cannot be drawn") throw new Error("renderer failed");
      return <MockText testID="reply-markdown">{content}</MockText>;
    },
  };
});

jest.mock("@/components/markdown/FallbackMarkdown", () => {
  const { Text: MockText } = jest.requireActual<typeof import("react-native")>("react-native");
  return { FallbackMarkdown: ({ content }: { content: string }) => <MockText testID="fallback-markdown">{content}</MockText> };
});
jest.mock("@/lib/sentry", () => ({ reportBoundaryError: jest.fn() }));

const ID = "aaaaaaaaaaaaaaaaaaaaaa";

beforeEach(() => {
  jest.clearAllMocks();
  mockParams = { id: ID };
  mockToken = "tok";
});

it("draws the link's copy read-only, each message with the chat's renderer", async () => {
  mockGet.mockResolvedValue({
    id: ID,
    title: "Quadratics",
    locale: "en",
    created_at: "2026-11-30T10:00:00Z",
    messages: [
      { role: "user", content: "Solve this\n[photo]" },
      { role: "assistant", content: "**x = 2**" },
    ],
  });
  const ui = await render(<SharedChatScreen />);

  expect(mockGet).toHaveBeenCalledWith("tok", ID);
  expect(ui.getByText("Quadratics")).toBeTruthy();
  expect(ui.getByText("shared_chat.note")).toBeTruthy();
  expect(ui.getByTestId("user-markdown").props.children).toBe("Solve this\n*share.attachment_photo*");
  expect(ui.getByTestId("reply-markdown").props.children).toBe("**x = 2**");
  // Read-only: no composer, no send.
  expect(ui.queryByPlaceholderText(/./)).toBeNull();
});

it("keeps a message that cannot be drawn to itself: the rest of the chat stays", async () => {
  // React logs every caught render error; what stays on screen is the point.
  const consoleError = jest.spyOn(console, "error").mockImplementation(() => {});
  mockGet.mockResolvedValue({
    id: ID,
    title: "Quadratics",
    locale: "en",
    created_at: "2026-11-30T10:00:00Z",
    messages: [
      { role: "user", content: "Solve this" },
      { role: "assistant", content: "cannot be drawn" },
      { role: "assistant", content: "**x = 2**" },
    ],
  });
  try {
    const ui = await render(<SharedChatScreen />);
    expect(ui.getByText("Quadratics")).toBeTruthy();
    expect(ui.getByTestId("fallback-markdown").props.children).toBe("cannot be drawn");
    expect(ui.getByTestId("reply-markdown").props.children).toBe("**x = 2**");
  } finally {
    consoleError.mockRestore();
  }
});

it("keeps a question that cannot be drawn to itself: the replies stay", async () => {
  const consoleError = jest.spyOn(console, "error").mockImplementation(() => {});
  mockGet.mockResolvedValue({
    id: ID,
    title: "Quadratics",
    locale: "en",
    created_at: "2026-11-30T10:00:00Z",
    messages: [
      { role: "user", content: "cannot be drawn" },
      { role: "assistant", content: "**x = 2**" },
    ],
  });
  try {
    const ui = await render(<SharedChatScreen />);
    expect(ui.getByTestId("fallback-markdown").props.children).toBe("cannot be drawn");
    expect(ui.getByTestId("reply-markdown").props.children).toBe("**x = 2**");
  } finally {
    consoleError.mockRestore();
  }
});

it("says the link is not available when it was deleted", async () => {
  mockGet.mockRejectedValue(new ApiRequestError(404, JSON.stringify({ detail: { code: "not_found" } })));
  const ui = await render(<SharedChatScreen />);

  expect(ui.getByText("shared_chat.gone_title")).toBeTruthy();
});

it("reads nothing for a route id that is no link's", async () => {
  mockParams = { id: "../chats" };
  const ui = await render(<SharedChatScreen />);

  expect(mockGet).not.toHaveBeenCalled();
  expect(ui.getByText("shared_chat.gone_title")).toBeTruthy();
});

it("offers a retry when the copy could not be read", async () => {
  mockGet.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({
    id: ID,
    title: null,
    locale: "en",
    created_at: "2026-11-30T10:00:00Z",
    messages: [],
  });
  const ui = await render(<SharedChatScreen />);
  expect(ui.getByText("common.load_failed")).toBeTruthy();

  await fireEvent.press(ui.getByText("common.retry"));
  expect(ui.getByText("shared_chat.title")).toBeTruthy();
});

describe("shared message helpers", () => {
  it.each([
    ["aaaaaaaaaaaaaaaaaaaaaa", "aaaaaaaaaaaaaaaaaaaaaa"],
    ["Ab-_0123456789abcdef", "Ab-_0123456789abcdef"],
    ["short", undefined],
    ["../chats", undefined],
    [["aaaaaaaaaaaaaaaaaaaaaa"], undefined],
    [undefined, undefined],
  ])("reads %p as %p", (param, id) => {
    expect(routeShareId(param)).toBe(id);
  });

  it("names a photo or file line and leaves typed brackets alone", () => {
    expect(sharedMessageMarkdown("a\n [photo] \n[file]\n[photo] here", { photo: "Photo", file: "File" })).toBe(
      "a\n*Photo*\n*File*\n[photo] here",
    );
  });
});

it("reads the link signed out too: holding the link is the permission", async () => {
  mockToken = null;
  mockGet.mockResolvedValue({ id: ID, title: "Quadratics", locale: "en", created_at: "2026-11-30T10:00:00Z", messages: [] });
  const ui = await render(<SharedChatScreen />);

  expect(mockGet).toHaveBeenCalledWith(null, ID);
  expect(await ui.findByText("Quadratics")).toBeTruthy();
});
