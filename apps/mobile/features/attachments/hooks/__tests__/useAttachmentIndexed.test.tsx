import React from "react";
import { Text } from "react-native";
import { act, render, waitFor } from "@testing-library/react-native";

import { useAttachmentIndexed } from "@/features/attachments/hooks/useAttachmentIndexed";
import {
  FAILED_RECHECK_MS,
  INDEX_POLL_MAX_MS,
  LATE_FAILURES_BEFORE_PAUSE,
  LATE_POLL_DELAY_MS,
  readAttachmentIndexStatus,
  subscribeAttachmentIndexStatus,
  clearAttachmentTracking,
  trackedAttachmentCountForTest,
} from "@/features/attachments/model/attachmentIndexStatus";
import { ApiRequestError } from "@/lib/api/errorBody";

let mockToken = "token";
jest.mock("@/contexts/AuthContext", () => ({
  useAuthToken: () => mockToken,
}));

const mockWrite = jest.fn();
const mockFiles = new Map<string, string>();
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  getInfoAsync: async (path: string) => ({ exists: mockFiles.has(path) }),
  readAsStringAsync: async (path: string) => mockFiles.get(path) ?? "",
  writeAsStringAsync: async (path: string, contents: string) => {
    mockWrite();
    mockFiles.set(path, contents);
  },
  deleteAsync: async (path: string) => {
    mockFiles.delete(path);
  },
}));

/** An access token for `account` (only its `sub` is read, to pick the account's file). */
function tokenFor(account: string): string {
  return `h.${btoa(JSON.stringify({ sub: account }))}.s`;
}

/** One file's status, as each case's server answers it (a 404: the file is gone). */
const mockFileStatus = jest.fn();
/** The status reads sent: many files in one (`GET /attachments/status`). */
const mockGetStatuses = jest.fn();

jest.mock("@/lib/api", () => ({
  api: {
    getAttachmentStatuses: (token: string, ids: string[]) => mockGetStatuses(token, ids),
  },
}));

/** The status read answers each file as the case's per-file answer says; a gone file is left out. */
async function statusesFromFiles(token: string, ids: string[]) {
  const { isGone } = jest.requireActual("@/lib/api/gone") as typeof import("@/lib/api/gone");
  const rows = await Promise.all(ids.map(async (id) => {
    try {
      return { ...(await mockFileStatus(token, id)), id };
    } catch (error) {
      if (isGone(error)) return null;
      throw error;
    }
  }));
  return { statuses: rows.filter((row) => row !== null) };
}

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));

type NetListener = (state: { isConnected: boolean | null; isInternetReachable: boolean | null }) => void;
const mockNetListeners = new Set<NetListener>();
jest.mock("@react-native-community/netinfo", () => ({
  __esModule: true,
  default: {
    addEventListener: (listener: NetListener) => {
      mockNetListeners.add(listener);
      return () => mockNetListeners.delete(listener);
    },
  },
}));

function setConnected(isConnected: boolean) {
  mockNetListeners.forEach((listener) => listener({ isConnected, isInternetReachable: isConnected }));
}

/** Past the status reads' gather window: the asks so far have gone out together. */
const GATHERED = 100;

beforeEach(() => {
  mockFileStatus.mockReset();
  mockGetStatuses.mockReset().mockImplementation(statusesFromFiles);
  clearAttachmentTracking();
  mockNetListeners.clear();
  mockFiles.clear();
  mockToken = "token";
});

let indexed = false;
let failed = false;
let fileName: string | null | undefined;
let latest: ReturnType<typeof useAttachmentIndexed> | null = null;

function Probe({ attachmentId, messageId }: { attachmentId?: string; messageId?: string }) {
  const result = useAttachmentIndexed(attachmentId, messageId);
  React.useLayoutEffect(() => {
    indexed = result.indexed;
    failed = result.failed;
    fileName = result.fileName;
    latest = result;
  }, [result]);
  return <Text>{result.failed ? "failed" : result.indexed ? "ready" : "indexing"}</Text>;
}

