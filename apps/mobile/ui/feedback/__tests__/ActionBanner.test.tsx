import { act, fireEvent, render } from "@testing-library/react-native";
import { AccessibilityInfo, Platform } from "react-native";

import { ActionBanner } from "../ActionBanner";
import { darkTheme, lightTheme } from "@/lib/theme/colors";
import { Layer } from "@/lib/theme/layer";

jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }),
}));

jest.mock("@/lib/theme/colorScheme", () => ({
  useResolvedColorScheme: () => "light",
}));

jest.mock("@/lib/theme/motion", () => {
  const actual = jest.requireActual("@/lib/theme/motion") as typeof import("@/lib/theme/motion");
  return {
    ...actual,
    useReduceMotion: () => true,
  };
});

describe("ActionBanner", () => {
  beforeEach(() => {
    jest.useFakeTimers();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it("is spoken by VoiceOver when it appears, since iOS has no live regions", async () => {
    const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => undefined);
    announce.mockClear();
    const view = await render(<ActionBanner message="Archived 3 conversations" onDismiss={jest.fn()} />);
    expect(announce).toHaveBeenCalledTimes(1);
    expect(announce).toHaveBeenCalledWith("Archived 3 conversations");
    await view.rerender(<ActionBanner message="Archived 3 conversations" onDismiss={jest.fn()} />);
    expect(announce).toHaveBeenCalledTimes(1);
    announce.mockRestore();
  });

  it("leaves TalkBack to its live region", async () => {
    jest.replaceProperty(Platform, "OS", "android");
    const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => undefined);
    announce.mockClear();
    const { getByLabelText } = await render(<ActionBanner message="Saved" onDismiss={jest.fn()} />);
    expect(getByLabelText("Saved").props.accessibilityLiveRegion).toBe("polite");
    expect(announce).not.toHaveBeenCalled();
    announce.mockRestore();
    jest.restoreAllMocks();
  });

  it("shows the whole message at any text size, never cut after two lines", async () => {
    const long = "That chat was deleted on another device, so it can't be renamed or pinned here.";
    const { getByText } = await render(<ActionBanner message={long} onDismiss={jest.fn()} />);
    expect(getByText(long).props.numberOfLines).toBeUndefined();
  });

  it("renders an in-tree host instead of a native Modal", async () => {
    const { getByTestId, getByLabelText } = await render(
      <ActionBanner message="Saved" onDismiss={jest.fn()} />,
    );

    expect(getByTestId("action-banner-host")).toBeOnTheScreen();
    expect(getByTestId("action-banner-host")).toHaveStyle({
      position: "absolute",
      zIndex: Layer.toast,
    });
    expect(getByLabelText("Saved")).toBeOnTheScreen();
  });

  it("rides a lift above its offset, and moves nothing without one", async () => {
    const lifted = await render(
      <ActionBanner message="Saved" onDismiss={jest.fn()} lift={{ value: 120 } as never} />,
    );
    expect(lifted.getByTestId("action-banner-host")).toHaveStyle({
      transform: [{ translateY: -120 }],
    });

    const resting = await render(<ActionBanner message="Saved" onDismiss={jest.fn()} />);
    expect(resting.getByTestId("action-banner-host").props.style).not.toEqual(
      expect.arrayContaining([expect.objectContaining({ transform: expect.anything() })]),
    );
  });

  it("dismisses a success after two seconds", async () => {
    const onDismiss = jest.fn();
    await render(<ActionBanner message="Saved" tone="success" onDismiss={onDismiss} />);
    await act(async () => {
      jest.advanceTimersByTime(1999);
    });
    expect(onDismiss).not.toHaveBeenCalled();
    await act(async () => {
      jest.advanceTimersByTime(1);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("keeps an error up for five seconds", async () => {
    const onDismiss = jest.fn();
    await render(
      <ActionBanner message="Could not save" tone="error" onDismiss={onDismiss} />,
    );
    await act(async () => {
      jest.advanceTimersByTime(4999);
    });
    expect(onDismiss).not.toHaveBeenCalled();
    await act(async () => {
      jest.advanceTimersByTime(1);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it.each([["default", darkTheme.danger], ["media", lightTheme.danger]] as const)(
    "says an error in the red that reads on the %s toast",
    async (appearance, color) => {
      const view = await render(<ActionBanner message="Microphone is off" tone="error" appearance={appearance} onDismiss={jest.fn()} />);
      expect(view.getByText("Microphone is off")).toHaveStyle({ color });
    },
  );

  it("uses an assertive live region for errors", async () => {
    const { getByLabelText } = await render(
      <ActionBanner message="Could not save" tone="error" onDismiss={jest.fn()} />,
    );

    expect(getByLabelText("Could not save").props.accessibilityLiveRegion).toBe(
      "assertive",
    );
  });

  it("is a white pill with black ink over a photo viewer", async () => {
    const { lightTheme } = jest.requireActual("@/lib/theme/colors") as typeof import("@/lib/theme/colors");
    const { getByLabelText, getByText } = await render(
      <ActionBanner message="Saved" appearance="media" onDismiss={jest.fn()} />,
    );
    expect(getByLabelText("Saved")).toHaveStyle({ backgroundColor: lightTheme.onMedia });
    expect(getByText("Saved")).toHaveStyle({ color: lightTheme.mediaScrim });
  });

  it("offers its one button beside the message, runs it once and closes", async () => {
    const onDismiss = jest.fn();
    const onPress = jest.fn();
    const { getByRole, getByLabelText } = await render(
      <ActionBanner
        message="Couldn't read the rest"
        tone="error"
        action={{ label: "Retry", onPress }}
        onDismiss={onDismiss}
      />,
    );
    // Its own element: a screen reader reaches it apart from the message.
    expect(getByLabelText("Couldn't read the rest").props.accessibilityRole).toBe("alert");
    fireEvent.press(getByRole("button", { name: "Retry" }));
    expect(onPress).toHaveBeenCalledTimes(1);
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("stays up longer with a button, for the time to reach it", async () => {
    const onDismiss = jest.fn();
    await render(
      <ActionBanner message="Couldn't read the rest" tone="error" action={{ label: "Retry", onPress: jest.fn() }} onDismiss={onDismiss} />,
    );
    await act(async () => {
      jest.advanceTimersByTime(7999);
    });
    expect(onDismiss).not.toHaveBeenCalled();
    await act(async () => {
      jest.advanceTimersByTime(1);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
