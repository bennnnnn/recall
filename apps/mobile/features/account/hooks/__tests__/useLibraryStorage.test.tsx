import { act, renderHook } from "@testing-library/react-native";

import { useLibraryStorage } from "@/features/account/hooks/useLibraryStorage";
import { noteLibraryChanged } from "@/features/attachments/api";
import { emitAppEvent } from "@/lib/appEvents";

let mockAccount: string | null = "u1";
let mockToken = "tok-1";
let mockPlan = "free";
const mockGetStorage = jest.fn();

// The screen's focus: on mount and whenever its callback changes, and again when a test
// comes back to it from a sub-page (`refocus`).
let mockFocus: (() => void) | null = null;
jest.mock("expo-router", () => ({
  useFocusEffect: (effect: () => void) => {
    mockFocus = effect;
    (jest.requireActual("react") as typeof import("react")).useEffect(effect, [effect]);
  },
}));
const refocus = async () => { await act(async () => { mockFocus?.(); }); };
jest.mock("@/contexts/accountSession", () => {
  const getToken = () => mockToken;
  return { useAccountSession: () => ({ account: mockAccount, getToken }) };
});
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ user: { plan: mockPlan } }) }));
jest.mock("@/features/attachments/api", () => ({
  ...jest.requireActual("@/features/attachments/model/libraryChanges"),
  attachmentsApi: { getLibraryStorage: (token: string) => mockGetStorage(token) },
}));
jest.mock("@/lib/network/useReconnectRefresh", () => ({ useReconnectRefresh: () => undefined }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));

const MB = 1024 ** 2;

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

beforeEach(() => {
  mockAccount = "u1";
  mockToken = "tok-1";
  mockPlan = "free";
  mockGetStorage.mockReset();
});

it("shows what Library keeps of the plan's total", async () => {
  mockGetStorage.mockResolvedValue({ used_bytes: 120 * MB, limit_bytes: 400 * MB });
  const { result } = await renderHook(() => useLibraryStorage());
  await act(async () => {});
  expect(mockGetStorage).toHaveBeenCalledWith("tok-1");
  expect(result.current).toEqual({ usedBytes: 120 * MB, limitBytes: 400 * MB });
});

it("never shows a free plan's answer once the plan is Pro", async () => {
  const freeRead = deferred<{ used_bytes: number; limit_bytes: number }>();
  mockGetStorage.mockReturnValueOnce(freeRead.promise);
  const { result, rerender } = await renderHook(() => useLibraryStorage());
  // The plan changes while the free plan's read is still out; Pro's read stays out.
  mockPlan = "pro";
  mockGetStorage.mockReturnValueOnce(new Promise(() => {}));
  await rerender({});
  await act(async () => freeRead.resolve({ used_bytes: 120 * MB, limit_bytes: 400 * MB }));
  expect(result.current).toBeNull();
});

it("never shows another account's answer", async () => {
  const firstRead = deferred<{ used_bytes: number; limit_bytes: number }>();
  mockGetStorage.mockReturnValueOnce(firstRead.promise);
  const { result, rerender } = await renderHook(() => useLibraryStorage());
  mockAccount = "u2";
  mockGetStorage.mockReturnValueOnce(new Promise(() => {}));
  await rerender({});
  await act(async () => firstRead.resolve({ used_bytes: 120 * MB, limit_bytes: 400 * MB }));
  expect(result.current).toBeNull();
});

it("reads nothing again when only the token rotates", async () => {
  mockGetStorage.mockResolvedValue({ used_bytes: 0, limit_bytes: 400 * MB });
  const { rerender } = await renderHook(() => useLibraryStorage());
  await act(async () => {});
  mockToken = "tok-2";
  await rerender({});
  await act(async () => {});
  expect(mockGetStorage).toHaveBeenCalledTimes(1);
});

it("keeps the new plan's answer when the old read lands after it", async () => {
  const freeRead = deferred<{ used_bytes: number; limit_bytes: number }>();
  const proRead = deferred<{ used_bytes: number; limit_bytes: number }>();
  mockGetStorage.mockReturnValueOnce(freeRead.promise).mockReturnValueOnce(proRead.promise);
  const { result, rerender } = await renderHook(() => useLibraryStorage());
  mockPlan = "pro";
  await rerender({});
  await act(async () => proRead.resolve({ used_bytes: 120 * MB, limit_bytes: 4096 * MB }));
  await act(async () => freeRead.resolve({ used_bytes: 120 * MB, limit_bytes: 400 * MB }));
  expect(result.current).toEqual({ usedBytes: 120 * MB, limitBytes: 4096 * MB });
});

describe("coming back to Settings", () => {
  const later = (ms: number) => jest.spyOn(Date, "now").mockReturnValue(Date.now() + ms);
  afterEach(() => jest.restoreAllMocks());

  it("reads nothing again within the context window", async () => {
    mockGetStorage.mockResolvedValue({ used_bytes: 0, limit_bytes: 400 * MB });
    await renderHook(() => useLibraryStorage());
    await act(async () => {});
    await refocus();
    await refocus();
    expect(mockGetStorage).toHaveBeenCalledTimes(1);
  });

  it("reads again once the copy is past the window", async () => {
    mockGetStorage.mockResolvedValue({ used_bytes: 0, limit_bytes: 400 * MB });
    await renderHook(() => useLibraryStorage());
    await act(async () => {});
    later(21_000);
    await refocus();
    expect(mockGetStorage).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["a file uploaded or deleted", () => noteLibraryChanged()],
    ["a picture saved into a chat", () => emitAppEvent("attachmentAdded", { chatId: "c1" })],
    ["chats deleted", () => emitAppEvent("chatsDeleted", { chatIds: "all" })],
  ])("reads again at once after %s", async (_case, change) => {
    mockGetStorage.mockResolvedValue({ used_bytes: 0, limit_bytes: 400 * MB });
    await renderHook(() => useLibraryStorage());
    await act(async () => {});
    later(1);
    change();
    later(2);
    await refocus();
    expect(mockGetStorage).toHaveBeenCalledTimes(2);
  });
});
