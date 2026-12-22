import { preparePickedAsset } from "@/features/attachments/model/attachmentPrep";
import { measureScanImage } from "@/features/scanner/model/scanImage";

// Each decode waits here until the test settles it: what the native manipulator holds open.
type Render = { uri: string; resolve: (image: unknown) => void; reject: (error: Error) => void };
const renders: Render[] = [];
const mockManipulate = jest.fn((uri: string) => ({
  renderAsync: () => new Promise((resolve, reject) => renders.push({ uri, resolve, reject })),
  release: jest.fn(),
}));
jest.mock("expo-image-manipulator", () => ({
  ImageManipulator: { manipulate: (uri: string) => mockManipulate(uri) },
  SaveFormat: { JPEG: "jpeg", PNG: "png", WEBP: "webp" },
}));
jest.mock("expo-file-system", () => ({
  File: class {
    exists = true;
    size = 1000;
  },
}));
jest.mock("expo-file-system/legacy", () => ({ deleteAsync: jest.fn(async () => undefined) }));
jest.mock("@/features/attachments/model/localAttachmentFile", () => ({
  adoptLocalCopy: jest.fn(),
  discardLocalCopy: jest.fn(),
  ownsLocalCopy: () => true,
}));

const decoded = () => ({
  width: 800, height: 600, release: jest.fn(), saveAsync: async () => ({ uri: "file:///saved.jpg" }),
});
const flush = async () => {
  for (let turn = 0; turn < 5; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
};

beforeEach(() => {
  renders.length = 0;
  mockManipulate.mockClear();
});

// Review of #3191: the scanner and the attachment picker share one native bitmap budget. The
// second decode starts only once the first has let go of its bitmap, failed or not.
it.each([
  ["the scanner, then a picked photo", ["scan", "pick"]],
  ["a picked photo, then the scanner", ["pick", "scan"]],
] as const)("decodes one image at a time across callers: %s", async (_name, order) => {
  const uris = { scan: "file:///scan.jpg", pick: "file:///pick.heic" };
  const start = (who: "scan" | "pick") => who === "scan"
    ? measureScanImage(uris.scan)
    : preparePickedAsset({ uri: uris.pick, contentType: "image/heic", fileName: "pick.heic" });
  const started = new Map(order.map((who) => [uris[who], start(who)] as const));
  started.forEach((work) => work.catch(() => undefined));
  await flush();
  expect(mockManipulate).toHaveBeenCalledTimes(1);
  const holder = renders[0]!;

  holder.reject(new Error("decode failed")); // A failed decode lets go too.
  await expect(started.get(holder.uri)).rejects.toBeDefined();
  await flush();
  expect(mockManipulate).toHaveBeenCalledTimes(2);
  const next = renders[1]!;
  expect(next.uri).not.toBe(holder.uri);

  next.resolve(decoded());
  await expect(started.get(next.uri)).resolves.toBeDefined();
});