describe("useAttachmentIndexed", () => {
  beforeEach(() => {
    mockFileStatus.mockReset();
    indexed = false;
    failed = false;
  });

  it("is indexed when there is no attachment id", async () => {
    await act(async () => {
      render(<Probe />);
    });
    expect(indexed).toBe(true);
    expect(failed).toBe(false);
    expect(mockFileStatus).not.toHaveBeenCalled();
  });

  it("stays unindexed while the url payload says indexed false", async () => {
    mockFileStatus.mockResolvedValue({ indexed: false });
    await act(async () => {
      render(<Probe attachmentId="att-1" />);
    });
    await waitFor(() => expect(mockFileStatus).toHaveBeenCalled());
    expect(indexed).toBe(false);
    expect(failed).toBe(false);
  });

  it("becomes indexed when the url payload says indexed true", async () => {
    mockFileStatus.mockResolvedValue({ indexed: true });
    await act(async () => {
      render(<Probe attachmentId="att-1" />);
    });
    await waitFor(() => expect(indexed).toBe(true));
    expect(failed).toBe(false);
  });

  it("an older scan can finish after the first check", async () => {
    jest.useFakeTimers();
    mockFileStatus.mockResolvedValueOnce({
      indexed: false, created_at: new Date(Date.now() - 60 * 60_000).toISOString(),
    }).mockResolvedValue({ indexed: true });
    try {
      await render(<Probe attachmentId="old-scan" />);
      await act(async () => jest.advanceTimersByTimeAsync(GATHERED));
      expect(failed).toBe(false);
      expect(indexed).toBe(false);
      await act(async () => jest.advanceTimersByTimeAsync(3000));
      expect(indexed).toBe(true);
    } finally {
      jest.useRealTimers();
    }
  });

  it("asks again when a retained Library file is linked to a different message", async () => {
    mockFileStatus.mockResolvedValueOnce({ indexed: true }).mockResolvedValue({ state: "failed", indexed: false });
    const view = await render(<Probe attachmentId="retained" messageId="first" />);
    await waitFor(() => expect(indexed).toBe(true));
    await view.rerender(<Probe attachmentId="retained" messageId="second" />);
    await waitFor(() => expect(failed).toBe(true));
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
  });

  it("shows a server-confirmed failure", async () => {
    mockFileStatus.mockResolvedValue({ state: "failed", indexed: false });
    await render(<Probe attachmentId="server-failed" />);
    await waitFor(() => expect(failed).toBe(true));
  });

  it("keeps polling a just-uploaded attachment", async () => {
    jest.useFakeTimers();
    mockFileStatus.mockResolvedValue({
      indexed: false,
      created_at: new Date().toISOString(),
    });
    try {
      await act(async () => {
        render(<Probe attachmentId="fresh" />);
      });
      await act(async () => {
        await jest.advanceTimersByTimeAsync(10_000);
      });
      expect(mockFileStatus.mock.calls.length).toBeGreaterThan(1);
      expect(failed).toBe(false);
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3191: a retried job reads the file after the first run's six minutes; the server
  // answers "processing" until it says ready or failed (up to its index window).
  it("keeps asking each minute while the server still reads the file, until it is ready", async () => {
    jest.useFakeTimers();
    mockFileStatus.mockResolvedValue({ indexed: false, state: "processing" });
    try {
      await act(async () => {
        render(<Probe attachmentId="att-late" />);
      });
      await act(async () => {
        await jest.advanceTimersByTimeAsync(INDEX_POLL_MAX_MS + 1000);
      });
      const asked = mockFileStatus.mock.calls.length;
      await act(async () => {
        await jest.advanceTimersByTimeAsync(LATE_POLL_DELAY_MS - 1000);
      });
      expect(mockFileStatus.mock.calls.length).toBeLessThanOrEqual(asked + 1);
      mockFileStatus.mockResolvedValue({ indexed: true, state: "ready" });
      await act(async () => {
        await jest.advanceTimersByTimeAsync(4 * LATE_POLL_DELAY_MS);
      });
      expect(indexed).toBe(true);
      expect(failed).toBe(false);
    } finally {
      jest.useRealTimers();
    }
  });

  it("pauses after the first run's reading when its requests fail, without reporting a failure", async () => {
    jest.useFakeTimers();
    mockFileStatus.mockRejectedValue(new ApiRequestError(405, ""));
    try {
      await act(async () => {
        render(<Probe attachmentId="att-1" />);
      });
      await waitFor(() => expect(mockFileStatus).toHaveBeenCalled());
      await act(async () => {
        await jest.advanceTimersByTimeAsync(60_000);
      });
      expect(failed).toBe(false);
      await act(async () => {
        // Past the deadline, the failures in a row that pause it, each a minute apart.
        await jest.advanceTimersByTimeAsync(INDEX_POLL_MAX_MS + LATE_FAILURES_BEFORE_PAUSE * LATE_POLL_DELAY_MS);
      });
      const asked = mockFileStatus.mock.calls.length;
      await act(async () => {
        await jest.advanceTimersByTimeAsync(10 * LATE_POLL_DELAY_MS);
      });
      expect(mockFileStatus).toHaveBeenCalledTimes(asked);
      expect(indexed).toBe(false);
      expect(failed).toBe(false);
    } finally {
      jest.useRealTimers();
    }
  });
});

it("stops asking about a file the server no longer has, and never says it failed", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockRejectedValue(new ApiRequestError(404, '{"detail":"Not found"}'));
  try {
    await render(<Probe attachmentId="deleted" />);
    await waitFor(() => expect(mockFileStatus).toHaveBeenCalledTimes(1));
    await act(async () => {
      await jest.advanceTimersByTimeAsync(INDEX_POLL_MAX_MS * 2);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    expect(failed).toBe(false);
    expect(indexed).toBe(false);
    expect(readAttachmentIndexStatus("deleted").missing).toBe(true);
  } finally {
    jest.useRealTimers();
  }
});

it("keeps polling through a failure that is not a 404", async () => {
  jest.useFakeTimers();
  mockFileStatus
    .mockRejectedValueOnce(new ApiRequestError(503, ""))
    .mockResolvedValue({ indexed: true });
  try {
    await render(<Probe attachmentId="busy" />);
    await waitFor(() => expect(mockFileStatus).toHaveBeenCalledTimes(1));
    expect(indexed).toBe(false);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(5_000);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
    expect(indexed).toBe(true);
  } finally {
    jest.useRealTimers();
  }
});

// A mixed PDF the server read only in part: the chip says so, with its pages, from the row.
it("shows a partly read file with the pages the server read", async () => {
  mockFileStatus.mockResolvedValue({
    indexed: true, state: "partial", pages_read: 3, total_pages: 8, original_filename: "notes.pdf",
  });
  await render(<Probe attachmentId="mixed" />);
  await waitFor(() => expect(latest?.partial).toBe(true));
  expect(latest).toMatchObject({ indexed: true, failed: false, pagesRead: 3, totalPages: 8, fileName: "notes.pdf" });
});

// A status read that failed says nothing about the file: still being checked, never failed.
it("says it is still checking when the status request fails, then shows the answer", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockRejectedValueOnce(new Error("Network request failed")).mockResolvedValue({ indexed: true });
  try {
    await render(<Probe attachmentId="flaky" />);
    await act(async () => jest.advanceTimersByTimeAsync(GATHERED));
    expect(latest).toMatchObject({ indexed: false, failed: false, checking: true });
    await act(async () => jest.advanceTimersByTimeAsync(5_000));
    expect(latest).toMatchObject({ indexed: true, failed: false });
    expect(latest?.checking).toBeFalsy();
  } finally {
    jest.useRealTimers();
  }
});

it("does not report the next attachment ready while its status request is pending", async () => {
  mockFileStatus.mockResolvedValueOnce({ indexed: true });
  const view = await render(<Probe attachmentId="ready" />);
  await waitFor(() => expect(indexed).toBe(true));
  mockFileStatus.mockReturnValueOnce(new Promise(() => {}));
  await view.rerender(<Probe attachmentId="pending" />);
  expect(indexed).toBe(false);
  expect(failed).toBe(false);
});

it("shares one poller between rows showing the same attachment and remembers a settled answer", async () => {
  mockFileStatus.mockResolvedValue({ indexed: true });
  const view = await render(
    <>
      <Probe attachmentId="shared" />
      <Probe attachmentId="shared" />
    </>,
  );
  await waitFor(() => expect(indexed).toBe(true));
  expect(mockFileStatus).toHaveBeenCalledTimes(1);
  // A FlashList remount reads the remembered answer instead of asking again.
  await view.unmount();
  await render(<Probe attachmentId="shared" />);
  expect(indexed).toBe(true);
  expect(mockFileStatus).toHaveBeenCalledTimes(1);
});

// Network audit 2026-12-05: a chat page with three documents sent three reads, each presigning
// a download link the phone threw away.
it("reads every file a page shows in one status request", async () => {
  mockFileStatus.mockResolvedValue({ indexed: true });
  await render(
    <>
      <Probe attachmentId="a" />
      <Probe attachmentId="b" />
      <Probe attachmentId="c" />
    </>,
  );
  await waitFor(() => expect(indexed).toBe(true));
  expect(mockGetStatuses).toHaveBeenCalledTimes(1);
  expect(mockGetStatuses).toHaveBeenCalledWith("token", ["a", "b", "c"]);
});

// Review of #2853: on React Native each timer is its own task, so the later polls, each on its
// own timer, sent one read per file. Node's real timers run so too (microtasks drain after each
// one; Jest's fake timers run every due timer first), so this waits out the first poll (2 s).
it("reads files still indexing together on every later poll too", async () => {
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  await render(
    <>
      <Probe attachmentId="a" />
      <Probe attachmentId="b" />
      <Probe attachmentId="c" />
    </>,
  );
  await waitFor(() => expect(mockGetStatuses).toHaveBeenCalledTimes(2), { timeout: 4_000 });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, GATHERED));
  });
  expect(mockGetStatuses.mock.calls.map(([, sent]) => sent)).toEqual([["a", "b", "c"], ["a", "b", "c"]]);
}, 10_000);

