import type { ReactNode } from "react";
import { Alert } from "react-native";
import { act, fireEvent, render, waitFor } from "@testing-library/react-native";

import { Type } from "@/lib/theme/type";
import ProfileSettingsScreen from "@/features/account/screens/ProfileSettingsScreen";

const hidden = { includeHiddenElements: true };
const mockUpdateUser = jest.fn();
const mockPickProfilePhoto = jest.fn();
const mockUploadPhoto = jest.fn();
let mockUser: Record<string, unknown>;
let mockLanguage = "en";

jest.mock("react-i18next", () => ({
  ...jest.requireActual("react-i18next"),
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: mockLanguage } }),
}));

jest.mock("expo-router", () => ({ Redirect: () => null, useFocusEffect: () => {}, router: { push: jest.fn() } }));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "tok", user: mockUser, updateUser: mockUpdateUser }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
const mockReport = jest.fn();
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (_feedback: unknown, message: string) => mockReport(message),
}));
jest.mock("@/lib/i18n/deviceLanguage", () => ({
  ...jest.requireActual("@/lib/i18n/deviceLanguage"),
  deviceRegion: () => "KE",
}));
jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.recall.test" }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/lib/api", () => ({ api: { cancelAttachment: jest.fn() } }));
jest.mock("@/features/account/model/profilePhoto", () => ({
  pickProfilePhoto: (...args: unknown[]) => mockPickProfilePhoto(...args),
  discardProfilePhoto: jest.fn(),
}));
jest.mock("@/features/attachments/model/attachments", () => ({
  uploadChatAttachment: (...args: unknown[]) => mockUploadPhoto(...args),
  PhotoLibraryPermissionError: class extends Error {},
  NativePickerBusyError: class extends Error {},
  NativePickerTimeoutError: class extends Error {},
}));
jest.mock("@/ui/overlay/Sheet", () => {
  const { View: RNView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    Sheet: ({ children, footer, visible }: { children: ReactNode; footer?: ReactNode; visible: boolean }) =>
      visible ? <RNView>{children}{footer}</RNView> : null,
  };
});

beforeEach(() => {
  jest.clearAllMocks();
  mockLanguage = "en";
  mockUser = {
    id: "22222222-2222-4222-8222-222222222222",
    name: "bini",
    email: "dev@recall.local",
    age: 54,
    country: "Ethiopia",
    job: null,
    location: null,
    location_enabled: false,
  };
  mockUpdateUser.mockResolvedValue(undefined);
  mockPickProfilePhoto.mockResolvedValue(null);
  mockUploadPhoto.mockResolvedValue("11111111-1111-4111-8111-111111111111");
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
});

it("shows the name and the facts about you; location lives under Privacy", async () => {
  const { getByText, queryByText } = await render(<ProfileSettingsScreen />);
  // Capitalised as Home greets it; the account stores "bini".
  expect(getByText("Bini")).toBeTruthy();
  expect(getByText("settings.about_you")).toBeTruthy();
  expect(getByText("54")).toBeTruthy();
  expect(getByText("Ethiopia")).toBeTruthy();
  expect(getByText("settings.not_set")).toBeTruthy();
  expect(queryByText("settings.use_current_location")).toBeNull();
});

it("writes the profile editor's name and Save at the app's body size", async () => {
  const { getByDisplayValue, getByLabelText, getByText } = await render(<ProfileSettingsScreen />);
  await fireEvent.press(getByLabelText("settings.edit_profile"));
  expect(getByDisplayValue("bini")).toHaveStyle({ fontSize: Type.body.fontSize });
  expect(getByText("common.save")).toHaveStyle({ fontSize: Type.body.fontSize });
});

it("opens the profile editor from the avatar and saves the name", async () => {
  const { getByDisplayValue, getByLabelText, queryByTestId, queryByText } =
    await render(<ProfileSettingsScreen />);

  expect(queryByTestId("settings-profile-sheet")).toBeNull();
  await fireEvent.press(getByLabelText("settings.edit_profile"));
  expect(queryByTestId("settings-profile-sheet")).toBeTruthy();
  expect(queryByText("settings.username")).toBeNull();
  await fireEvent.changeText(getByDisplayValue("bini"), "  Bini  ");
  await fireEvent.press(getByLabelText("common.save"));

  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ name: "Bini" }));
  expect(queryByTestId("settings-profile-sheet")).toBeNull();
});

