import { act, render, screen } from "@testing-library/react-native";

import {
  LazyLiveTalkOverlay,
  WARM_LIVE_TALK_OVERLAY_AFTER_MS,
} from "@/features/speech/components/LazyLiveTalkOverlay";

const mockModuleLoads: string[] = [];

jest.mock("@/features/speech/components/LiveTalkOverlay", () => {
  const { createElement } = jest.requireActual<typeof import("react")>("react");
  const { Text } = jest.requireActual<typeof import("react-native")>("react-native");
  mockModuleLoads.push("overlay");
  return {
    LiveTalkOverlay: ({ visible }: { visible: boolean }) =>
      createElement(Text, { testID: "live-talk-overlay" }, visible ? "open" : "closed"),
  };
});

const call = {
  phase: "thinking" as const,
  voicePlaying: false,
  muted: false,
  stop: jest.fn(),
  docked: false,
  toggleDocked: jest.fn(),
  toggleMute: jest.fn(),
  close: jest.fn(),
};
const props = { call, bottomInset: 0 };

beforeEach(() => {
  jest.useFakeTimers();
});
afterEach(() => {
  jest.useRealTimers();
});

// Runs first: the module, once loaded, stays loaded for the rest of the file.
it("warms nothing for a chat screen that leaves first", async () => {
  const view = await render(<LazyLiveTalkOverlay visible={false} {...props} />);
  await view.unmount();
  await act(async () => {
    jest.runAllTimers();
  });
  expect(mockModuleLoads).toEqual([]);
});

// The first tap waited for the overlay's code, in a development build a round trip to Metro,
// before the face could draw.
it("loads the overlay's code once the chat is idle, before any tap, and draws nothing for it", async () => {
  await render(<LazyLiveTalkOverlay visible={false} {...props} />);
  await act(async () => {
    jest.advanceTimersByTime(WARM_LIVE_TALK_OVERLAY_AFTER_MS - 1);
  });
  expect(mockModuleLoads).toEqual([]);

  await act(async () => {
    jest.advanceTimersByTime(1);
    jest.runOnlyPendingTimers();
  });
  expect(mockModuleLoads).toEqual(["overlay"]);
  expect(screen.queryByTestId("live-talk-overlay")).toBeNull();
});