it("splits a page of more files than one read names, and finds a file under its lower-case id", async () => {
  const { STATUS_BATCH_MAX } = jest.requireActual("@/features/attachments/model/attachmentStatusBatch") as {
    STATUS_BATCH_MAX: number;
  };
  // The server answers each file under its lower-case id: still indexing, just sent, named. A
  // missed lookup reads as gone (ready, no name), so the name proves the row was found.
  mockGetStatuses.mockImplementation(async (_token: string, ids: string[]) => ({
    statuses: ids.map((id) => ({
      id: id.toLowerCase(),
      indexed: false,
      created_at: new Date().toISOString(),
      original_filename: `${id}.pdf`, // the id as sent: lower-case
    })),
  }));
  const ids = Array.from({ length: STATUS_BATCH_MAX + 1 }, (_, n) => `F-${n}`);
  await render(<>{ids.map((id) => <Probe key={id} attachmentId={id} />)}</>);
  await waitFor(() => expect(mockGetStatuses).toHaveBeenCalledTimes(2));
  expect(mockGetStatuses.mock.calls.map(([, sent]) => sent.length)).toEqual([STATUS_BATCH_MAX, 1]);
  await waitFor(() => expect(fileName).toBe(`f-${STATUS_BATCH_MAX}.pdf`));
  expect(indexed).toBe(false);
  expect(failed).toBe(false);
});

