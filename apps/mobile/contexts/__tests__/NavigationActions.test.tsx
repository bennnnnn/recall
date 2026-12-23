import { act, render } from "@testing-library/react-native";
import { useLayoutEffect } from "react";
import { Text } from "react-native";

import { NavigationActionsProvider, useNavigationActions } from "@/contexts/NavigationActions";

type Moves = { run: (action: () => void) => void };
const screens: Record<string, Moves> = {};

/** A screen's forward links, by the path it mounted on. */
function Screen({ name }: { name: string }) {
  const moves = useNavigationActions();
  useLayoutEffect(() => { screens[name] = moves; });
  return <Text>{name}</Text>;
}

/** The stack at `path`: Settings, and Profile above it once opened. */
function app(path: string) {
  return (
    <NavigationActionsProvider path={path}>
      <Screen name="settings" />
      {path === "/settings/profile" ? <Screen name="profile" /> : null}
    </NavigationActionsProvider>
  );
}

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

// One claim at the root dropped the first tap on the screen a push opened, for 600 ms after the
// push (review of #3163): only the screen that pushed waits for its push to land.
it("lets the opened screen's first tap through while the screen it left waits", async () => {
  const pushes: string[] = [];
  const view = await render(app("/settings"));
  await act(async () => screens.settings!.run(() => pushes.push("profile")));
  await view.rerender(app("/settings/profile"));
  jest.advanceTimersByTime(400);
  await act(async () => screens.settings!.run(() => pushes.push("profile again")));
  await act(async () => screens.profile!.run(() => pushes.push("name")));
  expect(pushes).toEqual(["profile", "name"]);
});

// Review of #3163: on a busy JS thread the second tap is handled after the push landed, past the
// 600 ms a cancelled push waits; the screen it left is covered, so the claim holds until Back.
it("holds a landed push's claim until the next path change", async () => {
  const pushes: string[] = [];
  const view = await render(app("/settings"));
  await act(async () => screens.settings!.run(() => pushes.push("profile")));
  await view.rerender(app("/settings/profile"));
  jest.advanceTimersByTime(700);
  await act(async () => screens.settings!.run(() => pushes.push("profile again")));
  await view.rerender(app("/settings"));
  await act(async () => screens.settings!.run(() => pushes.push("profile after Back")));
  expect(pushes).toEqual(["profile", "profile after Back"]);
});
