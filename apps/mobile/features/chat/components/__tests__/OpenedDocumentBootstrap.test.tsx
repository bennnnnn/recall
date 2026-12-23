import { act, render } from "@testing-library/react-native";

import { watchAndroidOpenedDocuments } from "@/features/attachments/model/androidOpenedDocuments";
import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import { discardLocalCopy } from "@/features/attachments/model/localAttachmentFile";
import {
  claimOpenedDocument,
  receiveOpenedDocument,
  setOpenedDocumentSignIn,
} from "@/features/attachments/model/openedDocument";
import { copyOpenedDocument } from "@/features/attachments/model/openedDocumentCopy";
import {
  resetComposerAttachmentQueueForTest,
  takeQueuedComposerAttachment,
} from "@/features/attachments/model/pendingComposerAttachment";
import { OpenedDocumentBootstrap } from "@/features/chat/components/OpenedDocumentBootstrap";
import { NavigationActionsProvider, useNavigationActions } from "@/contexts/NavigationActions";
import { closeDrawer, startNewChatGlobal } from "@/features/chat/drawer/drawer";

/** iOS's Inbox copy of a PDF opened in Recall from Files. */
const OPENED = "file:///var/mobile/Containers/Data/Application/APP/Documents/Inbox/Lease.pdf";
const PDF: PendingAttachment = {
  localUri: "file:///cache/OpenedFiles/opened-1.pdf",
  contentType: "application/pdf",
  fileName: "Lease.pdf",
  kind: "file",
};

let mockSession = { generation: 1, signedIn: true };
let mockAuth: { token: string | null; profileValidated: boolean } = { token: "token-a", profileValidated: true };
let mockOffline = false;
let mockPathname = "/";
let mockParams: { chatId?: string } = {};
const mockDismissTo = jest.fn();
const mockError = jest.fn();
const mockStopWatching = jest.fn();

jest.mock("expo-file-system", () => ({
  Paths: { document: { uri: "file:///var/mobile/Containers/Data/Application/APP/Documents/" } },
  File: class {
    readonly exists = true;
    delete() {}
  },
  // The launch sweep finds no Inbox left behind.
  Directory: class {
    readonly exists = false;
    list() {
      return [];
    }
  },
}));
jest.mock("expo-router", () => ({
  useRouter: () => ({ dismissTo: mockDismissTo }),
  usePathname: () => mockPathname,
  useGlobalSearchParams: () => mockParams,
}));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockSession.generation,
  hasSessionToken: () => mockSession.signedIn,
}));
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => mockAuth }));
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => ({ isOffline: mockOffline, status: "online" }) }));
jest.mock("@/contexts/ActionFeedbackContext", () => ({ useActionFeedbackOptional: () => ({ error: mockError }) }));
jest.mock("@/features/attachments/model/androidOpenedDocuments", () => ({
  watchAndroidOpenedDocuments: jest.fn(() => mockStopWatching),
}));
jest.mock("@/features/attachments/model/openedDocumentCopy", () => ({ copyOpenedDocument: jest.fn() }));
jest.mock("@/features/attachments/model/localAttachmentFile", () => ({ discardLocalCopy: jest.fn() }));
jest.mock("@/features/chat/drawer/drawer", () => ({ closeDrawer: jest.fn(), startNewChatGlobal: jest.fn() }));

const copy = jest.mocked(copyOpenedDocument);

