// Review of #2621: Memory stays mounted across a blur and return now, so state a visit sets
// must end however the visit ended: Clear all's busy ends; only the toasts belong to the visit.
import { act, renderHook } from "@testing-library/react-native";

import { useClearAllMemories } from "@/features/memory/hooks/useClearAllMemories";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { reportRecoverableError } from "@/lib/reportRecoverableError";

const mockFeedback = { success: jest.fn(), warning: jest.fn(), error: jest.fn() };
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: "token" }) }));
jest.mock("@/lib/api", () => ({ api: { clearMemories: jest.fn() } }));
jest.mock("@/lib/haptics", () => ({ notifyDestructive: jest.fn() }));
jest.mock("@/ui/overlay/dialogs", () => ({ confirmDialog: jest.fn(async () => true) }));
jest.mock("@/features/memory/model/memoryDocumentsCache", () => ({ invalidateMemoryDocuments: jest.fn() }));
jest.mock("@/features/memory/model/memoryListCache", () => ({ setMemoriesCache: jest.fn() }));
jest.mock("@/lib/reportRecoverableError", () => ({ reportRecoverableError: jest.fn() }));

let current = true;
const isCurrentView = () => current;

beforeEach(() => {
  jest.clearAllMocks();
  current = true;
});

it("ends Clear all's busy that finished while the page was away", async () => {
  let done!: () => void;
  (api.clearMemories as jest.Mock).mockReturnValue(new Promise<void>((resolve) => { done = resolve; }));
  const { result } = await renderHook(() => useClearAllMemories(isCurrentView));
  let clearing!: Promise<boolean>;
  await act(async () => { clearing = result.current.clearAll(); await Promise.resolve(); });
  expect(result.current.busy).toBe(true);
  await act(async () => { current = false; done(); await clearing; });
  expect(result.current.busy).toBe(false);
});

// Each said "Something went wrong": busy, over a limit and Recall down have their own words; anything else names Clear all.
it.each([
  [409, { code: "memory_busy", message: "busy" }, "memory.busy"],
  [429, { code: "rate_limited", message: "slow down" }, "memory.limited"],
  [503, { code: "unavailable", message: "down" }, "common.service_unavailable"],
  [500, { code: "failed", message: "boom" }, "memory.clear_failed"],
])("says why Clear all was refused: %i", async (status, detail, key) => {
  (api.clearMemories as jest.Mock).mockRejectedValue(new ApiRequestError(status, JSON.stringify({ detail })));
  const { result } = await renderHook(() => useClearAllMemories(isCurrentView));
  await act(async () => { expect(await result.current.clearAll()).toBe(false); });
  expect(reportRecoverableError).toHaveBeenCalledWith(mockFeedback, key);
});
