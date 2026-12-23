import { act, renderHook } from "@testing-library/react-native";

import { usePdfPreview } from "@/features/attachments/hooks/usePdfPreview";
import { ensureLocalAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import { lightTheme as mockLightTheme } from "@/lib/theme/colors";
import { readVendorLibraries } from "@/lib/vendorAssets";

const mockAccountSession = { account: "user-1:0", getToken: () => "tok" };
jest.mock("@/contexts/accountSession", () => ({ useAccountSession: () => mockAccountSession }));
jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({ ensureLocalAttachmentFile: jest.fn() }));
jest.mock("@/lib/vendorAssets", () => ({ readVendorLibraries: jest.fn(async () => ({})) }));
jest.mock("expo-file-system/legacy", () => ({
  EncodingType: { Base64: "base64" },
  getInfoAsync: jest.fn(async () => ({ exists: true, size: 3 })),
  readAsStringAsync: jest.fn(async () => "QUJD"),
}));
jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => mockLightTheme,
}));

// The download reports its percent and never ends, as one still under way.
const reported = new Map<string, (percent: number) => void>();
beforeEach(() => {
  reported.clear();
  jest.mocked(ensureLocalAttachmentFile).mockReset().mockImplementation(({ uri, onProgress }) => {
    if (onProgress) reported.set(uri, onProgress);
    return new Promise<string>(() => {});
  });
});

it("never shows one file's percent under another's spinner", async () => {
  const seen: { uri: string; progress: number | null }[] = [];
  const hook = await renderHook(({ uri }: { uri: string }) => {
    const preview = usePdfPreview({ uri, fileName: "a.pdf", enabled: true });
    if (preview.status === "loading") seen.push({ uri, progress: preview.progress });
    return preview;
  }, { initialProps: { uri: "https://api.test/a" } });
  await act(async () => reported.get("https://api.test/a")!(100));
  expect(hook.result.current).toEqual({ status: "loading", progress: 100 });
  seen.length = 0;
  await hook.rerender({ uri: "https://api.test/b" });
  expect(seen.length).toBeGreaterThan(0);
  expect(seen.every((frame) => frame.uri === "https://api.test/b" && frame.progress === null)).toBe(true);
  await act(async () => reported.get("https://api.test/b")!(12));
  expect(hook.result.current).toEqual({ status: "loading", progress: 12 });
});

// Review of #3191: a password-protected PDF's message is that file's, never the next one's.
it("opens the next file without the last one's password message", async () => {
  jest.mocked(ensureLocalAttachmentFile).mockImplementation(async ({ uri }) => `file:///cache/${uri.slice(-1)}.pdf`);
  jest.mocked(readVendorLibraries).mockResolvedValue({ pdf: "/*pdf.js*/", pdfWorker: "/*worker*/" } as Awaited<ReturnType<typeof readVendorLibraries>>);
  const seen: { uri: string; status: string }[] = [];
  const hook = await renderHook(({ uri }: { uri: string }) => {
    const preview = usePdfPreview({ uri, fileName: "a.pdf", enabled: true });
    seen.push({ uri, status: preview.status });
    return preview;
  }, { initialProps: { uri: "https://api.test/a" } });
  await act(async () => {});
  const ready = hook.result.current;
  if (ready.status !== "ready") throw new Error(`not ready: ${ready.status}`);
  const { ref, onMessage } = ready.webViewProps as unknown as {
    ref: (view: object | null) => void;
    onMessage: (event: { nativeEvent: { data: string } }) => Promise<void>;
  };
  ref({}); // The WebView mounts: its messages count.
  await act(async () => onMessage({ nativeEvent: { data: "password" } }));
  expect(hook.result.current).toEqual({ status: "password" });
  seen.length = 0;
  await hook.rerender({ uri: "https://api.test/b" });
  expect(seen.length).toBeGreaterThan(0);
  expect(seen.every((frame) => frame.uri === "https://api.test/b" && frame.status !== "password")).toBe(true);
});

