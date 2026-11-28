import React from "react";
import { act, render } from "@testing-library/react-native";

import { LINGER_MS, useLingeringTicks } from "@/features/todos/hooks/useLingeringTicks";
import type { Todo } from "@/lib/api";

const OPEN = { id: "a", checked: false } as Todo;
const toggle = jest.fn(async () => undefined);
const beforeMove = jest.fn();
let state: ReturnType<typeof useLingeringTicks>;
function Probe() {
  const result = useLingeringTicks(toggle, beforeMove);
  React.useLayoutEffect(() => { state = result; });
  return null;
}

beforeEach(() => {
  jest.useFakeTimers();
  toggle.mockClear();
  beforeMove.mockClear();
});
afterEach(() => jest.useRealTimers());

it("keeps a ticked to-do in place for a moment, then lets it go to Completed", async () => {
  await render(<Probe />);
  await act(async () => state.onToggle(OPEN));
  expect(toggle).toHaveBeenCalledWith(OPEN);
  expect(state.lingering.has("a")).toBe(true);
  await act(async () => { jest.advanceTimersByTime(LINGER_MS - 1); });
  expect(state.lingering.has("a")).toBe(true);
  await act(async () => { jest.advanceTimersByTime(1); });
  expect(state.lingering.has("a")).toBe(false);
});

it("an untick in its moment ends it at once, and its old timer changes nothing later", async () => {
  await render(<Probe />);
  await act(async () => state.onToggle(OPEN));
  await act(async () => state.onToggle({ ...OPEN, checked: true }));
  expect(state.lingering.has("a")).toBe(false);
  const settled = state.lingering;
  await act(async () => { jest.advanceTimersByTime(LINGER_MS * 2); });
  expect(state.lingering).toBe(settled);
});

it("a tick, untick and tick again holds it for a full moment from the last tick", async () => {
  await render(<Probe />);
  await act(async () => state.onToggle(OPEN));
  await act(async () => { jest.advanceTimersByTime(LINGER_MS - 100); });
  await act(async () => state.onToggle({ ...OPEN, checked: true }));
  await act(async () => state.onToggle(OPEN));
  await act(async () => { jest.advanceTimersByTime(200); });
  expect(state.lingering.has("a")).toBe(true);
});

it("an untick of a to-do already in Completed does not hold it anywhere", async () => {
  await render(<Probe />);
  await act(async () => state.onToggle({ ...OPEN, checked: true }));
  expect(state.lingering.size).toBe(0);
});

it("readies the list's slide just before the to-do moves, and not for an untick", async () => {
  await render(<Probe />);
  await act(async () => state.onToggle(OPEN));
  await act(async () => state.onToggle({ ...OPEN, checked: true }));
  expect(beforeMove).not.toHaveBeenCalled();
  await act(async () => state.onToggle(OPEN));
  await act(async () => { jest.advanceTimersByTime(LINGER_MS); });
  expect(beforeMove).toHaveBeenCalledTimes(1);
  expect(state.lingering.has("a")).toBe(false);
});