/** Lets the claim's copy settle and the component's effects run. */
async function settle(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

async function open(uri = OPENED): Promise<void> {
  await act(async () => receiveOpenedDocument(uri));
  await settle();
}

function signIn(generation: number, profileValidated = true) {
  mockSession = { generation, signedIn: true };
  mockAuth = { token: `token-${generation}`, profileValidated };
}

beforeEach(() => {
  jest.clearAllMocks();
  resetComposerAttachmentQueueForTest();
  signIn(1);
  mockOffline = false;
  mockPathname = "/";
  mockParams = {};
  copy.mockResolvedValue(PDF);
});

afterEach(async () => {
  // Whatever a case left held goes, so the next starts with nothing.
  signIn(mockSession.generation);
  setOpenedDocumentSignIn(true);
  await claimOpenedDocument();
});

it("holds a file opened while signed out through sign-in, then puts it in New chat's composer", async () => {
  mockSession = { generation: 1, signedIn: false };
  mockAuth = { token: null, profileValidated: false };
  mockPathname = "/login";
  const screen = await render(<OpenedDocumentBootstrap />);
  await open();
  expect(copy).not.toHaveBeenCalled();
  expect(takeQueuedComposerAttachment("new")).toBeNull();

  signIn(2);
  await screen.rerender(<OpenedDocumentBootstrap />);
  await settle();

  expect(copy).toHaveBeenCalledWith(OPENED, {});
  expect(takeQueuedComposerAttachment("new")).toBe(PDF);
  // The sign-in flow ends on New chat by itself: nothing is pushed over it.
  expect(mockDismissTo).not.toHaveBeenCalled();
  expect(startNewChatGlobal).not.toHaveBeenCalled();
});

it("on another chat, starts New chat with the file in its composer", async () => {
  mockParams = { chatId: "chat-1" };
  await render(<OpenedDocumentBootstrap />);
  await open();

  expect(takeQueuedComposerAttachment("chat-1")).toBeNull();
  expect(takeQueuedComposerAttachment("new")).toBe(PDF);
  expect(closeDrawer).toHaveBeenCalled();
  expect(startNewChatGlobal).toHaveBeenCalledTimes(1);
});

// Review of #3163: a claimed file moves the app, so the automatic plans sheet stays off its screen.
it("tells the app a file is moving it", async () => {
  let actions!: ReturnType<typeof useNavigationActions>;
  function Probe() {
    actions = useNavigationActions();
    return null;
  }
  await render(
    <NavigationActionsProvider path="/">
      <Probe />
      <OpenedDocumentBootstrap />
    </NavigationActionsProvider>,
  );
  expect(actions.pending()).toBe(false);
  await open();
  expect(takeQueuedComposerAttachment("new")).toBe(PDF);
  expect(actions.pending()).toBe(true);
});

// A copy (or a sign-in wait) longer than the arrival mark lasts: New chat opens for the file after
// it, and is marked again as the file's move (review of #3163).
it("marks the move again when a slow copy lands", async () => {
  let actions!: ReturnType<typeof useNavigationActions>;
  function Probe() {
    actions = useNavigationActions();
    return null;
  }
  let copied!: (document: typeof PDF) => void;
  copy.mockReturnValue(new Promise((resolve) => { copied = resolve; }));
  const now = jest.spyOn(Date, "now").mockReturnValue(10_000);
  try {
    await render(
      <NavigationActionsProvider path="/">
        <Probe />
        <OpenedDocumentBootstrap />
      </NavigationActionsProvider>,
    );
    await open();
    now.mockReturnValue(20_000);
    expect(actions.pending()).toBe(false);
    await act(async () => { copied(PDF); });
    await settle();
    expect(takeQueuedComposerAttachment("new")).toBe(PDF);
    expect(actions.pending()).toBe(true);
  } finally {
    now.mockRestore();
  }
});

// A large file's copy took long enough for the day's plans offer to open over New chat: the move is
// marked as the file arrives, before it is taken (review of #3163).
it("marks the move as a file arrives, before it is taken", async () => {
  mockAuth = { token: null, profileValidated: false };
  let actions!: ReturnType<typeof useNavigationActions>;
  function Probe() {
    actions = useNavigationActions();
    return null;
  }
  await render(
    <NavigationActionsProvider path="/">
      <Probe />
      <OpenedDocumentBootstrap />
    </NavigationActionsProvider>,
  );
  expect(actions.externalSince(0)).toBe(false);
  await open();
  expect(takeQueuedComposerAttachment("new")).toBeNull();
  expect(actions.externalSince(0)).toBe(true);
});

// An iOS cold start hands the file over while the app routes, before this mounts: its claim's copy
// was the only mark, and the plans offer opened meanwhile (review of #3163).
it("marks the move for a file that arrived before it mounted", async () => {
  copy.mockReturnValue(new Promise(() => {}));
  receiveOpenedDocument(OPENED);
  let actions!: ReturnType<typeof useNavigationActions>;
  function Probe() {
    actions = useNavigationActions();
    return null;
  }
  await render(
    <NavigationActionsProvider path="/">
      <Probe />
      <OpenedDocumentBootstrap />
    </NavigationActionsProvider>,
  );
  expect(actions.externalSince(0)).toBe(true);
});

it("on New chat, only fills the composer", async () => {
  await render(<OpenedDocumentBootstrap />);
  await open();
  expect(takeQueuedComposerAttachment("new")).toBe(PDF);
  expect(startNewChatGlobal).not.toHaveBeenCalled();
  expect(mockDismissTo).not.toHaveBeenCalled();
});

it("from another screen, goes back to the chat, whose open chat gives way to New chat", async () => {
  mockPathname = "/settings/profile";
  const screen = await render(<OpenedDocumentBootstrap />);
  await open();
  expect(mockDismissTo).toHaveBeenCalledWith("/");
  expect(startNewChatGlobal).not.toHaveBeenCalled();

  mockPathname = "/";
  mockParams = { chatId: "chat-1" };
  await screen.rerender(<OpenedDocumentBootstrap />);
  expect(startNewChatGlobal).toHaveBeenCalledTimes(1);

  // Only the return it caused: a later visit to that chat stays on it.
  mockPathname = "/settings";
  await screen.rerender(<OpenedDocumentBootstrap />);
  mockPathname = "/";
  await screen.rerender(<OpenedDocumentBootstrap />);
  expect(startNewChatGlobal).toHaveBeenCalledTimes(1);
});

it("waits for the API to confirm a saved sign-in before taking a file that came before it", async () => {
  mockSession = { generation: 0, signedIn: false };
  mockAuth = { token: null, profileValidated: false };
  const screen = await render(<OpenedDocumentBootstrap />);
  await open();

  // The launch read the saved sign-in; the API has not answered yet.
  signIn(0, false);
  await screen.rerender(<OpenedDocumentBootstrap />);
  await settle();
  expect(copy).not.toHaveBeenCalled();

  signIn(0, true);
  await screen.rerender(<OpenedDocumentBootstrap />);
  await settle();
  expect(takeQueuedComposerAttachment("new")).toBe(PDF);
});

it("takes it offline too, where the API cannot confirm the saved sign-in", async () => {
  mockSession = { generation: 0, signedIn: false };
  const screen = await render(<OpenedDocumentBootstrap />);
  await open();
  signIn(0, false);
  mockOffline = true;
  await screen.rerender(<OpenedDocumentBootstrap />);
  await settle();
  expect(takeQueuedComposerAttachment("new")).toBe(PDF);
});

it("never puts a file opened under one account in the next account's composer", async () => {
  const screen = await render(<OpenedDocumentBootstrap />);
  copy.mockImplementation(async () => {
    // Signed out, and another account signed in, while the file was being copied.
    signIn(3);
    return PDF;
  });
  await open();
  await screen.rerender(<OpenedDocumentBootstrap />);
  await settle();
  expect(takeQueuedComposerAttachment("new")).toBeNull();
  expect(startNewChatGlobal).not.toHaveBeenCalled();
});

it("lets a newer file replace one still waiting for New chat's composer, and deletes the older copy", async () => {
  // Consent is on screen: no composer takes the file yet.
  mockPathname = "/consent";
  const newer: PendingAttachment = { ...PDF, localUri: "file:///cache/OpenedFiles/opened-2.pdf", fileName: "Invoice.pdf" };
  await render(<OpenedDocumentBootstrap />);
  await open();
  copy.mockResolvedValue(newer);
  await open("file:///var/mobile/Containers/Data/Application/APP/Documents/Inbox/Invoice.pdf");

  expect(discardLocalCopy).toHaveBeenCalledWith(PDF.localUri);
  expect(takeQueuedComposerAttachment("new")).toBe(newer);
});

it("says why a file cannot be attached, and moves nothing", async () => {
  copy.mockRejectedValue(new AttachmentError("too_large"));
  mockParams = { chatId: "chat-1" };
  await render(<OpenedDocumentBootstrap />);
  await open();
  expect(mockError).toHaveBeenCalledWith("chat.attach_too_large");
  expect(takeQueuedComposerAttachment("new")).toBeNull();
  expect(startNewChatGlobal).not.toHaveBeenCalled();
});

it("watches Android's Open with and Share for as long as the app runs", async () => {
  const screen = await render(<OpenedDocumentBootstrap />);
  expect(watchAndroidOpenedDocuments).toHaveBeenCalledTimes(1);
  await screen.unmount();
  expect(mockStopWatching).toHaveBeenCalled();
});