it("names the file from the server, before it is indexed and after", async () => {
  // A reopened message links only the file; without this its card said "document.pdf".
  jest.useFakeTimers();
  fileName = undefined;
  mockFileStatus.mockResolvedValue({
    indexed: false,
    created_at: new Date().toISOString(),
    original_filename: "lease-notes.pdf",
  });
  try {
    await act(async () => {
      render(<Probe attachmentId="named" />);
    });
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(fileName).toBe("lease-notes.pdf");
    expect(indexed).toBe(false);
    mockFileStatus.mockResolvedValue({ indexed: true });
    await act(async () => {
      await jest.advanceTimersByTimeAsync(60_000);
    });
    expect(indexed).toBe(true);
    expect(fileName).toBe("lease-notes.pdf");
  } finally {
    jest.useRealTimers();
  }
});

it("backs off between polls", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    await act(async () => {
      render(<Probe attachmentId="slow" />);
    });
    await act(async () => {
      await jest.advanceTimersByTimeAsync(60_000);
    });
    // A fixed 2 s poll would ask 31 times in a minute.
    expect(mockFileStatus.mock.calls.length).toBeLessThan(12);
  } finally {
    jest.useRealTimers();
  }
});

it("pauses while offline and resumes on reconnect", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    await act(async () => {
      render(<Probe attachmentId="offline" />);
    });
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    await act(async () => {
      setConnected(false);
      await jest.advanceTimersByTimeAsync(60_000);
    });
    const whileOffline = mockFileStatus.mock.calls.length;
    await act(async () => {
      await jest.advanceTimersByTimeAsync(60_000);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(whileOffline);
    mockFileStatus.mockResolvedValue({ indexed: true });
    await act(async () => {
      setConnected(true);
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(whileOffline + 1);
    expect(indexed).toBe(true);
  } finally {
    jest.useRealTimers();
  }
});

// Review of #3166: offline from its mount, a file never asks the server; with nothing to keep
// (no deadline, no backoff, no settled answer) its row's unmount lets it go, as before.
it("lets go of a file that never asked the server, offline, when its row leaves", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    const online = subscribeAttachmentIndexStatus("asked", tokenFor("owner"), () => {});
    await act(async () => { await jest.advanceTimersByTimeAsync(GATHERED); });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    await act(async () => { setConnected(false); });
    const stop = subscribeAttachmentIndexStatus("offline-row", tokenFor("owner"), () => {});
    await act(async () => { await jest.advanceTimersByTimeAsync(GATHERED); });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    expect(trackedAttachmentCountForTest()).toBe(2);
    stop();
    expect(trackedAttachmentCountForTest()).toBe(1);
    online();
    // The file that asked keeps its deadline and backoff for a remount.
    expect(trackedAttachmentCountForTest()).toBe(1);
  } finally {
    clearAttachmentTracking();
    jest.useRealTimers();
  }
});