it("previews a chosen photo and uploads it only when Save profile is pressed", async () => {
  const photo = { localUri: "file:///profile-preview.jpg", contentType: "image/jpeg", fileName: "profile.jpg", kind: "image" };
  mockPickProfilePhoto.mockResolvedValue(photo);
  const { getByLabelText, getByTestId } = await render(<ProfileSettingsScreen />);

  await fireEvent.press(getByLabelText("settings.edit_profile"));
  await fireEvent.press(getByLabelText("settings.change_photo"));
  await waitFor(() => expect(getByTestId("avatar-image", { includeHiddenElements: true }).props.source.uri).toBe(photo.localUri));
  expect(mockUploadPhoto).not.toHaveBeenCalled();
  await fireEvent.press(getByLabelText("common.save"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({
    name: "bini",
    avatar_url: "/attachments/11111111-1111-4111-8111-111111111111/file",
  }));
});

it("cancels a profile draft without updating the account", async () => {
  const { getByLabelText, getByDisplayValue, getByText, queryByTestId } =
    await render(<ProfileSettingsScreen />);
  await fireEvent.press(getByLabelText("settings.edit_profile"));
  await fireEvent.changeText(getByDisplayValue("bini"), "Another name");
  await fireEvent.press(getByText("common.cancel"));
  expect(queryByTestId("settings-profile-sheet")).toBeNull();
  expect(mockUpdateUser).not.toHaveBeenCalled();
});

const spin = (view: Awaited<ReturnType<typeof render>>, age: number) =>
  fireEvent.scroll(view.getByTestId("age-wheel-wheel-scroll", hidden), {
    nativeEvent: { contentOffset: { x: 0, y: (age - 13) * 44 } },
  });

it("saves a job and clears an age", async () => {
  const view = await render(<ProfileSettingsScreen />);
  await fireEvent.press(view.getByText("settings.job_label"));
  await fireEvent.changeText(view.getByPlaceholderText("settings.job_placeholder"), " Designer ");
  await fireEvent.press(view.getByLabelText("common.save"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ job: "Designer" }));

  await fireEvent.press(view.getByText("settings.age_label"));
  expect(view.getByTestId("age-wheel-wheel").props.accessibilityValue.now).toBe(54);
  await fireEvent.press(view.getByTestId("age-wheel-none"));
  await fireEvent.press(view.getByTestId("age-wheel-save"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ age: null }));
});

// The owner, 2026-12-06: an age never entered shows the app's minimum age, 13+ (its store
// rating), as the value; nothing is saved for it, so the server still reads no age.
it("shows 13+ for an age never entered, saves nothing until Save, and never leaves 13 to 120", async () => {
  mockUser = { ...mockUser, age: null };
  const view = await render(<ProfileSettingsScreen />);
  expect(view.getByLabelText("settings.age_label, settings.age_min_value")).toBeTruthy();

  await fireEvent.press(view.getByText("settings.age_label"));
  expect(view.queryByTestId("age-wheel-none")).toBeNull();
  await spin(view, 30);
  await fireEvent.press(view.getByTestId("age-wheel-cancel"));
  expect(mockUpdateUser).not.toHaveBeenCalled();

  await fireEvent.press(view.getByText("settings.age_label"));
  // A fresh opening: 18, not the cancelled 30. A bounce past the ends stays on them.
  expect(view.getByTestId("age-wheel-wheel").props.accessibilityValue.now).toBe(18);
  await spin(view, 130);
  expect(view.getByTestId("age-wheel-wheel").props.accessibilityValue.now).toBe(120);
  await spin(view, 9);
  await fireEvent.press(view.getByTestId("age-wheel-save"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ age: 13 }));
});

