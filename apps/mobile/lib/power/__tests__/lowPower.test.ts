/* eslint-disable @typescript-eslint/no-require-imports -- a fresh copy of the module per phone */
type Lowpower = typeof import("@/lib/power/lowPower");
type PowerListener = (event: { lowPowerMode: boolean }) => void;
type AppStateListener = (state: string, returned: boolean) => void;

type Phone = {
  /** Whether the build has expo-battery's native module. */
  native: boolean;
  battery?: unknown;
};

/** The module as it loads on `phone`; `appState` is told each AppState change. */
function onPhone(phone: Phone): { power: Lowpower; appState: AppStateListener[]; packageLoaded: () => boolean } {
  const appState: AppStateListener[] = [];
  let packageLoaded = false;
  let loaded: Lowpower | undefined;
  jest.isolateModules(() => {
    jest.doMock("expo-modules-core", () => ({ requireOptionalNativeModule: () => (phone.native ? {} : null) }));
    jest.doMock("expo-battery", () => {
      packageLoaded = true;
      return phone.battery;
    });
    jest.doMock("@/lib/foregroundRefresh", () => ({
      onAppStateChange: (listener: AppStateListener) => {
        appState.push(listener);
        return () => appState.splice(appState.indexOf(listener), 1);
      },
    }));
    loaded = require("@/lib/power/lowPower") as Lowpower;
    // The loader is lazy: load the module here, while the mocks are this phone's.
    loaded.isLowPower();
  });
  jest.dontMock("expo-modules-core");
  jest.dontMock("expo-battery");
  jest.dontMock("@/lib/foregroundRefresh");
  if (!loaded) throw new Error("not loaded");
  return { power: loaded, appState, packageLoaded: () => packageLoaded };
}

/** expo-battery whose reads answer in turn from `answers` (each a promise the test settles). */
/** Each answer is a promise, or a function making one when the read is asked (a rejection made
 * early would be unhandled until then). */
function battery(answers: (Promise<boolean> | (() => Promise<boolean>))[]) {
  const listeners: PowerListener[] = [];
  const remove = jest.fn();
  return {
    listeners,
    remove,
    module: {
      isLowPowerModeEnabledAsync: jest.fn(() => {
        const answer = answers.shift();
        return typeof answer === "function" ? answer() : (answer ?? Promise.resolve(false));
      }),
      addLowPowerModeListener: jest.fn((listener: PowerListener) => {
        listeners.push(listener);
        return { remove };
      }),
    },
  };
}

function deferred() {
  let resolve!: (on: boolean) => void;
  const promise = new Promise<boolean>((done) => (resolve = done));
  return { promise, resolve };
}

const settle = () => new Promise<void>((resolve) => setImmediate(() => resolve()));

it("has power to spare on a build with no battery module, and never loads the package", () => {
  // The package's JS throws on import in such a build (`requireNativeModule`).
  const { power, packageLoaded } = onPhone({ native: false, battery: {} });
  expect(power.isLowPower()).toBe(false);
  expect(packageLoaded()).toBe(false);
});

it("has power to spare when the module cannot be asked, and says so once in the log", async () => {
  const warn = jest.spyOn(console, "warn").mockImplementation(() => undefined);
  const { power } = onPhone({
    native: true,
    battery: {
      isLowPowerModeEnabledAsync: () => Promise.reject(new Error("no")),
      addLowPowerModeListener: () => {
        throw new Error("no");
      },
    },
  });
  expect(power.isLowPower()).toBe(false);
  await settle();
  expect(power.isLowPower()).toBe(false);
  expect(warn).toHaveBeenCalledTimes(1);
  warn.mockRestore();
});

it("reads the mode once, then follows it, telling each listener", async () => {
  const phone = battery([Promise.resolve(true)]);
  const { power } = onPhone({ native: true, battery: phone.module });
  const heard = jest.fn();
  power.subscribeLowPower(heard);
  await settle();
  expect(power.isLowPower()).toBe(true);
  phone.listeners[0]({ lowPowerMode: false });
  expect(power.isLowPower()).toBe(false);
  expect(heard).toHaveBeenCalledTimes(2);
  // One read and one listener however many ask.
  power.isLowPower();
  power.subscribeLowPower(jest.fn());
  expect(phone.module.isLowPowerModeEnabledAsync).toHaveBeenCalledTimes(1);
  expect(phone.module.addLowPowerModeListener).toHaveBeenCalledTimes(1);
  power.resetLowPowerForTest();
  expect(phone.remove).toHaveBeenCalledTimes(1);
});

it("keeps a change heard after a read began, whatever that read answers", async () => {
  const first = deferred();
  const phone = battery([first.promise]);
  const { power } = onPhone({ native: true, battery: phone.module });
  phone.listeners[0]({ lowPowerMode: true });
  first.resolve(false);
  await settle();
  expect(power.isLowPower()).toBe(true);
});

// Review of #3171: the change event is lost while the app is away (Battery Saver turned off,
// or iOS ending Low Power Mode past 80%), and the app stayed in low power until a cold start.
it("reads the mode again on each return to the app", async () => {
  const phone = battery([Promise.resolve(true), Promise.resolve(false)]);
  const { power, appState } = onPhone({ native: true, battery: phone.module });
  await settle();
  expect(power.isLowPower()).toBe(true);
  // A blip (Control Centre) is no return: nothing is read.
  appState.forEach((listener) => listener("active", false));
  expect(phone.module.isLowPowerModeEnabledAsync).toHaveBeenCalledTimes(1);
  appState.forEach((listener) => listener("active", true));
  await settle();
  expect(phone.module.isLowPowerModeEnabledAsync).toHaveBeenCalledTimes(2);
  expect(power.isLowPower()).toBe(false);
});

it("lets the newest read or event win over an older read still on its way", async () => {
  const launch = deferred();
  const back = deferred();
  const phone = battery([launch.promise, back.promise]);
  const { power, appState } = onPhone({ native: true, battery: phone.module });
  appState.forEach((listener) => listener("active", true));
  // The return's read answers first; the launch's older read answers after it.
  back.resolve(true);
  await settle();
  launch.resolve(false);
  await settle();
  expect(power.isLowPower()).toBe(true);
});

// Review of #3171: the case above fails at the listener, so its read never runs; here the
// listener works and every read fails.
it("keeps power to spare when every read fails, saying so once in the log", async () => {
  const warn = jest.spyOn(console, "warn").mockImplementation(() => undefined);
  const phone = battery([() => Promise.reject(new Error("launch")), () => Promise.reject(new Error("back"))]);
  const { power, appState } = onPhone({ native: true, battery: phone.module });
  await settle();
  appState.forEach((listener) => listener("active", true));
  await settle();
  expect(phone.module.isLowPowerModeEnabledAsync).toHaveBeenCalledTimes(2);
  expect(power.isLowPower()).toBe(false);
  expect(warn).toHaveBeenCalledTimes(1);
  warn.mockRestore();
});