// Review of #3166: the row left while the first poll read the settled file, which had no answer:
// nothing was asked and nothing is kept, so the file goes rather than waiting for sign-out.
it("lets go of a file whose row left while the settled file was read and had no answer", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    const stop = subscribeAttachmentIndexStatus("left-at-once", tokenFor("owner"), () => {});
    stop();
    expect(trackedAttachmentCountForTest()).toBe(1);
    await act(async () => { await jest.advanceTimersByTimeAsync(GATHERED); });
    expect(mockFileStatus).not.toHaveBeenCalled();
    expect(trackedAttachmentCountForTest()).toBe(0);
  } finally {
    clearAttachmentTracking();
    jest.useRealTimers();
  }
});

it("stops polling when no row shows the attachment", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    const view = await render(<Probe attachmentId="gone" />);
    await view.unmount();
    await act(async () => {
      await jest.advanceTimersByTimeAsync(60_000);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
  } finally {
    jest.useRealTimers();
  }
});

// Perf audit 2026-12-20: a row recycled or a chat opened again started a fresh six-minute
// deadline and a fresh 2 s backoff, so a file that never indexed was asked about without end.
it("keeps a waiting file's deadline and backoff when its row remounts", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    const first = await render(<Probe attachmentId="remount" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    await first.unmount();
    await act(async () => {
      await jest.advanceTimersByTimeAsync(INDEX_POLL_MAX_MS);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    await render(<Probe attachmentId="remount" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    // One more ask, past the first one's deadline: no failure is invented, and the next ask
    // comes at the late pace, a minute on, not after a fresh 2 s backoff.
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
    expect(failed).toBe(false);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(LATE_POLL_DELAY_MS - 1_000);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(1_000 + GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(3);
  } finally {
    jest.useRealTimers();
  }
});

// Review of #3166: back after the deadline, the one ask threw (a timeout, a 5xx). A thrown
// request is no answer, so the file is not failed for the session: it is asked again.
it("asks again after a remount past the deadline whose one ask threw, instead of failing", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    const first = await render(<Probe attachmentId="flaky" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    await first.unmount();
    await act(async () => {
      await jest.advanceTimersByTimeAsync(INDEX_POLL_MAX_MS);
    });
    mockFileStatus.mockRejectedValueOnce(new ApiRequestError(503, "")).mockResolvedValue({ indexed: true });
    await render(<Probe attachmentId="flaky" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
    expect(failed).toBe(false);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(LATE_POLL_DELAY_MS + GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(3);
    expect(indexed).toBe(true);
  } finally {
    jest.useRealTimers();
  }
});

// Review of #3191: a status read past its own 30 s deadline rejects with an AbortError. Nothing
// else cancels one, so it is a failed read: "Checking file…", then the pause, never a silent
// ask each minute for good.
it("counts a status read that timed out as a failed read, and pauses past the deadline", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockRejectedValue(Object.assign(new Error("Aborted"), { name: "AbortError" }));
  try {
    await render(<Probe attachmentId="slow" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(latest).toMatchObject({ indexed: false, failed: false, checking: true });
    await act(async () => {
      await jest.advanceTimersByTimeAsync(INDEX_POLL_MAX_MS + LATE_FAILURES_BEFORE_PAUSE * LATE_POLL_DELAY_MS);
    });
    const asked = mockFileStatus.mock.calls.length;
    await act(async () => {
      await jest.advanceTimersByTimeAsync(10 * LATE_POLL_DELAY_MS);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(asked);
    expect(failed).toBe(false);
  } finally {
    jest.useRealTimers();
  }
});

// Review of #3191: an API restarting for a deploy fails two reads past the deadline; the poller
// asks on at the late pace and still sees the retried job's answer, not paused for good.
it("outlasts two failed reads past the deadline and still sees the server's answer", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, state: "processing" });
  try {
    await render(<Probe attachmentId="deploy" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(INDEX_POLL_MAX_MS + LATE_POLL_DELAY_MS);
    });
    mockFileStatus
      .mockRejectedValueOnce(new ApiRequestError(502, ""))
      .mockRejectedValueOnce(new ApiRequestError(502, ""))
      .mockResolvedValue({ indexed: true, state: "ready" });
    await act(async () => {
      await jest.advanceTimersByTimeAsync(4 * LATE_POLL_DELAY_MS);
    });
    expect(indexed).toBe(true);
  } finally {
    jest.useRealTimers();
  }
});

// Review of #3166, round 6: the backoff a waiting file grew is kept across a remount too, not
// just its deadline: the remount asks at once, then waits the grown delay, not the first 2 s.
it("keeps a waiting file's backoff when its row remounts", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, created_at: new Date().toISOString() });
  try {
    const first = await render(<Probe attachmentId="backoff" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    await first.unmount();
    await render(<Probe attachmentId="backoff" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
    // The first poll's 2 s wait grew to 3 s: nothing at 2.5 s, the next ask by 3 s.
    await act(async () => {
      await jest.advanceTimersByTimeAsync(2_500);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(500 + GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(3);
  } finally {
    jest.useRealTimers();
  }
});

// Review of #3166, round 6: a row gone while its first poll was out left the answer, once
// kept in the settled file, in memory until sign-out; it goes as soon as it is kept.
it("lets go of a file whose row left during its first poll once the answer is kept", async () => {
  jest.useFakeTimers();
  try {
    let answer!: (row: { indexed: boolean }) => void;
    mockFileStatus.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    const stop = subscribeAttachmentIndexStatus("left-early", tokenFor("owner"), () => {});
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    stop();
    await act(async () => {
      answer({ indexed: true });
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(readAttachmentIndexStatus("left-early").indexed).toBe(false);
    // A later row reads it from the settled file, asking nothing.
    const again = subscribeAttachmentIndexStatus("left-early", tokenFor("owner"), () => {});
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(readAttachmentIndexStatus("left-early").indexed).toBe(true);
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    again();
  } finally {
    clearAttachmentTracking();
    jest.useRealTimers();
  }
});

// Review of #3166, round 3: a failure is not in the settled file; it went with its row, and a
// remount asked again.
it("keeps a file the server failed failed when its row remounts, asking nothing more", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, state: "failed" });
  try {
    const first = await render(<Probe attachmentId="server-failed" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(failed).toBe(true);
    const asked = mockFileStatus.mock.calls.length;
    await first.unmount();
    await render(<Probe attachmentId="server-failed" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(60_000);
    });
    expect(failed).toBe(true);
    expect(mockFileStatus).toHaveBeenCalledTimes(asked);
  } finally {
    jest.useRealTimers();
  }
});

// Review of #3191: the server's hourly pass replays a failed index run, and a file it then read
// said "Couldn't read this file" for the rest of the session.
it("asks again about a failed file shown again an hour on, and shows a replay's answer", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValue({ indexed: false, state: "failed" });
  try {
    const first = await render(<Probe attachmentId="replayed" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED);
    });
    expect(failed).toBe(true);
    await first.unmount();
    await act(async () => {
      await jest.advanceTimersByTimeAsync(FAILED_RECHECK_MS);
    });
    mockFileStatus.mockResolvedValue({ indexed: true, state: "ready" });
    await render(<Probe attachmentId="replayed" />);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(GATHERED + 2_000);
    });
    expect(failed).toBe(false);
    expect(indexed).toBe(true);
  } finally {
    jest.useRealTimers();
  }
});

