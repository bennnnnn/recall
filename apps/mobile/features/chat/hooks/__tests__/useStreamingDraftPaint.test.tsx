import React from "react";
import { act, render } from "@testing-library/react-native";

import { LOW_POWER_PAINT_MS, useStreamingDraftPublisher } from "@/features/chat/hooks/useStreamingDraftPublisher";
import {
  getStreamingDraft,
  publishStreamingDraft,
  subscribeStreamingDraft,
  type StreamingDraft,
} from "@/features/chat/model/streamingDraftStore";

// Low Power Mode or Battery Saver.
let mockLowPower = false;
jest.mock("@/lib/power/lowPower", () => ({ isLowPower: () => mockLowPower }));

// Audit of 2026-12-20: while the phone saves power, the streaming bubble paints about 20 times
// a second instead of every frame; each paint lays the reply's markdown out again.
describe("useStreamingDraftPublisher paints", () => {
  let publish: (draft: StreamingDraft | null) => void = () => {};
  function Publisher() {
    publish = useStreamingDraftPublisher();
    return null;
  }
  const draft = (content: string): StreamingDraft => ({ content, status: "composing" });
  // Each draft painted, read off the store (a null from an earlier test's unmount is no paint).
  let painted: string[] = [];
  let stop = () => {};

  beforeEach(() => {
    jest.useFakeTimers();
    mockLowPower = false;
    painted = [];
    stop = subscribeStreamingDraft(() => {
      const shown = getStreamingDraft();
      if (shown) painted.push(shown.content);
    });
  });
  afterEach(() => {
    stop();
    act(() => publishStreamingDraft(null));
    mockLowPower = false;
    jest.useRealTimers();
  });

  it("once a frame, the latest draft of a burst", async () => {
    await render(<Publisher />);
    await act(async () => {
      publish(draft("a"));
      publish(draft("ab"));
    });
    expect(painted).toEqual([]);
    await act(async () => { jest.advanceTimersByTime(17); });
    expect(painted).toEqual(["ab"]);
  });

  it("every LOW_POWER_PAINT_MS while the phone saves power, the latest draft of a burst", async () => {
    mockLowPower = true;
    await render(<Publisher />);
    await act(async () => {
      publish(draft("a"));
      publish(draft("ab"));
    });
    await act(async () => { jest.advanceTimersByTime(17); });
    expect(painted).toEqual([]);
    await act(async () => { jest.advanceTimersByTime(LOW_POWER_PAINT_MS - 17); });
    expect(painted).toEqual(["ab"]);
  });

  it("clears at once, and a paint still waiting never brings the old draft back", async () => {
    mockLowPower = true;
    await render(<Publisher />);
    await act(async () => publish(draft("a")));
    await act(async () => publish(null));
    await act(async () => { jest.advanceTimersByTime(LOW_POWER_PAINT_MS * 2); });
    expect(painted).toEqual([]);
  });

  it("starts a fresh wait for a draft after a clear, never the cleared one's", async () => {
    mockLowPower = true;
    await render(<Publisher />);
    await act(async () => publish(draft("a")));
    await act(async () => { jest.advanceTimersByTime(30); });
    await act(async () => {
      publish(null);
      publish(draft("b"));
    });
    // The cleared paint's moment passes with nothing painted.
    await act(async () => { jest.advanceTimersByTime(25); });
    expect(painted).toEqual([]);
    await act(async () => { jest.advanceTimersByTime(LOW_POWER_PAINT_MS - 25); });
    expect(painted).toEqual(["b"]);
  });
});
