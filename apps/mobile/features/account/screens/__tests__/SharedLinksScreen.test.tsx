import { act, fireEvent, render } from "@testing-library/react-native";
import { Alert } from "react-native";

import SharedLinksScreen from "@/features/account/screens/SharedLinksScreen";
import { ApiRequestError } from "@/lib/api/errorBody";

const mockList = jest.fn();
const mockDelete = jest.fn();
const mockDeleteAll = jest.fn();
const mockLinkSheet = jest.fn(async (_options: { url: string; title?: string | null }) => {});

jest.mock("expo-router", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  return { useFocusEffect: (callback: () => void) => React.useEffect(callback, [callback]) };
});
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: "token" }) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@shopify/flash-list", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  return {
    FlashList: (props: {
      data: unknown[];
      renderItem: (args: { item: unknown; index: number }) => React.ReactNode;
      keyExtractor: (item: unknown, index: number) => string;
      ListFooterComponent?: React.ReactElement;
      ListHeaderComponent?: React.ReactElement;
    }) =>
      React.createElement(
        React.Fragment,
        null,
        props.ListHeaderComponent ?? null,
        ...props.data.map((item, index) =>
          React.createElement(React.Fragment, { key: props.keyExtractor(item, index) }, props.renderItem({ item, index })),
        ),
        props.ListFooterComponent ?? null,
      ),
  };
});
jest.mock("@/lib/api", () => ({
  api: {
    listShareLinks: (...args: unknown[]) => mockList(...args),
    deleteShareLink: (...args: unknown[]) => mockDelete(...args),
    deleteAllShareLinks: (...args: unknown[]) => mockDeleteAll(...args),
  },
}));
jest.mock("@/lib/share/text", () => ({
  presentLinkShareSheet: (options: { url: string; title?: string | null }) => mockLinkSheet(options),
}));
jest.mock("@/lib/haptics", () => ({ ...jest.requireActual("@/lib/haptics"), notifyDestructive: jest.fn() }));

const link = (id: string, title: string | null) => ({
  id,
  url: `https://recall.example/s/${id}`,
  chat_id: `chat-${id}`,
  title,
  created_at: "2026-11-30T10:00:00Z",
});

/** Presses the confirm dialog's destructive button. */
async function confirmLastDialog() {
  const buttons = (Alert.alert as jest.Mock).mock.calls.at(-1)[2];
  const confirm = buttons.find((button: { style?: string }) => button.style === "destructive").onPress;
  await act(async () => { await confirm(); });
}

beforeEach(() => {
  jest.clearAllMocks();
  mockList.mockReset();
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
});
afterEach(() => jest.restoreAllMocks());

it("lists each shared link by title and date", async () => {
  mockList.mockResolvedValue([link("aaaaaaaaaaaaaaaaaaaaaa", "Quadratics"), link("bbbbbbbbbbbbbbbbbbbbbb", null)]);
  const ui = await render(<SharedLinksScreen />);

  expect(ui.getByText("Quadratics")).toBeTruthy();
  expect(ui.getByText("common.untitled")).toBeTruthy();
  expect(ui.getAllByText(/2026/).length).toBe(2);
  expect(ui.getByText("settings.shared_links_delete_all")).toBeTruthy();
});

