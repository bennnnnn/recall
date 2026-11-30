import { act, fireEvent, render } from "@testing-library/react-native";
import { Pressable, Text } from "react-native";

import {
  ActionFeedbackProvider,
  useActionFeedback,
} from "@/contexts/ActionFeedbackContext";
import { notifyError, notifySuccess, notifyWarning } from "@/lib/haptics";

type MockBannerProps = { message: string; tone: string; action?: { label: string; onPress: () => void } };
jest.mock("@/ui/feedback/ActionBanner", () => {
  const RN = jest.requireActual("react-native") as typeof import("react-native");
  return {
    ActionBanner: ({ message, tone, action }: MockBannerProps) => (
      <>
        <RN.Text>{`${tone}:${message}`}</RN.Text>
        {action ? (
          <RN.Pressable accessibilityLabel={action.label} onPress={action.onPress}>
            <RN.Text>{action.label}</RN.Text>
          </RN.Pressable>
        ) : null}
      </>
    ),
  };
});
jest.mock("@/lib/haptics", () => ({
  notifySuccess: jest.fn(),
  notifyWarning: jest.fn(),
  notifyError: jest.fn(),
}));

function Harness() {
  const feedback = useActionFeedback();
  return (
    <Pressable accessibilityRole="button" onPress={() => feedback.success("Saved")}>
      <Text>Trigger</Text>
    </Pressable>
  );
}

describe("ActionFeedbackProvider", () => {
  // Read aloud's "Couldn't read the rest" toast carries Retry through the provider.
  it("passes a toast's button through to the banner", async () => {
    const onPress = jest.fn();
    function Toast() {
      const feedback = useActionFeedback();
      return (
        <Pressable accessibilityRole="button" onPress={() => feedback.error("Couldn't read the rest", { action: { label: "Retry", onPress } })}>
          <Text>Trigger</Text>
        </Pressable>
      );
    }
    const view = await render(
      <ActionFeedbackProvider>
        <Toast />
      </ActionFeedbackProvider>,
    );
    await act(async () => {
      fireEvent.press(view.getByRole("button"));
    });
    expect(view.getByText("error:Couldn't read the rest")).toBeOnTheScreen();
    await act(async () => {
      fireEvent.press(view.getByLabelText("Retry"));
    });
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  // The photo viewer keys its content by its session (1 at first), as the first toast's id is.
  it("keeps a toast apart from a child that has the same key as its id", async () => {
    const consoleError = jest.spyOn(console, "error").mockImplementation(() => {});
    const view = await render(
      <ActionFeedbackProvider>
        <Harness key={1} />
      </ActionFeedbackProvider>,
    );
    await act(async () => {
      fireEvent.press(view.getByRole("button"));
    });
    expect(view.getByText("success:Saved")).toBeOnTheScreen();
    expect(view.getByText("Trigger")).toBeOnTheScreen();
    expect(consoleError.mock.calls.flat().join(" ")).not.toMatch(/same key/);
    consoleError.mockRestore();
    jest.clearAllMocks();
  });

  it("shows centralized success feedback and triggers outcome haptics", async () => {
    const { getByRole, getByText } = await render(
      <ActionFeedbackProvider>
        <Harness />
      </ActionFeedbackProvider>,
    );

    await act(async () => {
      fireEvent.press(getByRole("button"));
    });

    expect(getByText("success:Saved")).toBeOnTheScreen();
    expect(notifySuccess).toHaveBeenCalledTimes(1);
  });

  // A failure must not feel like a confirmed delete (notifyDestructive is a warning).
  it.each([
    ["error", notifyError],
    ["warning", notifyWarning],
  ] as const)("plays the %s haptic for a toast of that tone", async (tone, played) => {
    function Toast() {
      const feedback = useActionFeedback();
      return (
        <Pressable accessibilityRole="button" onPress={() => feedback[tone]("Could not delete")}>
          <Text>Trigger</Text>
        </Pressable>
      );
    }
    jest.clearAllMocks();
    const view = await render(
      <ActionFeedbackProvider>
        <Toast />
      </ActionFeedbackProvider>,
    );
    await act(async () => {
      fireEvent.press(view.getByRole("button"));
    });
    expect(played).toHaveBeenCalledTimes(1);
    const others = [notifyError, notifyWarning, notifySuccess].filter((fn) => fn !== played);
    for (const fn of others) expect(fn).not.toHaveBeenCalled();
  });

  it("shows the screen's toasts in a provider mounted over it (a full-screen viewer) while it is open", async () => {
    function Viewer() {
      return (
        <ActionFeedbackProvider appearance="media">
          <Text>Viewer</Text>
        </ActionFeedbackProvider>
      );
    }
    function Screen({ viewerOpen }: { viewerOpen: boolean }) {
      const feedback = useActionFeedback();
      return (
        <>
          <Pressable accessibilityRole="button" onPress={() => feedback.error("Could not delete")}>
            <Text>Delete</Text>
          </Pressable>
          {viewerOpen ? <Viewer /> : null}
        </>
      );
    }
    const view = await render(
      <ActionFeedbackProvider>
        <Screen viewerOpen />
      </ActionFeedbackProvider>,
    );
    await act(async () => {
      fireEvent.press(view.getByRole("button"));
    });
    // One toast, drawn by the viewer's provider beside the viewer's content.
    expect(view.getAllByText("error:Could not delete")).toHaveLength(1);
    expect(view.getByText("error:Could not delete").parent).toBe(view.getByText("Viewer").parent);

    await view.rerender(
      <ActionFeedbackProvider>
        <Screen viewerOpen={false} />
      </ActionFeedbackProvider>,
    );
    await act(async () => {
      fireEvent.press(view.getByRole("button"));
    });
    expect(view.getByText("error:Could not delete")).toBeOnTheScreen();
    expect(view.queryByText("Viewer")).toBeNull();
  });
});