it("keeps a confirmed failure visible when the hourly recheck loses its connection", async () => {
  jest.useFakeTimers();
  mockFileStatus.mockResolvedValueOnce({ indexed: false, state: "failed" });
  try {
    const first = await render(<Probe attachmentId="failed-recheck" />);
    await act(async () => jest.advanceTimersByTimeAsync(GATHERED));
    expect(failed).toBe(true);
    await first.unmount();
    await jest.advanceTimersByTimeAsync(FAILED_RECHECK_MS);
    mockFileStatus.mockRejectedValueOnce(new Error("503")).mockResolvedValue({ indexed: true });
    await render(<Probe attachmentId="failed-recheck" />);
    await act(async () => jest.advanceTimersByTimeAsync(GATHERED));
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
    expect(failed).toBe(true);
    await act(async () => jest.advanceTimersByTimeAsync(3_000));
    expect(indexed).toBe(true);
  } finally {
    jest.useRealTimers();
  }
});

it.each(["failed", "partial"])("a reconnect for another row leaves a %s file settled", async (state) => {
  jest.useFakeTimers();
  mockFileStatus.mockImplementation(async (_token, id) =>
    id === "finished" ? { indexed: false, state } : { indexed: false });
  try {
    const show = () => subscribeAttachmentIndexStatus("finished", mockToken, jest.fn());
    const stop = show();
    const pending = subscribeAttachmentIndexStatus("pending", mockToken, jest.fn());
    await jest.advanceTimersByTimeAsync(GATHERED);
    const settled = readAttachmentIndexStatus("finished");
    expect(settled.failed || settled.partial).toBe(true);
    setConnected(false);
    setConnected(true);
    stop();
    const again = show();
    expect(readAttachmentIndexStatus("finished")).toEqual(settled);
    await jest.advanceTimersByTimeAsync(GATHERED);
    expect(mockFileStatus.mock.calls.filter(([, id]) => id === "finished")).toHaveLength(1);
    again();
    pending();
  } finally {
    jest.useRealTimers();
  }
});

