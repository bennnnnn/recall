import { Alert } from "react-native";
import { fireEvent, render, waitFor } from "@testing-library/react-native";

import DataControlsScreen from "@/features/account/screens/DataControlsScreen";
import fixture from "../../../../../../docs/fixtures/error_codes.json";
import { SharingUnavailableError } from "@/lib/share/unavailable";
import { forgetAllChats, invalidateChatListCache } from "@/features/chat/model/chatListCache";

const mockUpdateUser = jest.fn();
const mockDeviceGeo = jest.fn();
const mockConfirm = jest.fn();
const mockExport = jest.fn();
const mockCancelExport = jest.fn();
const mockDeleteAccount = jest.fn();
const mockDeleteAllChats = jest.fn();
const mockReplace = jest.fn();
const mockReportError = jest.fn();
let mockProgress = "idle";
let mockUser: Record<string, unknown>;

jest.mock("expo-router", () => ({
  Redirect: () => null, useFocusEffect: () => {},
  router: { push: jest.fn() },
  useRouter: () => ({ replace: mockReplace }),
  useNavigation: () => ({ setOptions: jest.fn() }),
}));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({
    token: "tok",
    user: mockUser,
    updateUser: mockUpdateUser,
  }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/features/account/hooks/useDataControls", () => ({
  useDataControls: () => ({
    progress: mockProgress,
    exportData: mockExport,
    cancelExport: mockCancelExport,
    deleteAccount: mockDeleteAccount,
  }),
}));
jest.mock("@/lib/api", () => ({
  api: { archiveAllChats: jest.fn(), deleteAllChats: (...args: unknown[]) => mockDeleteAllChats(...args) },
}));
jest.mock("@/ui/overlay/dialogs", () => ({
  confirmDialog: (...args: unknown[]) => mockConfirm(...args),
  alertDialog: jest.fn(),
}));
jest.mock("@/features/chat/model/chatListCache", () => ({
  invalidateChatListCache: jest.fn(),
  forgetAllChats: jest.fn(() => Promise.resolve()),
}));
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (...args: unknown[]) => mockReportError(...args),
}));
jest.mock("@/lib/deviceLocation", () => ({ requestDeviceGeo: () => mockDeviceGeo() }));
jest.mock("@/lib/expoRuntime", () => ({ canUseDeviceLocation: () => true }));
jest.mock("@/hooks/useAccountViewOwner", () => ({ useAccountViewOwner: () => ({ key: "k", isCurrent: () => true }) }));
jest.mock("@/ui/controls/StackBackButton", () => ({
  StackBackButton: () => null,
  plainHeaderItems: () => [],
}));

beforeEach(() => {
  jest.clearAllMocks();
  mockUser = { name: "bini", location: null, location_enabled: false };
  mockUpdateUser.mockResolvedValue(undefined);
  mockConfirm.mockResolvedValue(true);
  mockExport.mockResolvedValue(true);
  mockDeleteAllChats.mockResolvedValue(undefined);
  mockProgress = "idle";
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
});

it("opens with web search, image search (both on by default) and location, each saying what it does", async () => {
  const view = await render(<DataControlsScreen />);
  for (const name of ["settings.web_search", "settings.image_search"]) {
    expect(view.getByRole("switch", { name }).props.accessibilityState.checked).toBe(true);
  }
  expect(view.getByText("settings.use_current_location")).toBeTruthy();
  // Two switches, each with its own line (owner, 2026-12-06); location serves nearby,
  // directions and local asks.
  expect(view.getByText("settings.web_search_desc")).toBeTruthy();
  expect(view.getByText("settings.image_search_desc")).toBeTruthy();
  expect(view.getByText("settings.use_current_location_desc")).toBeTruthy();
  // The policy itself lives once, under About.
  expect(view.queryByText("privacy.title")).toBeNull();
});

it.each([
  ["settings.web_search", { web_search_enabled: false }],
  ["settings.image_search", { image_search_enabled: false }],
])("turns %s off for the account, alone", async (name, patch) => {
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByRole("switch", { name }));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith(patch));
  expect(mockUpdateUser).toHaveBeenCalledTimes(1);
});

it("shows each search switch as the account saved it", async () => {
  mockUser = { ...mockUser, web_search_enabled: true, image_search_enabled: false };
  const view = await render(<DataControlsScreen />);
  expect(view.getByRole("switch", { name: "settings.web_search" }).props.accessibilityState.checked).toBe(true);
  expect(view.getByRole("switch", { name: "settings.image_search" }).props.accessibilityState.checked).toBe(false);
});

it("turns location on with the device's place", async () => {
  mockDeviceGeo.mockResolvedValue({ status: "granted", geo: { label: "Addis Ababa, Ethiopia" } });
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByRole("switch", { name: "settings.use_current_location" }));
  await waitFor(() =>
    expect(mockUpdateUser).toHaveBeenCalledWith({
      location_enabled: true,
      location: "Addis Ababa, Ethiopia",
    }),
  );
});

it.each([
  [null, false],
  [false, false],
  [true, true],
])("draws a Location switch the server reports %p as %p (never chosen reads off)", async (enabled, on) => {
  mockUser = { name: "bini", location: null, location_enabled: enabled };
  const view = await render(<DataControlsScreen />);
  const location = view.getByRole("switch", { name: "settings.use_current_location" });
  expect(location.props.accessibilityState.checked).toBe(on);
});

