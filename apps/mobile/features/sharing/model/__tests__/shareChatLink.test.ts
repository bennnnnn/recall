import { shareChatLink, type ShareLinkReport } from "@/features/sharing/model/shareChatLink";

const mockCreate = jest.fn();
const mockLinkSheet = jest.fn(async (_options: { url: string; title?: string | null }) => {});
const mockConfirm = jest.fn(async (_options: { title: string; message?: string }) => true);
let mockExplained: boolean | null = null;

jest.mock("@/lib/i18n", () => ({ __esModule: true, default: { t: (key: string) => key } }));
jest.mock("@/lib/api", () => ({ api: { createShareLink: (...args: unknown[]) => mockCreate(...args) } }));
jest.mock("@/lib/share/text", () => ({
  presentLinkShareSheet: (options: { url: string; title?: string | null }) => mockLinkSheet(options),
}));
jest.mock("@/lib/share/file", () => ({ shareOneAtATime: (share: () => Promise<void>) => share() }));
jest.mock("@/ui/overlay/dialogs", () => ({
  confirmDialog: (options: { title: string; message?: string }) => mockConfirm(options),
}));
// The phone's answer, kept in memory as its file would keep it.
jest.mock("@/lib/storage/filePrefs", () => ({
  createFilePref: () => ({
    get: async () => mockExplained === true,
    set: async (value: boolean) => {
      mockExplained = value;
    },
  }),
}));

const URL = "https://recall.example/s/aaaaaaaaaaaaaaaaaaaaaa";

function report(overrides: Partial<ShareLinkReport> = {}) {
  return {
    creating: jest.fn(),
    settled: jest.fn(),
    failed: jest.fn(),
    current: () => true,
    ...overrides,
  };
}

beforeEach(() => {
  jest.clearAllMocks();
  mockExplained = null;
  mockCreate.mockResolvedValue({ id: "aaaaaaaaaaaaaaaaaaaaaa", url: URL });
});

it("asks once what a link shows, then makes it and opens the share sheet with its title", async () => {
  const first = report();
  await shareChatLink("tok", { id: "chat-1", title: "Quadratics" }, first);

  expect(mockConfirm).toHaveBeenCalledTimes(1);
  expect(mockConfirm.mock.calls[0][0]).toMatchObject({
    title: "share.link_confirm_title",
    message: "share.link_confirm_body",
  });
  expect(mockCreate).toHaveBeenCalledWith("tok", "chat-1");
  expect(first.creating).toHaveBeenCalledTimes(1);
  expect(first.settled).toHaveBeenCalledTimes(1);
  expect(mockLinkSheet).toHaveBeenCalledWith({ url: URL, title: "Quadratics" });

  await shareChatLink("tok", { id: "chat-1", title: null }, report());
  expect(mockConfirm).toHaveBeenCalledTimes(1);
  expect(mockLinkSheet).toHaveBeenLastCalledWith({ url: URL, title: "share.default_title" });
});

it("makes no link when the first-time question is cancelled, and asks again next time", async () => {
  mockConfirm.mockResolvedValueOnce(false);
  const cancelled = report();
  await shareChatLink("tok", { id: "chat-1", title: "T" }, cancelled);

  expect(mockCreate).not.toHaveBeenCalled();
  expect(cancelled.creating).not.toHaveBeenCalled();

  await shareChatLink("tok", { id: "chat-1", title: "T" }, report());
  expect(mockConfirm).toHaveBeenCalledTimes(2);
  expect(mockCreate).toHaveBeenCalledTimes(1);
});

it("says a link could not be made, and its Retry makes it again", async () => {
  mockExplained = true;
  mockCreate.mockRejectedValueOnce(new Error("offline"));
  const failing = report();
  await shareChatLink("tok", { id: "chat-1", title: "T" }, failing);

  expect(failing.settled).toHaveBeenCalledTimes(1);
  expect(failing.failed).toHaveBeenCalledWith("share.link_failed", expect.any(Function));
  expect(mockLinkSheet).not.toHaveBeenCalled();

  const retry = (failing.failed as jest.Mock).mock.calls[0][1] as () => void;
  retry();
  await new Promise<void>((resolve) => {
    setImmediate(() => resolve());
  });
  expect(mockCreate).toHaveBeenCalledTimes(2);
  expect(mockLinkSheet).toHaveBeenCalledWith({ url: URL, title: "T" });
});

it("treats a closed share sheet as no failure", async () => {
  mockExplained = true;
  mockLinkSheet.mockRejectedValueOnce(new Error("User did not share"));
  const closed = report();
  await shareChatLink("tok", { id: "chat-1", title: "T" }, closed);

  expect(closed.failed).not.toHaveBeenCalled();
});

it("opens nothing for a screen that is gone by the time the link is made", async () => {
  mockExplained = true;
  const gone = report({ current: jest.fn().mockReturnValueOnce(true).mockReturnValue(false) });
  await shareChatLink("tok", { id: "chat-1", title: "T" }, gone);

  expect(mockCreate).toHaveBeenCalledTimes(1);
  expect(mockLinkSheet).not.toHaveBeenCalled();
});
