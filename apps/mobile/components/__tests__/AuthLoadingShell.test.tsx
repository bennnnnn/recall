import { act, render } from "@testing-library/react-native";

import { AuthLoadingShell } from "@/components/AuthLoadingShell";

jest.mock("@/ui/overlay/dialogs", () => ({ confirmDialog: jest.fn(async () => true) }));

// Review of #3163: a launch slow to read its credentials showed the line and Retry alone, and
// Sign out mounting beneath them when the read landed moved both up under the user's finger.
it("keeps Sign out's place from the slow line on, shown once a session is read", async () => {
  jest.useFakeTimers();
  try {
    const view = await render(<AuthLoadingShell failed={false} onRetry={jest.fn()} />);
    await act(async () => { jest.advanceTimersByTime(4000); });
    expect(view.getByText("login.slow_restore")).toBeTruthy();
    expect(view.getByTestId("auth-shell-sign-out", { includeHiddenElements: true })).toBeTruthy();
    expect(view.queryByRole("button", { name: "settings.sign_out" })).toBeNull();
    await view.rerender(<AuthLoadingShell failed={false} onRetry={jest.fn()} onSignOut={jest.fn(async () => {})} />);
    expect(view.getByRole("button", { name: "settings.sign_out" })).toBeTruthy();
  } finally {
    jest.useRealTimers();
  }
});
