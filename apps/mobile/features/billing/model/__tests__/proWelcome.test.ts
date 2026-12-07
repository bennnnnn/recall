// The welcome to Pro: once per account, its file kept across launches, the trial's renewal
// date only as the store gives it.

const mockFiles = new Map<string, string>();
jest.mock("@/lib/storage/filePrefs", () => ({
  prefFilePath: (name: string) => `doc/${name}`,
  safePrefUserId: (id: string) => id,
  readPrefFile: async (path: string) => mockFiles.get(path) ?? null,
  writePrefFile: async (path: string, value: string) => {
    mockFiles.set(path, value);
  },
}));
const mockStoreTrial = jest.fn(async (): Promise<{ ends: Date } | null> => null);
jest.mock("@/features/billing/model/purchases", () => ({ currentStoreTrial: () => mockStoreTrial() }));

type Model = typeof import("@/features/billing/model/proWelcome");

/** The module as a fresh launch loads it: no session state, the files as they were. */
function launch(): Model {
  let model: Model | undefined;
  jest.isolateModules(() => {
    model = jest.requireActual("@/features/billing/model/proWelcome");
  });
  return model!;
}

beforeEach(() => {
  mockFiles.clear();
  mockStoreTrial.mockReset().mockResolvedValue(null);
});

it("is due once for an account, and never again in that session", async () => {
  const model = launch();
  await model.welcomeToPro("user-1", false);
  expect(model.proWelcomeDue()).toEqual({ account: "user-1", trial: false, renews: null });
  model.dismissProWelcome();
  await model.welcomeToPro("user-1", false);
  expect(model.proWelcomeDue()).toBeNull();
});

it("is never due again for that account after a relaunch (a lapse and a second purchase)", async () => {
  await launch().welcomeToPro("user-1", false);
  const next = launch();
  await next.welcomeToPro("user-1", true);
  expect(next.proWelcomeDue()).toBeNull();
  // Another account on the same phone still gets its own.
  await next.welcomeToPro("user-2", false);
  expect(next.proWelcomeDue()?.account).toBe("user-2");
});

it("says when a trial renews only from the store's own end", async () => {
  const ends = new Date(2026, 11, 10);
  mockStoreTrial.mockResolvedValue({ ends });
  const model = launch();
  await model.welcomeToPro("user-1", true);
  expect(model.proWelcomeDue()).toEqual({ account: "user-1", trial: true, renews: ends });
});

it("knows a trial from the store when the purchase could not say (a restore)", async () => {
  const ends = new Date(2026, 11, 10);
  mockStoreTrial.mockResolvedValue({ ends });
  const model = launch();
  await model.welcomeToPro("user-1", false);
  expect(model.proWelcomeDue()?.trial).toBe(true);
});

it("names no date when the store gives none, and still says the trial is on", async () => {
  mockStoreTrial.mockRejectedValue(new Error("store"));
  const model = launch();
  await model.welcomeToPro("user-1", true);
  expect(model.proWelcomeDue()).toEqual({ account: "user-1", trial: true, renews: null });
});