// A failed read under rows already shown said nothing (auth review, 2026-12-21): the rows stay,
// under a line saying they may be out of date.
it("says the list may be out of date when a later read fails, keeping the rows shown", async () => {
  jest.useFakeTimers();
  try {
    const { reportDisconnected, reportReconnected } = jest.requireActual<typeof import("@/lib/network/reconnectRefresh")>(
      "@/lib/network/reconnectRefresh",
    );
    mockList
      .mockResolvedValueOnce([link("aaaaaaaaaaaaaaaaaaaaaa", "Quadratics")])
      .mockRejectedValue(new Error("offline"));
    const ui = await render(<SharedLinksScreen />);
    await act(async () => {});
    expect(ui.queryByText("settings.list_refresh_failed")).toBeNull();
    await act(async () => {
      jest.advanceTimersByTime(1000);
      reportDisconnected();
      reportReconnected();
      await jest.advanceTimersByTimeAsync(10_000);
    });
    expect(mockList.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(ui.getByText("Quadratics")).toBeTruthy();
    expect(ui.getByText("settings.list_refresh_failed")).toBeTruthy();
  } finally {
    jest.useRealTimers();
  }
});

it("says there are none when the user shared nothing", async () => {
  mockList.mockResolvedValue([]);
  const ui = await render(<SharedLinksScreen />);
  expect(await ui.findByText("settings.shared_links_empty")).toBeTruthy();
});

it("offers a retry when the read fails, never an empty list", async () => {
  mockList.mockRejectedValueOnce(new Error("offline")).mockResolvedValue([]);
  const ui = await render(<SharedLinksScreen />);
  expect(await ui.findByText("common.load_failed")).toBeTruthy();
  expect(ui.queryByText("settings.shared_links_empty")).toBeNull();
  await fireEvent.press(ui.getByText("common.retry"));
  expect(await ui.findByText("settings.shared_links_empty")).toBeTruthy();
});

// Sharing switched off on the server answers the list 404: an error page whose Retry never worked.
it("says sharing links isn't available when the server has it off, with no Retry", async () => {
  mockList.mockRejectedValue(new ApiRequestError(404, JSON.stringify({ detail: { code: "not_found", message: "Not Found" } })));
  const ui = await render(<SharedLinksScreen />);
  expect(await ui.findByText("share.link_unavailable")).toBeTruthy();
  expect(ui.queryByText("common.retry")).toBeNull();
  expect(ui.queryByText("common.load_failed")).toBeNull();
});

// Switched off while links show: they no longer open, and every later read is refused the same
// way, so the page says so in their place, never "may be out of date" over them (review of #3197).
it("says sharing links isn't available in place of the rows when the server turns it off", async () => {
  jest.useFakeTimers();
  try {
    const { reportDisconnected, reportReconnected } = jest.requireActual<typeof import("@/lib/network/reconnectRefresh")>(
      "@/lib/network/reconnectRefresh",
    );
    mockList.mockResolvedValueOnce([link("aaaaaaaaaaaaaaaaaaaaaa", "Quadratics")])
      .mockRejectedValue(new ApiRequestError(404, JSON.stringify({ detail: { code: "not_found", message: "Not Found" } })));
    const ui = await render(<SharedLinksScreen />);
    expect(await ui.findByText("Quadratics")).toBeTruthy();
    await act(async () => {
      jest.advanceTimersByTime(1000);
      reportDisconnected();
      reportReconnected();
      await jest.advanceTimersByTimeAsync(10_000);
    });
    expect(mockList).toHaveBeenCalledTimes(2);
    expect(ui.getByText("share.link_unavailable")).toBeTruthy();
    expect(ui.queryByText("Quadratics")).toBeNull();
    expect(ui.queryByText("settings.list_refresh_failed")).toBeNull();
    // A later read that fails another way never brings the dead links back.
    mockList.mockRejectedValue(new Error("offline"));
    await act(async () => {
      reportDisconnected();
      reportReconnected();
      await jest.advanceTimersByTimeAsync(10_000);
    });
    expect(mockList).toHaveBeenCalledTimes(3);
    expect(ui.queryByText("Quadratics")).toBeNull();
    expect(ui.getByText("common.load_failed")).toBeTruthy();
  } finally {
    jest.useRealTimers();
  }
});

it("deletes one link after its confirmation", async () => {
  mockList.mockResolvedValue([link("aaaaaaaaaaaaaaaaaaaaaa", "Quadratics"), link("bbbbbbbbbbbbbbbbbbbbbb", "Essay")]);
  mockDelete.mockResolvedValue(undefined);
  const ui = await render(<SharedLinksScreen />);

  await fireEvent.press(ui.getByLabelText("common.delete, Quadratics"));
  expect(mockDelete).not.toHaveBeenCalled();
  await confirmLastDialog();

  expect(mockDelete).toHaveBeenCalledWith("token", "aaaaaaaaaaaaaaaaaaaaaa");
  expect(ui.queryByText("Quadratics")).toBeNull();
  expect(ui.getByText("Essay")).toBeTruthy();
});

it("deletes every link after one confirmation", async () => {
  mockList.mockResolvedValue([link("aaaaaaaaaaaaaaaaaaaaaa", "Quadratics")]);
  mockDeleteAll.mockResolvedValue(undefined);
  const ui = await render(<SharedLinksScreen />);

  await fireEvent.press(ui.getByText("settings.shared_links_delete_all"));
  const [title, message, buttons] = (Alert.alert as jest.Mock).mock.calls.at(-1);
  expect([title, message]).toEqual(["settings.shared_links_delete_all_title", "settings.shared_links_delete_all_body"]);
  expect(buttons.map((button: { text: string }) => button.text)).toEqual(["common.cancel", "common.delete"]);
  await confirmLastDialog();

  expect(mockDeleteAll).toHaveBeenCalledWith("token");
  expect(ui.getByText("settings.shared_links_empty")).toBeTruthy();
});

it("sends a link again through the share sheet", async () => {
  mockList.mockResolvedValue([link("aaaaaaaaaaaaaaaaaaaaaa", "Quadratics")]);
  const ui = await render(<SharedLinksScreen />);

  await fireEvent.press(ui.getByLabelText("common.share, Quadratics"));

  expect(mockLinkSheet).toHaveBeenCalledWith({
    url: "https://recall.example/s/aaaaaaaaaaaaaaaaaaaaaa",
    title: "Quadratics",
  });
});