it("offers the phone's own country first, and saves the English name of the one picked", async () => {
  mockUser = { ...mockUser, country: null };
  const view = await render(<ProfileSettingsScreen />);
  await fireEvent.press(view.getByText("settings.country_label"));
  expect(view.getAllByTestId(/^country-(none|phone|[A-Z]{2})$/)[0].props.testID).toBe("country-phone");
  await fireEvent.press(view.getByTestId("country-phone"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ country: "Kenya" }));
  expect(view.queryByTestId("country-list-close")).toBeNull();
});

it("searches the countries, saves nothing for the one it already has, and can clear it", async () => {
  const view = await render(<ProfileSettingsScreen />);
  await fireEvent.press(view.getByText("settings.country_label"));
  await fireEvent.changeText(view.getByPlaceholderText("settings.country_search"), "ethi");
  expect(view.queryByTestId("country-none")).toBeNull();
  await fireEvent.press(view.getByTestId("country-ET"));
  expect(mockUpdateUser).not.toHaveBeenCalled();

  await fireEvent.press(view.getByText("settings.country_label"));
  await fireEvent.press(view.getByTestId("country-none"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ country: null }));
});

it("holds the other rows while a country saves", async () => {
  let saved = () => {};
  mockUpdateUser.mockReturnValue(new Promise<void>((resolve) => (saved = resolve)));
  const view = await render(<ProfileSettingsScreen />);
  await fireEvent.press(view.getByText("settings.country_label"));
  await fireEvent.press(view.getByTestId("country-phone"));
  await fireEvent.press(view.getByText("settings.job_label"));
  expect(view.queryByPlaceholderText("settings.job_placeholder")).toBeNull();

  await act(async () => saved());
  await fireEvent.press(view.getByText("settings.job_label"));
  expect(view.getByPlaceholderText("settings.job_placeholder")).toBeTruthy();
});

it("shows countries in the app's language and saves their English names", async () => {
  mockLanguage = "fr";
  const view = await render(<ProfileSettingsScreen />);
  expect(view.getByText("Éthiopie")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.country_label"));
  await fireEvent.changeText(view.getByPlaceholderText("settings.country_search"), "allem");
  await fireEvent.press(view.getByText("Allemagne"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ country: "Germany" }));
});

it("says so when a country does not save, and lets it be picked again", async () => {
  let fail: (error: Error) => void = () => {};
  mockUpdateUser.mockReturnValue(new Promise((_, reject) => (fail = reject)));
  const view = await render(<ProfileSettingsScreen />);
  await fireEvent.press(view.getByText("settings.country_label"));
  await fireEvent.press(view.getByTestId("country-phone"));
  expect(view.queryByTestId("country-list-close")).toBeNull();
  await act(async () => fail(new Error("offline")));
  expect(mockReport).toHaveBeenCalledTimes(1);
  mockUpdateUser.mockResolvedValue({});
  await fireEvent.press(view.getByText("settings.country_label"));
  await fireEvent.press(view.getByTestId("country-phone"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledTimes(2));
  expect(mockUpdateUser.mock.calls[1]).toEqual(mockUpdateUser.mock.calls[0]);
  expect(mockReport).toHaveBeenCalledTimes(1);
});

it("closes the wheel at once, holds the other rows while an age saves, and lets a failed one be saved again", async () => {
  let fail: (error: Error) => void = () => {};
  mockUpdateUser.mockReturnValue(new Promise((_, reject) => (fail = reject)));
  const view = await render(<ProfileSettingsScreen />);
  await fireEvent.press(view.getByText("settings.age_label"));
  await spin(view, 30);
  await fireEvent.press(view.getByTestId("age-wheel-save"));
  expect(view.queryByTestId("age-wheel-save")).toBeNull();
  await fireEvent.press(view.getByText("settings.job_label"));
  expect(view.queryByPlaceholderText("settings.job_placeholder")).toBeNull();

  await act(async () => fail(new Error("offline")));
  expect(mockReport).toHaveBeenCalledTimes(1);
  mockUpdateUser.mockResolvedValue({});
  await fireEvent.press(view.getByText("settings.age_label"));
  await spin(view, 30);
  await fireEvent.press(view.getByTestId("age-wheel-save"));
  await waitFor(() => expect(mockUpdateUser.mock.calls).toEqual([[{ age: 30 }], [{ age: 30 }]]));
});