// Closed at 47% and reopened: the first frames showed "47%" until the new transfer's reset.
it("starts a reopened file's percent from nothing", async () => {
  const seen: (number | null)[] = [];
  const hook = await renderHook(({ enabled }: { enabled: boolean }) => {
    const preview = usePdfPreview({ uri: "https://api.test/a", fileName: "a.pdf", enabled });
    if (preview.status === "loading") seen.push(preview.progress);
    return preview;
  }, { initialProps: { enabled: true } });
  await act(async () => reported.get("https://api.test/a")!(47));
  expect(hook.result.current).toEqual({ status: "loading", progress: 47 });
  await hook.rerender({ enabled: false });
  seen.length = 0;
  await hook.rerender({ enabled: true });
  expect(seen.length).toBeGreaterThan(0);
  expect(seen.every((progress) => progress === null)).toBe(true);
});

// Review of #3191: a failure stayed with its file across a close, so a reopened viewer's first
// frame showed the last error (and its Retry) before the new download began.
it("reopens a failed file without its last error", async () => {
  jest.mocked(ensureLocalAttachmentFile).mockRejectedValueOnce(new Error("timeout"));
  const seen: string[] = [];
  const hook = await renderHook(({ enabled }: { enabled: boolean }) => {
    const preview = usePdfPreview({ uri: "https://api.test/a", fileName: "a.pdf", enabled });
    seen.push(preview.status);
    return preview;
  }, { initialProps: { enabled: true } });
  await act(async () => {});
  expect(hook.result.current).toEqual({ status: "failed" });
  await hook.rerender({ enabled: false });
  jest.mocked(ensureLocalAttachmentFile).mockReturnValueOnce(new Promise(() => {}));
  seen.length = 0;
  await hook.rerender({ enabled: true });
  expect(seen.length).toBeGreaterThan(0);
  expect(seen).not.toContain("failed");
});

// Review of #3191: Library's viewer closes by clearing its uri; the same PDF reopened goes back to
// the page it was left on, and another file opens at its own start.
it("reopens a PDF at the page it was left on, once its uri was cleared", async () => {
  jest.mocked(ensureLocalAttachmentFile).mockImplementation(async ({ uri }) => `file:///cache/${uri.slice(-1)}.pdf`);
  jest.mocked(readVendorLibraries).mockResolvedValue({ pdf: "/*pdf.js*/", pdfWorker: "/*worker*/" } as Awaited<ReturnType<typeof readVendorLibraries>>);
  const hook = await renderHook(({ uri }: { uri: string | null }) =>
    usePdfPreview({ uri, fileName: "a.pdf", enabled: true }), { initialProps: { uri: "https://api.test/a" as string | null } });
  type Bridge = { ref: (view: object | null) => void; onMessage: (event: { nativeEvent: { data: string } }) => Promise<void> };
  const bridge = async (): Promise<Bridge> => {
    await act(async () => {});
    const ready = hook.result.current;
    if (ready.status !== "ready") throw new Error(`not ready: ${ready.status}`);
    return ready.webViewProps as unknown as Bridge;
  };
  const injected: string[] = [];
  const first = await bridge();
  first.ref({ injectJavaScript: (source: string) => injected.push(source) });
  await act(async () => first.onMessage({ nativeEvent: { data: "read:0" } })); // The whole 3 bytes.
  await act(async () => first.onMessage({ nativeEvent: { data: "page:20:500000" } }));
  await hook.rerender({ uri: null }); // Closed.
  await hook.rerender({ uri: "https://api.test/b" }); // Another file opens at its start.
  const other = await bridge();
  other.ref({ injectJavaScript: (source: string) => injected.push(source) });
  await act(async () => other.onMessage({ nativeEvent: { data: "read:0" } }));
  expect(injected.at(-1)).toContain('{"page":1,"fraction":0}');
  await hook.rerender({ uri: null });
  await hook.rerender({ uri: "https://api.test/a" }); // The first, reopened.
  const reopened = await bridge();
  reopened.ref({ injectJavaScript: (source: string) => injected.push(source) });
  await act(async () => reopened.onMessage({ nativeEvent: { data: "read:0" } }));
  expect(injected.at(-1)).toContain('{"page":20,"fraction":0.5}');
});
