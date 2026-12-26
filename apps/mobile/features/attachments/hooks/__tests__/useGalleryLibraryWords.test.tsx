/**
 * A Library action that failed on this phone or got no answer, in the phone's language. Its
 * English showed as it came in a Hindi Library: "Could not reach the Recall server…",
 * "Network request failed", "Could not attach", "Could not open this attachment.".
 */
import React from "react";
import { Text } from "react-native";
import { act, render } from "@testing-library/react-native";

import { useGalleryLibrary } from "@/features/attachments/hooks/useGalleryLibrary";
import { pendingFromLibraryItem } from "@/features/attachments/model/pendingFromLibraryItem";
import { shareChatAttachment } from "@/features/attachments/model/downloadChatAttachment";
import { api, type AttachmentListItem } from "@/lib/api";
import { serverUnreachableError } from "@/lib/api/deadline";
import { registerConnectionCheck } from "@/lib/network/connectionLine";
import { SharingUnavailableError } from "@/lib/share/unavailable";
import { ensureLocale } from "@/lib/i18n";
import hi from "@/lib/i18n/hi.json";

jest.unmock("react-i18next");
jest.mock("@/features/attachments/model/localAttachmentFile", () => ({ discardLocalCopy: jest.fn() }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "token" }));
const mockFeedback = { error: jest.fn(), success: jest.fn(), info: jest.fn(), warning: jest.fn(), show: jest.fn(), dismiss: jest.fn() };
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));
jest.mock("@/ui/overlay/dialogs", () => ({ confirmDialog: jest.fn(async () => true), alertDialog: jest.fn() }));
jest.mock("expo-router", () => {
  const { useEffect } = jest.requireActual<typeof import("react")>("react");
  return {
    useRouter: () => ({ canGoBack: () => true, back: jest.fn(), replace: jest.fn() }),
    useLocalSearchParams: () => ({}),
    useFocusEffect: (callback: () => void) => useEffect(callback, [callback]),
  };
});
jest.mock("@/lib/api", () => ({ api: { deleteAttachment: jest.fn() } }));
jest.mock("@/features/attachments/model/pendingFromLibraryItem", () => ({ pendingFromLibraryItem: jest.fn() }));
jest.mock("@/features/attachments/model/galleryLayout", () => ({ getGalleryLayout: async () => "grid", peekGalleryLayout: () => "grid", setGalleryLayout: jest.fn() }));
jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({ shareChatAttachment: jest.fn() }));
jest.mock("@/features/attachments/model/attachmentUri", () => ({ resolveAttachmentUri: () => "https://api.test/attachments/one/file" }));
jest.mock("@/lib/haptics", () => ({ selection: jest.fn(), tap: jest.fn(), notifyDestructive: jest.fn() }));

const item = { id: "one", content_type: "image/png", download_url: "/attachments/one/file" } as AttachmentListItem;
let library: ReturnType<typeof useGalleryLibrary>;
let showOnly: (items: AttachmentListItem[]) => void;
function Probe() {
  const [items, setItems] = React.useState([item]);
  const result = useGalleryLibrary(items, (id) => setItems((current) => current.filter((listed) => listed.id !== id)));
  React.useLayoutEffect(() => { library = result; showOnly = setItems; }, [result]);
  return <Text>Library</Text>;
}

beforeAll(async () => { await ensureLocale("hi"); });
afterAll(async () => { await ensureLocale("en"); });
beforeEach(() => { jest.clearAllMocks(); });

const NO_ANSWER: [string, Error][] = [
  ["a refresh past its deadline", serverUnreachableError()],
  ["no connection", new TypeError("Network request failed")],
];

it.each(NO_ANSWER)("says a delete got no answer (%s) in Hindi", async (_label, failure) => {
  jest.mocked(api.deleteAttachment).mockRejectedValueOnce(failure);
  await render(<Probe />);
  await act(async () => { library.confirmDelete(item); });
  await act(async () => { await Promise.resolve(); });
  expect(mockFeedback.error).toHaveBeenCalledWith(hi["common.unreachable"]);
});

it.each(NO_ANSWER)("says a share got no answer (%s) in Hindi", async (_label, failure) => {
  jest.mocked(shareChatAttachment).mockRejectedValueOnce(failure);
  await render(<Probe />);
  await act(async () => { await library.shareFile(item); });
  expect(mockFeedback.error).toHaveBeenCalledWith(hi["common.unreachable"]);
});

