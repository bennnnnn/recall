import { StyleSheet } from "react-native";
import { fireEvent, render } from "@testing-library/react-native";

import { DrawerFooter } from "@/features/chat/drawer/DrawerFooter";
import { makeConversationListStyles } from "@/features/chat/drawer/conversationListStyles";
import { lightTheme, themeFor } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { AA, contrastRatio, SCHEME_ACCENTS } from "@/lib/__tests__/support/contrast";

let mockUser: { name: string; avatar_url: string | null; plan?: string };
let mockToken: string;

jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ user: mockUser, token: mockToken }) }));
jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.recall.test" }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));

const props = {
  styles: makeConversationListStyles(lightTheme),
  paddingBottom: 30,
  onPlans: jest.fn(),
  onSettings: jest.fn(),
};

beforeEach(() => {
  jest.clearAllMocks();
  mockUser = { name: "Bini Recall", avatar_url: null, plan: "free" };
  mockToken = "test-token";
});

// The owner's layout (2026-12-05): the account and its plan at the bottom left, Settings at
// the bottom right.
it("shows the account with a Free badge on Free, and opens the plans page", async () => {
  const view = await render(<DrawerFooter {...props} />);

  expect(view.getByText("BR")).toBeTruthy();
  expect(view.getByText("Bini Recall")).toBeTruthy();
  expect(view.getByText("plans.free")).toBeTruthy();
  await fireEvent.press(view.getByRole("button", { name: "Bini Recall, plans.free" }));
  expect(props.onPlans).toHaveBeenCalledTimes(1);
  expect(props.onSettings).not.toHaveBeenCalled();
});

// Only Free wears a badge: it invites the upgrade, so Pro shows none (owner, 2026-12-05).
it("shows no badge on Pro, and opens Settings", async () => {
  mockUser = { ...mockUser, plan: "pro" };
  const view = await render(<DrawerFooter {...props} />);

  expect(view.queryByTestId("drawer-plan-badge")).toBeNull();
  expect(view.queryByText("plans.pro")).toBeNull();
  expect(view.queryByText("plans.free")).toBeNull();
  await fireEvent.press(view.getByRole("button", { name: "Bini Recall" }));
  expect(props.onSettings).toHaveBeenCalledTimes(1);
  expect(props.onPlans).not.toHaveBeenCalled();
});

it.each(["free", "pro"])("opens Settings from the gear at the right on %s", async (plan) => {
  mockUser = { ...mockUser, plan };
  const view = await render(<DrawerFooter {...props} />);

  const settings = view.getByRole("button", { name: "settings.title" });
  expect(StyleSheet.flatten(settings.props.style)).toMatchObject({
    width: Space.minTouch,
    height: Space.minTouch,
  });
  await fireEvent.press(settings);
  expect(props.onSettings).toHaveBeenCalledTimes(1);
  expect(props.onPlans).not.toHaveBeenCalled();
  expect(view.queryByRole("button", { name: "chat.new_chat" })).toBeNull();
});

// The badge is read in both schemes and with every accent the user may pick.
it.each(SCHEME_ACCENTS)("draws the Free badge at AA contrast (%s, %s)", (scheme, accent) => {
  const s = makeConversationListStyles(themeFor(scheme, accent));
  const free = contrastRatio(String(s.planBadgeTextFree.color), String(s.planBadgeFree.backgroundColor));
  expect(free).toBeGreaterThanOrEqual(AA);
});

it("rests on the home indicator as a solid bar", async () => {
  const view = await render(<DrawerFooter {...props} />);
  expect(StyleSheet.flatten(view.getByTestId("drawer-footer").props.style)).toMatchObject({
    bottom: 0,
    paddingBottom: 30,
    backgroundColor: lightTheme.bg,
  });
});

it("updates the photo and its credentials when the account changes", async () => {
  const footer = () => <DrawerFooter {...props} />;
  const view = await render(footer());
  mockUser = {
    name: "Bini Recall",
    avatar_url: "/attachments/11111111-1111-4111-8111-111111111111/file",
  };
  mockToken = "refreshed-token";
  await view.rerender(footer());

  expect(view.queryByText("BR")).toBeNull();
  expect(view.getByTestId("avatar-image").props.source).toEqual({
    uri: "https://api.recall.test/attachments/11111111-1111-4111-8111-111111111111/file",
    headers: { Authorization: "Bearer refreshed-token" },
  });
});

// The owner's choice (2026-12-05): the drawer's initials sit on a quiet grey, not the accent.
it("draws the initials on the grey circle, not the accent", async () => {
  const view = await render(<DrawerFooter {...props} />);

  const circle = StyleSheet.flatten(view.getByTestId("avatar-initials").props.style);
  expect(circle.backgroundColor).toBe(lightTheme.avatarFill);
  expect(circle.backgroundColor).not.toBe(lightTheme.primary);
});
