import { act, fireEvent, render, screen } from "@testing-library/react-native";

import { AskName } from "@/features/auth/components/AskName";
import { resetNameAskedForTest } from "@/features/auth/model/nameAsk";
import type { User } from "@/lib/api";
import { isWelcomePageOpen } from "@/ui/overlay/fullScreenOpen";

let mockUser: Partial<User> | null = null;
let mockPath = "/";
const mockUpdateUser = jest.fn<Promise<void>, [Partial<User>]>();
jest.mock("expo-file-system/legacy", () => ({ documentDirectory: null }));
jest.mock("expo-router", () => ({ usePathname: () => mockPath }));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ updateUser: mockUpdateUser }),
  useAuthOptional: () => ({ user: mockUser }),
}));

const TITLE = "login.name_title";
const settle = () => act(async () => { await jest.advanceTimersByTimeAsync(700); });
const press = (text: string) => act(async () => { fireEvent.press(screen.getByText(text)); });
async function open() {
  const view = await render(<AskName />);
  await settle();
  return view;
}

beforeEach(async () => {
  jest.useFakeTimers();
  mockUser = { id: "a", name: null, sign_in_provider: "email" };
  mockPath = "/";
  mockUpdateUser.mockReset().mockResolvedValue(undefined);
  await resetNameAskedForTest();
});
afterEach(() => jest.useRealTimers());

it("asks a new email account its name and saves it", async () => {
  await open();
  expect(screen.getByText(TITLE)).toBeTruthy();
  expect(isWelcomePageOpen()).toBe(true);
  await act(async () => { fireEvent.changeText(screen.getByLabelText("settings.name_label"), "  Maya  Lee "); });
  await press("common.next");
  expect(mockUpdateUser).toHaveBeenCalledWith({ name: "Maya Lee" });
  expect(screen.queryByText(TITLE)).toBeNull();
  expect(isWelcomePageOpen()).toBe(false);
});

it("can be skipped, and does not ask that account again", async () => {
  const view = await open();
  await press("common.skip");
  expect(mockUpdateUser).not.toHaveBeenCalled();
  expect(screen.queryByText(TITLE)).toBeNull();
  await view.unmount();
  await open();
  expect(screen.queryByText(TITLE)).toBeNull();
});

it("stays with the name typed when it could not be saved, or was left empty", async () => {
  mockUpdateUser.mockRejectedValue(new Error("offline"));
  await open();
  await press("common.next");
  expect(screen.getByText("settings.name_invalid")).toBeTruthy();
  await act(async () => { fireEvent.changeText(screen.getByLabelText("settings.name_label"), "Maya"); });
  await press("common.next");
  expect(screen.getByText("settings.profile_save_failed")).toBeTruthy();
  expect(screen.getByLabelText("settings.name_label").props.value).toBe("Maya");
});

it.each<[string, () => void]>([
  ["nobody signed in", () => { mockUser = null; }],
  ["an account with a name", () => { mockUser = { ...mockUser, name: "Maya" }; }],
  ["an Apple account that hid its name", () => { mockUser = { ...mockUser, sign_in_provider: "apple" }; }],
  ["another screen", () => { mockPath = "/consent"; }],
])("does not ask for %s", async (_, arrange) => {
  arrange();
  await open();
  expect(screen.queryByText(TITLE)).toBeNull();
});

it("goes with its account when that is signed out", async () => {
  const view = await open();
  mockUser = null;
  await view.rerender(<AskName />);
  expect(screen.queryByText(TITLE)).toBeNull();
  expect(isWelcomePageOpen()).toBe(false);
});
