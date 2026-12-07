import { act, render } from "@testing-library/react-native";

import { NetworkProvider } from "@/contexts/NetworkContext";
import { sayUnlessConnectionDown } from "@/lib/network/connectionLine";
import { resolveConnectivity, type ConnectivityStatus } from "@/lib/network/probe";

jest.mock("@react-native-community/netinfo", () => ({
  __esModule: true,
  default: {
    fetch: jest.fn(() => new Promise(() => {})),
    addEventListener: jest.fn(() => () => {}),
  },
}));
jest.mock("@/lib/network/probe", () => ({
  configureNetInfo: jest.fn(),
  resolveConnectivity: jest.fn(),
}));

const probe = resolveConnectivity as jest.MockedFunction<typeof resolveConnectivity>;

async function flush() {
  for (let i = 0; i < 10; i += 1) await Promise.resolve();
}

beforeEach(() => {
  jest.useFakeTimers();
  probe.mockReset();
});
afterEach(() => jest.useRealTimers());

// The provider's own check is the one a failure with no answer waits for: without it, every such
// failure was said at once again (review of #2929).
it.each<[ConnectivityStatus, number]>([
  ["no_internet", 0],
  ["api_unreachable", 0],
  ["online", 1],
])("a failure with no answer is said only when the provider's probe finds the connection up (%s)", async (found, said) => {
  probe.mockResolvedValue(found);
  const view = await render(<NetworkProvider>{null}</NetworkProvider>);
  const say = jest.fn();
  sayUnlessConnectionDown(say);
  // No probe already due: the check starts one after its wait.
  await act(async () => {
    jest.advanceTimersByTime(2_000);
    await flush();
  });
  expect(probe).toHaveBeenCalledTimes(1);
  expect(say).toHaveBeenCalledTimes(said);
  await view.unmount();
});

// A burst of failures makes one probe, not one each.
it("answers every failure waiting from the one probe", async () => {
  probe.mockResolvedValue("no_internet");
  const view = await render(<NetworkProvider>{null}</NetworkProvider>);
  const say = jest.fn();
  for (let i = 0; i < 5; i += 1) sayUnlessConnectionDown(say);
  await act(async () => {
    jest.advanceTimersByTime(2_000);
    await flush();
  });
  expect(probe).toHaveBeenCalledTimes(1);
  expect(say).not.toHaveBeenCalled();
  await view.unmount();
});
