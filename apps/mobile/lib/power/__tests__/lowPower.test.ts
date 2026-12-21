/* eslint-disable @typescript-eslint/no-require-imports -- a fresh copy of the module per phone */
type Lowpower = typeof import("@/lib/power/lowPower");
type Listener = (event: { lowPowerMode?: boolean }) => void;

/** The module as it loads on a phone whose expo-battery native module is `native`. */
function onPhone(native: unknown): Lowpower {
  let loaded: Lowpower | undefined;
  jest.isolateModules(() => {
    jest.doMock("expo-modules-core", () => ({ requireOptionalNativeModule: () => native }));
    loaded = require("@/lib/power/lowPower") as Lowpower;
    // The loader is lazy: load the module here, while the mock is this phone's.
    loaded.isLowPower();
  });
  jest.dontMock("expo-modules-core");
  if (!loaded) throw new Error("not loaded");
  return loaded;
}

function battery(initial: Promise<boolean>) {
  const listeners: Listener[] = [];
  const remove = jest.fn();
  return {
    listeners,
    remove,
    module: {
      isLowPowerModeEnabledAsync: jest.fn(() => initial),
      addListener: jest.fn((event: string, listener: Listener) => {
        expect(event).toBe("Expo.powerModeDidChange");
        listeners.push(listener);
        return { remove };
      }),
    },
  };
}

const settle = () => new Promise<void>((resolve) => setImmediate(() => resolve()));

it("has power to spare on a build with no battery module", () => {
  expect(onPhone(null).isLowPower()).toBe(false);
});

it("has power to spare when the module cannot be asked, and says so once in the log", async () => {
  const warn = jest.spyOn(console, "warn").mockImplementation(() => undefined);
  const power = onPhone({
    isLowPowerModeEnabledAsync: () => Promise.reject(new Error("no")),
    addListener: () => {
      throw new Error("no");
    },
  });
  expect(power.isLowPower()).toBe(false);
  await settle();
  expect(power.isLowPower()).toBe(false);
  expect(warn).toHaveBeenCalledTimes(1);
  warn.mockRestore();
});

it("reads the mode once, then follows it, telling each listener", async () => {
  const phone = battery(Promise.resolve(true));
  const power = onPhone(phone.module);
  const heard = jest.fn();
  power.subscribeLowPower(heard);
  await settle();
  expect(power.isLowPower()).toBe(true);
  phone.listeners[0]({ lowPowerMode: false });
  expect(power.isLowPower()).toBe(false);
  expect(heard).toHaveBeenCalledTimes(2);
  // One read and one native listener for the app's life, however many ask.
  power.isLowPower();
  power.subscribeLowPower(jest.fn());
  expect(phone.module.isLowPowerModeEnabledAsync).toHaveBeenCalledTimes(1);
  expect(phone.module.addListener).toHaveBeenCalledTimes(1);
  power.resetLowPowerForTest();
  expect(phone.remove).toHaveBeenCalledTimes(1);
});

it("keeps a change heard before the first read answers", async () => {
  let answer!: (on: boolean) => void;
  const phone = battery(new Promise<boolean>((resolve) => (answer = resolve)));
  const power = onPhone(phone.module);
  expect(power.isLowPower()).toBe(false);
  phone.listeners[0]({ lowPowerMode: true });
  answer(false);
  await settle();
  expect(power.isLowPower()).toBe(true);
});
