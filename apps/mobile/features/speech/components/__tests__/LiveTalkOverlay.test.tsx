import { AccessibilityInfo, Keyboard, StyleSheet } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { LIVE_TALK_BAR_HEIGHT } from "@/features/speech/model/liveTalkBar";
import { LiveTalkOverlay } from "@/features/speech/components/LiveTalkOverlay";
import type { LiveTalkPhase } from "@/features/speech/model/liveTalkLogic";

let mockReduceMotion = true;
jest.mock("@/lib/theme/motion", () => ({
  useReduceMotion: () => mockReduceMotion,
  Motion: { duration: { soft: 200, snappy: 200 }, easing: { inOut: undefined, in: undefined, out: undefined } },
}));

jest.mock("expo-linear-gradient", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return { LinearGradient: View };
});

function makeCall(phase: LiveTalkPhase = "recording") {
  return {
    phase,
    voicePlaying: false,
    muted: false,
    docked: false,
    toggleDocked: jest.fn(),
    stop: jest.fn(),
    toggleMute: jest.fn(),
    close: jest.fn(),
  };
}

const base = { visible: true, bottomInset: 34 };

describe("LiveTalkOverlay", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockReduceMotion = true;
  });

  // On the owner's phone a call went on behind a face nobody saw: shown by a fade in, it stayed
  // see-through when that fade never ran (2026-12-29).
  it("shows an open call at once, with no animation to wait for, and again when reopened", async () => {
    mockReduceMotion = false;
    jest.useFakeTimers();
    const call = makeCall();
    const view = await render(<LiveTalkOverlay {...base} visible={false} call={call} />);
    expect(view.queryByTestId("live-talk-overlay")).toBeNull();
    const shown = async () => {
      await view.rerender(<LiveTalkOverlay {...base} call={call} />);
      const screen = view.getByTestId("live-talk-overlay");
      expect(StyleSheet.flatten(screen.props.style).opacity).toBeUndefined();
      expect(view.getByTestId("live-talk-close")).toBeTruthy();
    };
    await shown();
    await view.rerender(<LiveTalkOverlay {...base} visible={false} call={call} />);
    expect(view.getByTestId("live-talk-overlay").props.pointerEvents).toBe("none");
    await shown(); // reopened while it was fading out
    await view.rerender(<LiveTalkOverlay {...base} visible={false} call={call} />);
    await act(async () => { jest.advanceTimersByTime(1_000); });
    expect(view.queryByTestId("live-talk-overlay")).toBeNull();
    jest.useRealTimers();
  });

  it("takes the whole screen, and covers the chat until the face is tapped", async () => {
    const call = makeCall();
    const view = await render(<LiveTalkOverlay {...base} call={call} />);
    expect(view.getByTestId("live-talk-overlay")).toHaveStyle({ top: 0, bottom: 0 });
    expect(view.getByTestId("live-talk-cover")).toHaveStyle({ top: 0, bottom: 0 });

    await fireEvent.press(view.getByTestId("live-talk-orb"));
    expect(call.toggleDocked).toHaveBeenCalledTimes(1);
    expect(call.stop).not.toHaveBeenCalled();
  });

  it("takes the face down between mute and end and shows the chat, and back up", async () => {
    mockReduceMotion = false;
    const call = makeCall();
    const place = (view: Awaited<ReturnType<typeof render>>) =>
      Object.assign({}, ...(StyleSheet.flatten(view.getByTestId("live-talk-face-place").props.style).transform ?? [])) as Record<string, number>;
    const at = async (docked: boolean) => {
      const element = <LiveTalkOverlay {...base} call={{ ...call, docked }} />;
      await view.rerender(element);
      await view.rerender(<LiveTalkOverlay {...base} call={{ ...call, docked }} />);
      return place(view);
    };
    const view = await render(<LiveTalkOverlay {...base} call={call} />);
    await fireEvent(view.getByTestId("live-talk-screen"), "layout", { nativeEvent: { layout: { height: 800 } } });
    expect(await at(false)).toMatchObject({ translateY: 0, scale: 1 });

    const down = await at(true);
    expect(view.queryByTestId("live-talk-cover")).toBeNull();
    // From the middle above the bar to the middle of the buttons' row, over the home indicator.
    expect(400 - (LIVE_TALK_BAR_HEIGHT + 34) / 2 + down.translateY!).toBe(800 - 34 - LIVE_TALK_BAR_HEIGHT / 2);
    expect(down.scale).toBeLessThan(0.5);
    expect(view.getByTestId("live-talk-orb").props.accessibilityHint).toBe("chat.live_talk_full_screen_a11y");
    expect(view.getByTestId("live-talk-mute")).toBeTruthy();
    expect(view.getByTestId("live-talk-close")).toBeTruthy();

    expect(await at(false)).toMatchObject({ translateY: 0, scale: 1 });
    expect(view.getByTestId("live-talk-cover")).toBeTruthy();
  });

  it("keeps the face at the bottom while a call hung up from the chat view fades out", async () => {
    mockReduceMotion = false;
    const call = { ...makeCall(), docked: true };
    const view = await render(<LiveTalkOverlay {...base} call={call} />);
    await view.rerender(<LiveTalkOverlay {...base} visible={false} call={call} />);
    const { transform } = StyleSheet.flatten(view.getByTestId("live-talk-face-place").props.style);
    // Not measured yet, as on the fading screen's first frame.
    expect((transform as { translateY?: number }[]).find((step) => "translateY" in step)?.translateY).toBeGreaterThan(300);
  });

  it("mutes while listening, stops Raylem while thinking or speaking, and only end closes the call", async () => {
    const call = makeCall("recording");
    const view = await render(<LiveTalkOverlay {...base} call={call} />);
    await fireEvent.press(view.getByTestId("live-talk-mute"));
    expect(call.toggleMute).toHaveBeenCalledTimes(1);

    for (const phase of ["thinking", "speaking"] as const) {
      await view.rerender(<LiveTalkOverlay {...base} call={{ ...call, phase }} />);
      expect(view.queryByTestId("live-talk-mute")).toBeNull();
      await fireEvent.press(view.getByTestId("live-talk-stop"));
    }
    expect(call.stop).toHaveBeenCalledTimes(2);
    expect(call.close).not.toHaveBeenCalled();

    await fireEvent.press(view.getByTestId("live-talk-close"));
    expect(call.close).toHaveBeenCalledTimes(1);
  });

  it("can be muted while it connects", async () => {
    const view = await render(<LiveTalkOverlay {...base} call={makeCall("connecting")} />);
    expect(view.getByTestId("live-talk-mute")).toBeTruthy();
  });

  it("puts the keyboard away when the call opens", async () => {
    const dismiss = jest.spyOn(Keyboard, "dismiss");
    await render(<LiveTalkOverlay {...base} call={makeCall()} />);
    expect(dismiss).toHaveBeenCalled();
    dismiss.mockRestore();
  });

  it("names the orb's mode for listening and speaking, with the eyes on the face", async () => {
    const listen = await render(<LiveTalkOverlay {...base} call={makeCall("recording")} />);
    expect(listen.getByTestId("live-talk-orb-listen")).toBeTruthy();
    expect(listen.getByTestId("live-talk-orb-eyes")).toBeTruthy();
    const speak = await render(<LiveTalkOverlay {...base} call={makeCall("speaking")} />);
    expect(speak.getByTestId("live-talk-orb-speak")).toBeTruthy();
    expect(speak.getByTestId("live-talk-orb-eyes")).toBeTruthy();
  });

  // S7.13: one label served listening and speaking, and no change was announced.
  it("gives the orb a distinct screen-reader label for listening, thinking and speaking", async () => {
    const labels: (string | undefined)[] = [];
    for (const phase of ["recording", "thinking", "speaking"] as const) {
      const view = await render(<LiveTalkOverlay {...base} call={makeCall(phase)} />);
      labels.push(view.getByTestId("live-talk-orb").props.accessibilityLabel);
      await view.unmount();
    }
    expect(labels).toEqual([
      "chat.live_talk_listening_a11y",
      "chat.live_talk_thinking_a11y",
      "chat.live_talk_speaking_a11y",
    ]);
  });

  it("announces each phase change to the screen reader, with no on-screen copy", async () => {
    const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility");
    const view = await render(<LiveTalkOverlay {...base} call={makeCall("recording")} />);
    await view.rerender(<LiveTalkOverlay {...base} call={makeCall("thinking")} />);
    await view.rerender(<LiveTalkOverlay {...base} call={makeCall("speaking")} />);
    expect(announce.mock.calls.map(([text]) => text)).toEqual([
      "chat.live_talk_listening_a11y",
      "chat.live_talk_thinking_a11y",
      "chat.live_talk_speaking_a11y",
    ]);
    expect(view.queryByText("chat.live_talk_speaking_a11y")).toBeNull();
    announce.mockRestore();
  });
});