it.each([
  ["an attach", "Could not attach", "chat.attach_failed"],
  ["a share", "Could not open this attachment.", "common.share_failed"],
] as const)("words %s that failed on the phone in Hindi", async (action, english, key) => {
  if (action === "an attach") jest.mocked(pendingFromLibraryItem).mockRejectedValueOnce(new Error(english));
  else jest.mocked(shareChatAttachment).mockRejectedValueOnce(new Error(english));
  await render(<Probe />);
  await act(async () => {
    if (action === "an attach") await library.attachToComposer(item);
    else await library.shareFile(item);
  });
  expect(mockFeedback.error).toHaveBeenCalledWith(hi[key]);
  expect(mockFeedback.error).not.toHaveBeenCalledWith(english);
});

// Android without expo-sharing (lib/share/file.ts): since #2081 it read as the generic "Share failed".
it("says to update the app when this build cannot share files, in Hindi", async () => {
  jest.mocked(shareChatAttachment).mockRejectedValueOnce(new SharingUnavailableError());
  await render(<Probe />);
  await act(async () => { await library.shareFile(item); });
  expect(mockFeedback.error).toHaveBeenCalledWith(hi["common.share_needs_update"]);
});

describe("found offline (review of #3145)", () => {
  let unregister: () => void = () => undefined;
  afterEach(() => unregister());

  it.each(["a delete", "a share", "an attach"] as const)(
    "says %s that got no answer is offline, in Hindi",
    async (action) => {
      unregister = registerConnectionCheck(async () => "no_internet");
      const failure = new TypeError("Network request failed");
      if (action === "a delete") jest.mocked(api.deleteAttachment).mockRejectedValueOnce(failure);
      else if (action === "a share") jest.mocked(shareChatAttachment).mockRejectedValueOnce(failure);
      else jest.mocked(pendingFromLibraryItem).mockRejectedValueOnce(failure);
      await render(<Probe />);
      await act(async () => {
        if (action === "a delete") library.confirmDelete(item);
        else if (action === "a share") await library.shareFile(item);
        else await library.attachToComposer(item);
      });
      await act(async () => { for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
      expect(mockFeedback.error).toHaveBeenCalledWith(hi["common.offline_try_again"]);
    },
  );

  it("frees the tile before the connection is checked, which takes seconds", async () => {
    let found!: (status: "no_internet") => void;
    unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
    jest.mocked(pendingFromLibraryItem).mockRejectedValueOnce(new TypeError("Network request failed"));
    await render(<Probe />);
    await act(async () => { await library.attachToComposer(item); });
    expect(library.busyItemId).toBeNull();
    expect(mockFeedback.error).not.toHaveBeenCalled();
    await act(async () => { found("no_internet"); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    expect(mockFeedback.error).toHaveBeenCalledWith(hi["common.offline_try_again"]);
  });

  it("frees Delete before the check, and a retry that deleted the item leaves no toast", async () => {
    let found!: (status: "no_internet") => void;
    unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
    jest.mocked(api.deleteAttachment).mockRejectedValueOnce(new TypeError("Network request failed")).mockResolvedValueOnce(undefined as never);
    await render(<Probe />);
    await act(async () => { library.confirmDelete(item); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    await act(async () => { library.confirmDelete(item); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    expect(api.deleteAttachment).toHaveBeenCalledTimes(2);
    await act(async () => { found("no_internet"); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    expect(mockFeedback.error).not.toHaveBeenCalled();
  });

  // Review of #3145: the item was looked for in the visible list, so a filter or search
  // changed during the check hid the failure of a file that was never deleted.
  it("still words a failed delete after the filter changed during the check", async () => {
    let found!: (status: "no_internet") => void;
    unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
    jest.mocked(api.deleteAttachment).mockRejectedValueOnce(new TypeError("Network request failed"));
    await render(<Probe />);
    await act(async () => { library.confirmDelete(item); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    await act(async () => { showOnly([]); });
    await act(async () => { found("no_internet"); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    expect(mockFeedback.error).toHaveBeenCalledTimes(1);
  });

  it("drops a failed share's toast once a later share began", async () => {
    let found!: (status: "no_internet") => void;
    unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
    jest.mocked(shareChatAttachment).mockRejectedValueOnce(new TypeError("Network request failed")).mockResolvedValueOnce(undefined as never);
    await render(<Probe />);
    await act(async () => { await library.shareFile(item); });
    await act(async () => { await library.shareFile(item); });
    expect(shareChatAttachment).toHaveBeenCalledTimes(2);
    await act(async () => { found("no_internet"); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    expect(mockFeedback.error).not.toHaveBeenCalled();
  });

  it("drops a failed share's toast once the file's viewer closed", async () => {
    let found!: (status: "no_internet") => void;
    unregister = registerConnectionCheck(() => new Promise((resolve) => { found = resolve; }));
    jest.mocked(shareChatAttachment).mockRejectedValueOnce(new TypeError("Network request failed"));
    await render(<Probe />);
    await act(async () => { library.setFileItem(item); });
    await act(async () => { await library.shareFile(item); });
    await act(async () => { library.setFileItem(null); });
    await act(async () => { found("no_internet"); for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
    expect(mockFeedback.error).not.toHaveBeenCalled();
  });

  // Review of #3145: a second Share tapped while the first downloaded was refused at once,
  // yet counted as the latest attempt, so the first's failure then showed nothing.
  it("still words a share's failure after a second Share was refused while it downloaded", async () => {
    let fail!: (error: Error) => void;
    jest.mocked(shareChatAttachment).mockImplementationOnce(() => new Promise((_resolve, reject) => { fail = reject; }));
    await render(<Probe />);
    let first!: Promise<void>;
    await act(async () => { first = library.shareFile(item); await Promise.resolve(); });
    await act(async () => { await library.shareFile({ ...item, id: "two" }); });
    expect(shareChatAttachment).toHaveBeenCalledTimes(1);
    mockFeedback.error.mockClear();
    await act(async () => { fail(new Error("Could not open this attachment.")); await first; });
    expect(mockFeedback.error).toHaveBeenCalledTimes(1);
  });
});

it("stops a tile's spinner once its share sheet opens, with the sheet still up", async () => {
  let opens: (() => void) | undefined;
  let close: () => void = () => {};
  jest.mocked(shareChatAttachment).mockImplementationOnce(({ onSheet }) => {
    opens = onSheet;
    return new Promise<void>((resolve) => { close = resolve; });
  });
  await render(<Probe />);
  let shared: Promise<void> | undefined;
  await act(async () => { shared = library.shareFile(item); await Promise.resolve(); });
  expect(library.busyItemId).toBe(item.id);
  await act(async () => opens?.());
  expect(library.busyItemId).toBeNull();
  await act(async () => { close(); await shared; });
});

it("frees a tile whose file never arrives once the share guard gives up on it", async () => {
  jest.mocked(shareChatAttachment).mockImplementationOnce(() => new Promise(() => {}));
  await render(<Probe />);
  jest.useFakeTimers();
  const warn = jest.spyOn(console, "warn").mockImplementation(() => {});
  try {
    let shared: Promise<void> | undefined;
    await act(async () => { shared = library.shareFile(item); await Promise.resolve(); });
    expect(library.busyItemId).toBe(item.id);
    await act(async () => { jest.advanceTimersByTime(180_000); await shared; });
    expect(library.busyItemId).toBeNull();
  } finally {
    jest.useRealTimers();
    warn.mockRestore();
  }
});

it("keeps a tile spinning for its attach when an older share of the same item ends", async () => {
  let close: () => void = () => {};
  jest.mocked(shareChatAttachment).mockImplementationOnce(({ onSheet }) => {
    onSheet?.();
    return new Promise<void>((resolve) => { close = resolve; });
  });
  jest.mocked(pendingFromLibraryItem).mockImplementationOnce(() => new Promise(() => {}));
  await render(<Probe />);
  let shared: Promise<void> | undefined;
  await act(async () => { shared = library.shareFile(item); await Promise.resolve(); });
  expect(library.busyItemId).toBeNull();
  await act(async () => { void library.attachToComposer(item); });
  expect(library.busyItemId).toBe(item.id);
  await act(async () => { close(); await shared; });
  expect(library.busyItemId).toBe(item.id);
});