describe("settled statuses across app runs", () => {
  async function showInNewRun(attachmentId: string) {
    // A new run: nothing in memory, the cache directory as the last run left it.
    clearAttachmentTracking();
    fileName = undefined;
    indexed = false;
    const view = await render(<Probe attachmentId={attachmentId} />);
    await act(async () => {});
    return view;
  }

  it("shows a file the server settled in an earlier run without asking again", async () => {
    mockToken = tokenFor("user-a");
    mockFileStatus.mockResolvedValue({ indexed: true, original_filename: "lease.pdf" });
    const first = await showInNewRun("old-file");
    await waitFor(() => expect(fileName).toBe("lease.pdf"));
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
    await first.unmount();

    await showInNewRun("old-file");
    expect(indexed).toBe(true);
    expect(fileName).toBe("lease.pdf");
    // One request the first run, none after (it used to be one per file per launch).
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
  });

  it("never reads another account's statuses", async () => {
    mockToken = tokenFor("user-a");
    mockFileStatus.mockResolvedValue({ indexed: true, original_filename: "a.pdf" });
    const first = await showInNewRun("file");
    await waitFor(() => expect(fileName).toBe("a.pdf"));
    await first.unmount();

    mockToken = tokenFor("user-b");
    mockFileStatus.mockResolvedValue({ indexed: true, original_filename: "b.pdf" });
    await showInNewRun("file");
    await waitFor(() => expect(fileName).toBe("b.pdf"));
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
  });

  it("rechecks missing files when reopened", async () => {
    mockToken = tokenFor("user-a");
    mockFileStatus.mockRejectedValueOnce(new ApiRequestError(404, "")).mockResolvedValue({ indexed: true });
    const first = await showInNewRun("deleted");
    await waitFor(() => expect(readAttachmentIndexStatus("deleted").missing).toBe(true));
    await first.unmount();
    await showInNewRun("deleted");
    await waitFor(() => expect(indexed).toBe(true));
    expect(mockFileStatus).toHaveBeenCalledTimes(2);
  });

  // Review of #3166, round 6: the same for a row gone while the settled file was being read.
  it("lets go of a file whose row left while its settled status was read", async () => {
    mockToken = tokenFor("user-a");
    mockFileStatus.mockResolvedValue({ indexed: true });
    const first = await showInNewRun("read-late");
    await waitFor(() => expect(indexed).toBe(true));
    await first.unmount();

    clearAttachmentTracking();
    const stop = subscribeAttachmentIndexStatus("read-late", tokenFor("user-a"), () => {});
    stop();
    await act(async () => {});
    await waitFor(() => expect(mockFiles.size).toBe(1));
    expect(readAttachmentIndexStatus("read-late").indexed).toBe(false);
    expect(mockFileStatus).toHaveBeenCalledTimes(1);
  });

  it("keeps only the server's final word, not a file still indexing", async () => {
    mockToken = tokenFor("user-a");
    mockFileStatus.mockReturnValue(new Promise(() => {}));
    mockFileStatus.mockResolvedValueOnce({ indexed: false, created_at: new Date().toISOString() });
    const first = await showInNewRun("fresh");
    await waitFor(() => expect(mockFileStatus).toHaveBeenCalledTimes(1));
    await first.unmount();

    await showInNewRun("fresh");
    expect(indexed).toBe(false);
    await waitFor(() => expect(mockFileStatus).toHaveBeenCalledTimes(2));
  });
});

