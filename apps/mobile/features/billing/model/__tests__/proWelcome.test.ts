// The welcome to Pro: once per account, its file kept across launches.

const mockFiles = new Map<string, string>();
jest.mock("@/lib/storage/filePrefs", () => ({
  prefFilePath: (name: string) => `doc/${name}`,
  safePrefUserId: (id: string) => id,
  readPrefFile: async (path: string) => mockFiles.get(path) ?? null,
  writePrefFile: async (path: string, value: string) => {
    mockFiles.set(path, value);
  },
}));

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
});

it("is due once for an account, and never again in that session", async () => {
  const model = launch();
  await model.welcomeToPro("user-1");
  expect(model.proWelcomeDue()).toEqual({ account: "user-1" });
  model.dismissProWelcome();
  await model.welcomeToPro("user-1");
  expect(model.proWelcomeDue()).toBeNull();
});

it("is never due again for that account after a relaunch (a lapse and a second purchase)", async () => {
  await launch().welcomeToPro("user-1");
  const next = launch();
  await next.welcomeToPro("user-1");
  expect(next.proWelcomeDue()).toBeNull();
  // Another account on the same phone still gets its own.
  await next.welcomeToPro("user-2");
  expect(next.proWelcomeDue()?.account).toBe("user-2");
});

it("lets the trial reminder ask at once with no welcome due, else once it closes", async () => {
  const model = launch();
  let settled = false;
  await model.afterProWelcome().then(() => (settled = true));
  expect(settled).toBe(true);

  await model.welcomeToPro("user-1");
  settled = false;
  const after = model.afterProWelcome().then(() => (settled = true));
  await Promise.resolve();
  expect(settled).toBe(false);
  model.dismissProWelcome();
  await after;
  expect(settled).toBe(true);
});
