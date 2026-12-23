import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { startRefund } from "@/features/attachments/model/refundUpload";
import { refundsLanded } from "@/features/attachments/model/uploadRefunds";

jest.mock("@/lib/api", () => ({ api: { cancelAttachment: jest.fn() } }));
let mockGeneration = 1;
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockGeneration }));

const cancel = api.cancelAttachment as jest.Mock;
const unavailable = () => new ApiRequestError(503, JSON.stringify({ detail: "busy" }), 1000);

beforeEach(() => {
  jest.useFakeTimers();
  mockGeneration = 1;
  cancel.mockReset();
});
afterEach(() => jest.useRealTimers());

async function settle(ms = 10_000): Promise<void> {
  await jest.advanceTimersByTimeAsync(ms);
}

it("retries a refund the server could not take once, in the same sign-in", async () => {
  cancel.mockRejectedValueOnce(unavailable()).mockResolvedValueOnce(undefined);
  startRefund("token", 1, "upload-1");
  await settle();
  expect(cancel.mock.calls).toEqual([["token", "upload-1"], ["token", "upload-1"]]);
});

// Review of #3190: the refund is the account's own; another sign-in never sends it with the old token.
it("drops a refund's retry once the account changes while it waits", async () => {
  cancel.mockRejectedValueOnce(unavailable()).mockResolvedValue(undefined);
  startRefund("token", 1, "upload-1");
  await jest.advanceTimersByTimeAsync(0);
  expect(cancel).toHaveBeenCalledTimes(1);
  mockGeneration = 2;
  await settle();
  expect(cancel).toHaveBeenCalledTimes(1);
});

it("sends no refund for an upload named only after the account changed", async () => {
  let name!: (id: string) => void;
  startRefund("token", 1, new Promise<string>((resolve) => { name = resolve; }));
  mockGeneration = 2;
  name("upload-1");
  await settle();
  expect(cancel).not.toHaveBeenCalled();
  expect(refundsLanded(1)).toBeNull();
});