it("writes once per batch, releases unused pollers and bounds settled statuses", async () => {
  jest.useFakeTimers();
  try {
    mockWrite.mockClear();
    mockFileStatus.mockResolvedValue({ indexed: true });
    const subscribe = (id: string) => subscribeAttachmentIndexStatus(id, tokenFor("owner"), () => {});
    for (let i = 0; i < 30; i++) {
      const leave = Array.from({ length: 20 }, (_, j) => subscribe("doc-" + (20 * i + j)));
      await jest.advanceTimersByTimeAsync(GATHERED);
      const first = "doc-" + i * 20;
      expect(readAttachmentIndexStatus(first).indexed).toBe(true);
      leave.forEach((stop) => stop());
      expect(readAttachmentIndexStatus(first).indexed).toBe(false);
      expect(mockWrite).toHaveBeenCalledTimes(i + 1);
    }
    expect(mockGetStatuses).toHaveBeenCalledTimes(30);
    expect(mockNetListeners.size).toBe(0);
    const stored = JSON.parse([...mockFiles.values()][0]);
    expect(Object.keys(stored.statuses)).toHaveLength(500);
    const recent = subscribe("doc-599");
    const evicted = subscribe("doc-0");
    await jest.advanceTimersByTimeAsync(GATHERED);
    expect(mockGetStatuses).toHaveBeenLastCalledWith(tokenFor("owner"), ["doc-0"]);
    recent();
    evicted();
  } finally {
    clearAttachmentTracking();
    jest.useRealTimers();
  }
});
