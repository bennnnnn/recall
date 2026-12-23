/** A Settings row that opens a page holds its tap until the page lands: a double tap opens it once. */
import { act, render } from "@testing-library/react-native";

import { NavigationActionsProvider } from "@/contexts/NavigationActions";
import { SettingsLinkRow } from "@/features/account/components/settingsUi";

let mockRow: { onPress: () => void };
const mockPush = jest.fn();

jest.mock("expo-router", () => ({ router: { push: (...args: unknown[]) => mockPush(...args) }, useFocusEffect: jest.fn() }));
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({}) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/contexts/profileReread", () => ({ SETTINGS_PROFILE_STALE_MS: 0, useRereadProfile: jest.fn() }));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({}) }));
jest.mock("@/ui/list/ListRow", () => ({
  ListRow: (props: typeof mockRow) => { mockRow = props; return null; },
}));

beforeEach(() => jest.clearAllMocks());

// Settings → Memory → "View memories" pushes in its own onPress: a double tap pushed Memory twice,
// and Back landed on the second copy (review of #3163).
it("opens a chevron row's page once for a double tap", async () => {
  const open = jest.fn(() => mockPush("/memory"));
  await render(
    <NavigationActionsProvider path="/settings/memory">
      <SettingsLinkRow title="View memories" chevron onPress={open} />
    </NavigationActionsProvider>,
  );
  await act(async () => { mockRow.onPress(); mockRow.onPress(); });
  expect(mockPush).toHaveBeenCalledTimes(1);
});

it("opens an href row's page once for a double tap, its onPress first", async () => {
  const prefetch = jest.fn();
  await render(
    <NavigationActionsProvider path="/settings">
      <SettingsLinkRow title="Profile" href="/settings/profile" onPress={prefetch} />
    </NavigationActionsProvider>,
  );
  await act(async () => { mockRow.onPress(); mockRow.onPress(); });
  expect(prefetch).toHaveBeenCalledTimes(1);
  expect(mockPush).toHaveBeenCalledTimes(1);
  expect(mockPush).toHaveBeenCalledWith("/settings/profile");
});

it("runs a plain row's onPress on every tap", async () => {
  const pressed = jest.fn();
  await render(
    <NavigationActionsProvider path="/settings">
      <SettingsLinkRow title="Rate the app" onPress={pressed} />
    </NavigationActionsProvider>,
  );
  await act(async () => { mockRow.onPress(); mockRow.onPress(); });
  expect(pressed).toHaveBeenCalledTimes(2);
});
