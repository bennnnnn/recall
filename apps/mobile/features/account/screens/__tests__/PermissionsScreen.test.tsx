import { act, fireEvent, render } from "@testing-library/react-native";

import PermissionsScreen from "@/features/account/screens/PermissionsScreen";
import { readPermission } from "@/features/account/model/permissions";
import { openDeviceSettings } from "@/ui/overlay/dialogs";

let mockReturn: (state: string, returned: boolean) => void;
const mockStop = jest.fn();

jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: "token" }) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("expo-router", () => ({
  useFocusEffect: (callback: () => void) => jest.requireActual("react").useEffect(callback, [callback]),
  router: { push: jest.fn() },
}));
jest.mock("@/lib/foregroundRefresh", () => ({
  onAppStateChange: (listener: typeof mockReturn) => { mockReturn = listener; return mockStop; },
}));
jest.mock("@/features/account/model/permissions", () => ({
  ...jest.requireActual("@/features/account/model/permissions"),
  readPermission: jest.fn(async () => "granted"),
}));
jest.mock("@/ui/overlay/dialogs", () => ({ openDeviceSettings: jest.fn() }));

it("refreshes permissions on return and ignores a stale read", async () => {
  let resolve!: (value: "blocked") => void;
  jest.mocked(readPermission).mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const view = await render(<PermissionsScreen />);
  expect(readPermission).toHaveBeenCalledTimes(5);
  expect(openDeviceSettings).not.toHaveBeenCalled();
  await fireEvent.press(view.getByText("common.open_settings"));
  expect(openDeviceSettings).toHaveBeenCalledTimes(1);
  await act(async () => { mockReturn("active", true); });
  expect(readPermission).toHaveBeenCalledTimes(10);
  await act(async () => { resolve("blocked"); });
  expect(view.getAllByText("settings.allowed")).toHaveLength(5);
  expect(view.queryByText("settings.blocked")).toBeNull();
  await view.unmount();
  expect(mockStop).toHaveBeenCalled();
});
