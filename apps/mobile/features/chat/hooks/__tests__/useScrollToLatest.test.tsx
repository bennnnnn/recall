import { renderHook } from "@testing-library/react-native";

import type { LatestOutcome } from "@/features/chat/model/chatPageReads";
import { useScrollToLatest } from "@/features/chat/hooks/useScrollToLatest";

const jump = jest.fn<Promise<LatestOutcome>, [failureKey?: undefined, wanted?: () => boolean]>();
const preferLatest = jest.fn();
const toEnd = jest.fn();
const setup = (newerPage: object | null) => renderHook(
  ({ page }: { page: object | null }) => useScrollToLatest(page, jump, preferLatest, toEnd), { initialProps: { page: newerPage } });

beforeEach(() => jest.clearAllMocks());

it("scrolls a thread that already ends on the newest message", async () => {
  const { result } = await setup(null);
  await expect(result.current.scrollToLatest()).resolves.toBe(true);
  expect(jump).not.toHaveBeenCalled();
  expect(preferLatest).toHaveBeenCalledTimes(1);
  expect(toEnd).toHaveBeenCalledTimes(1);
});

it.each([
  ["shown", true, 1],
  ["failed", false, 1],
  // Another chat is open by then: its list stays where it is.
  ["left", false, 0],
] as const)("reads an old window's newest page first: %s", async (outcome, ready, scrolls) => {
  const { result } = await setup({});
  jump.mockResolvedValueOnce(outcome);
  await expect(result.current.scrollToLatest()).resolves.toBe(ready);
  expect(toEnd).toHaveBeenCalledTimes(scrolls);
});

it.each([["shown", true, 1], ["failed", false, 0], ["left", false, 0]] as const)(
  "moves the list for a call only once its page is there: %s", async (outcome, ready, scrolls) => {
    const { result } = await setup({});
    jump.mockResolvedValueOnce(outcome);
    await expect(result.current.showNewest(() => true)).resolves.toBe(ready);
    expect(toEnd).toHaveBeenCalledTimes(scrolls);
  });

it("reads the thread as it is when called, not when it was handed out", async () => {
  const { result, rerender } = await setup(null);
  const held = result.current.scrollToLatest;
  await rerender({ page: {} });
  jump.mockResolvedValueOnce("shown");
  await held();
  expect(jump).toHaveBeenCalledTimes(1);
});

it("moves nothing for a call hung up before its page came", async () => {
  const { result } = await setup({});
  let open = true;
  jump.mockImplementationOnce(async () => { open = false; return "shown"; }); // a send wanted the page too
  await expect(result.current.showNewest(() => open)).resolves.toBe(false);
  expect(toEnd).not.toHaveBeenCalled();
});