it("turns location off as the user's own choice, clearing the place", async () => {
  mockUser = { name: "bini", location: "Oakland, CA", location_enabled: true };
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByRole("switch", { name: "settings.use_current_location" }));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ location_enabled: false, location: null }));
});

it("clears all chats only after a confirmation that says what stays", async () => {
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.delete_all_chats"));
  await waitFor(() => expect(mockDeleteAllChats).toHaveBeenCalledWith("tok"));
  expect(mockConfirm).toHaveBeenCalledWith(
    expect.objectContaining({
      title: "settings.delete_all_chats_title",
      message: "settings.delete_all_chats_body",
      destructive: true,
    }),
  );
  // As the drawer's delete: the open chat, threads and files go with the list (forgetAllChats).
  await waitFor(() => expect(forgetAllChats).toHaveBeenCalledTimes(1));
});

it("archives every chat and drops the rows the drawer shows with the list", async () => {
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.archive_all_chats"));
  await waitFor(() => expect(invalidateChatListCache).toHaveBeenCalledWith({ rowsRemoved: true }));
  expect(mockConfirm).toHaveBeenCalledWith(
    expect.objectContaining({
      title: "settings.archive_all_confirm",
      message: "settings.archive_all_body",
      confirmLabel: "chat.archive",
    }),
  );
});

it("keeps every chat when the clear is cancelled", async () => {
  mockConfirm.mockResolvedValue(false);
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.delete_all_chats"));
  await waitFor(() => expect(mockConfirm).toHaveBeenCalled());
  expect(mockDeleteAllChats).not.toHaveBeenCalled();
});

it("exports only after a confirmation that says what the file holds", async () => {
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.export"));
  await waitFor(() => expect(mockExport).toHaveBeenCalled());
  expect(mockConfirm).toHaveBeenCalledWith(
    expect.objectContaining({ title: "settings.export_confirm_title", message: "settings.export_confirm_body" }),
  );
});

it.each([
  // As the API sends it (docs/fixtures/error_codes.json).
  ["a refused export (one running, or a few an hour)", fixture.export_busy, "settings.export_busy"],
  ["any other failure", { status: 500, detail: "x" }, "settings.export_failed"],
])("says why an export did not happen: %s", async (_name, refusal, words) => {
  const { ApiRequestError } = jest.requireActual("@/lib/api/errorBody");
  const detail = refusal.detail;
  mockConfirm.mockResolvedValue(true);
  mockExport.mockRejectedValueOnce(new ApiRequestError(refusal.status, JSON.stringify({ detail })));
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.export"));
  await waitFor(() => expect(mockReportError).toHaveBeenCalledWith(null, words));
});

// A build without expo-sharing on Android (lib/share/file.ts): an update is the fix, not "failed".
it("says to update the app when this build cannot share the export file", async () => {
  mockConfirm.mockResolvedValue(true);
  mockExport.mockRejectedValueOnce(new SharingUnavailableError());
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.export"));
  await waitFor(() => expect(mockReportError).toHaveBeenCalledWith(null, "common.share_needs_update"));
});

it("shows the export in progress with a way to cancel it", async () => {
  mockProgress = "exporting";
  const view = await render(<DataControlsScreen />);
  expect(view.getByText("settings.export_progress")).toBeTruthy();
  await fireEvent.press(view.getByText("common.cancel"));
  expect(mockCancelExport).toHaveBeenCalled();
});

it("deletes the account only after a confirmation that lists what is lost", async () => {
  mockDeleteAccount.mockResolvedValue("deleted");
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.delete"));
  await waitFor(() => expect(mockDeleteAccount).toHaveBeenCalled());
  expect(mockConfirm).toHaveBeenCalledWith(
    expect.objectContaining({ title: "delete.title", message: "delete.message", destructive: true }),
  );
  await waitFor(() => expect(mockReplace).toHaveBeenCalledWith("/login"));
});

it("closing the Apple sheet during delete shows no error and stays", async () => {
  mockDeleteAccount.mockResolvedValue("cancelled");
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.delete"));
  await waitFor(() => expect(mockDeleteAccount).toHaveBeenCalled());
  expect(mockReplace).not.toHaveBeenCalled();
  expect(mockReportError).not.toHaveBeenCalled();
});

it("a failed delete says so", async () => {
  mockDeleteAccount.mockResolvedValue("failed");
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.delete"));
  await waitFor(() =>
    expect(mockReportError).toHaveBeenCalledWith(null, "settings.delete_failed"),
  );
  expect(mockReplace).not.toHaveBeenCalled();
});

it("a delete refused while Recall is unavailable says so, to try again in a moment", async () => {
  mockDeleteAccount.mockResolvedValue("unavailable");
  const view = await render(<DataControlsScreen />);
  await fireEvent.press(view.getByText("settings.delete"));
  await waitFor(() =>
    expect(mockReportError).toHaveBeenCalledWith(null, "common.service_unavailable"),
  );
  expect(mockReplace).not.toHaveBeenCalled();
});

it("shows the account deletion in progress", async () => {
  mockProgress = "deleting";
  const view = await render(<DataControlsScreen />);
  expect(view.getByText("settings.delete_progress")).toBeTruthy();
});

it("has no row to withdraw the outside-AI agreement (owner, 2026-11-25)", async () => {
  mockUser = { ...mockUser, ai_data_consent_at: "2026-10-19T09:00:00Z" };
  const view = await render(<DataControlsScreen />);
  expect(view.queryByText(/settings\.ai_consent/)).toBeNull();
});
