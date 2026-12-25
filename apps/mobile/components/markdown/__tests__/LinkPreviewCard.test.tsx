import type React from "react";
import { View } from "react-native";
import { act, render } from "@testing-library/react-native";

import fixture from "../../../../../docs/fixtures/error_codes.json";
import { LinkPreviewCard, PREVIEW_SETTLE_MS } from "@/components/markdown/LinkPreviewCard";
import { LinkPreviewTrust } from "@/components/markdown/LinkPreviewTrust";
import { ApiRequestError } from "@/lib/api/errorBody";
import { fetchLinkPreview, linkPreviewAsked } from "@/lib/links/preview";
import { createListenerSet } from "@/lib/listenerSet";
import { RichViewportContext } from "@/lib/richViewport";

jest.mock("@/lib/links/preview", () => ({
  fetchLinkPreview: jest.fn(),
  busyPreviewRetryAt: jest.fn(() => null),
  linkPreviewAsked: jest.fn(() => false),
}));
jest.mock("@/lib/links/schemePolicy", () => ({
  openAllowedUrl: jest.fn(),
}));

const fetchPreview = fetchLinkPreview as jest.MockedFunction<typeof fetchLinkPreview>;
const DOCS = "https://example.com/docs";

describe("LinkPreviewCard", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("marks a loaded preview as a link", async () => {
    fetchPreview.mockResolvedValue({
      url: DOCS,
      title: "Example Docs",
      description: "Guide",
      domain: "example.com",
    });
    const { findByRole } = await render(
      <LinkPreviewTrust userText={`read ${DOCS} please`}>
        <LinkPreviewCard url={DOCS} />
      </LinkPreviewTrust>,
    );
    expect(await findByRole("link", { name: "Example Docs" })).toBeOnTheScreen();
    expect(fetchPreview).toHaveBeenCalledWith(DOCS);
  });

  it("marks a failed preview as a link using the URL", async () => {
    fetchPreview.mockRejectedValue(new Error("offline"));
    const { findByRole } = await render(
      <LinkPreviewTrust userText={DOCS}>
        <LinkPreviewCard url={DOCS} />
      </LinkPreviewTrust>,
    );
    expect(await findByRole("link", { name: DOCS })).toBeOnTheScreen();
  });

  // The link preview's 429s (docs/fixtures/error_codes.json): a preview is extra, so a
  // refused one is the plain link, with no words of the server's or the phone's.
  it.each(["link_preview_rate_limited", "link_preview_busy"] as const)("shows a preview refused by %s as the plain link", async (name) => {
    const refusal = fixture[name];
    fetchPreview.mockRejectedValue(new ApiRequestError(refusal.status, JSON.stringify({ detail: refusal.detail })));
    const { findByRole, queryByText } = await render(
      <LinkPreviewTrust userText={DOCS}>
        <LinkPreviewCard url={DOCS} />
      </LinkPreviewTrust>,
    );
    expect(await findByRole("link", { name: DOCS })).toBeOnTheScreen();
    expect(queryByText(refusal.detail.message)).toBeNull();
  });

  it("previews a link from the reply's search sources", async () => {
    fetchPreview.mockResolvedValue({ url: DOCS, title: "Docs", description: null, domain: "x" });
    const { findByRole } = await render(
      <LinkPreviewTrust userText="what's new?" sources={[{ url: DOCS }]}>
        <LinkPreviewCard url={DOCS} />
      </LinkPreviewTrust>,
    );
    expect(await findByRole("link", { name: "Docs" })).toBeOnTheScreen();
  });

  // A card asks only once it has stayed (PREVIEW_SETTLE_MS): each test waits past that, so a
  // fetch it must never make would have been made (review of #3166).
  async function afterSettle(element: React.ReactElement) {
    jest.useFakeTimers();
    const view = await render(element);
    await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS * 2); });
    return view;
  }

  it("never fetches a link the model wrote on its own", async () => {
    try {
      const exfil = "https://evil.test/p?d=dentist-tuesday";
      const { getByRole } = await afterSettle(
        <LinkPreviewTrust userText={`read ${DOCS} please`}>
          <LinkPreviewCard url={exfil} />
        </LinkPreviewTrust>,
      );
      expect(getByRole("link", { name: exfil })).toBeOnTheScreen();
      expect(fetchPreview).not.toHaveBeenCalled();
    } finally {
      jest.useRealTimers();
    }
  });

  it("fetches nothing outside a LinkPreviewTrust", async () => {
    try {
      const { getByRole } = await afterSettle(<LinkPreviewCard url={DOCS} />);
      expect(getByRole("link", { name: DOCS })).toBeOnTheScreen();
      expect(fetchPreview).not.toHaveBeenCalled();
    } finally {
      jest.useRealTimers();
    }
  });
});

// Perf audit 2026-12-20: a card scrolled past joined the shared queue and its link was
// fetched later all the same. A new link is asked only once its card has stayed on screen.
describe("LinkPreviewCard scrolled past", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
    fetchPreview.mockReset().mockResolvedValue({ url: DOCS, title: "Example Docs", description: null, domain: "example.com" });
  });
  afterEach(() => jest.useRealTimers());

  const card = () => (
    <LinkPreviewTrust userText={DOCS}>
      <LinkPreviewCard url={DOCS} />
    </LinkPreviewTrust>
  );

  it("never asks for a link whose card left before it settled", async () => {
    const view = await render(card());
    await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS - 1); });
    await act(async () => view.unmount());
    await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS * 10); });
    expect(fetchPreview).not.toHaveBeenCalled();
  });

  it("asks once the card has stayed", async () => {
    await render(card());
    await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS); });
    expect(fetchPreview).toHaveBeenCalledTimes(1);
  });

  // Review of #3166, round 7: a list row recycled for another link kept the last link's title
  // and domain, a tap opening the new link.
  it("shows nothing of the last link when its row is reused for another", async () => {
    const other = "https://example.org/guide";
    const trusted = (url: string) => (
      <LinkPreviewTrust userText={`${DOCS} ${other}`}>
        <LinkPreviewCard url={url} />
      </LinkPreviewTrust>
    );
    const view = await render(trusted(DOCS));
    await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS); });
    expect(view.getByText("Example Docs")).toBeTruthy();

    fetchPreview.mockReturnValueOnce(new Promise(() => {}));
    await view.rerender(trusted(other));
    expect(view.queryByText("Example Docs")).toBeNull();
    expect(view.queryByText("example.com")).toBeNull();
  });

  // Review of #3166, round 6: the list keeps rows drawn off screen (its recycle pool and draw
  // distance); a card there is mounted but not seen, and asks nothing.
  describe("in the chat thread", () => {
    const OFF = 5000;
    const ON = 100;
    const where = { top: OFF };
    const moves = createListenerSet();
    const inThread = (active = true) => (
      <RichViewportContext.Provider value={{ subscribe: moves.subscribe, seen: () => null, active, shown: true }}>
        {card()}
      </RichViewportContext.Provider>
    );
    const scrollTo = async (top: number) => {
      where.top = top;
      await act(async () => moves.emit());
    };

    beforeEach(() => {
      where.top = OFF;
      jest
        .spyOn(View.prototype as unknown as { measureInWindow: () => void }, "measureInWindow")
        .mockImplementation((...args: unknown[]) =>
          (args[0] as (x: number, y: number, width: number, height: number) => void)(0, where.top, 300, 80),
        );
    });
    afterEach(() => jest.restoreAllMocks());

    it("fills a remembered card before it scrolls into view", async () => {
      jest.mocked(linkPreviewAsked).mockReturnValueOnce(true);
      const view = await render(inThread());
      expect(fetchPreview).toHaveBeenCalledTimes(1);
      expect(await view.findByText("Example Docs")).toBeOnTheScreen();
    });

    it("never measures a plain link or checks its cache", async () => {
      await render(
        <RichViewportContext.Provider value={{ subscribe: moves.subscribe, seen: () => null, active: true, shown: true }}>
          <LinkPreviewTrust userText="unrelated"><LinkPreviewCard url={DOCS} /></LinkPreviewTrust>
        </RichViewportContext.Provider>,
      );
      await scrollTo(ON);
      await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS); });
      expect(View.prototype.measureInWindow).not.toHaveBeenCalled();
      expect(linkPreviewAsked).not.toHaveBeenCalled();
    });

    it("asks nothing for a card drawn off screen", async () => {
      await render(inThread());
      await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS * 10); });
      expect(View.prototype.measureInWindow).toHaveBeenCalled();
      expect(fetchPreview).not.toHaveBeenCalled();
    });

    it("asks once the card has been on screen the settle time, not for a pass under it", async () => {
      await render(inThread());
      await scrollTo(ON);
      await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS - 1); });
      await scrollTo(OFF);
      await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS * 10); });
      expect(fetchPreview).not.toHaveBeenCalled();

      await scrollTo(ON);
      await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS); });
      expect(fetchPreview).toHaveBeenCalledTimes(1);
    });

    // Review of #3166: a card with its preview no longer cares where it is: the thread's scroll
    // neither measures it nor asks for it again.
    it("stops measuring a card once its preview shows", async () => {
      const view = await render(inThread());
      await scrollTo(ON);
      await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS); });
      expect(await view.findByText("Example Docs")).toBeOnTheScreen();
      await act(async () => { await jest.advanceTimersByTimeAsync(1000); });
      const measured = jest.mocked(View.prototype.measureInWindow).mock.calls.length;
      for (const top of [OFF, ON, OFF, ON]) await scrollTo(top);
      expect(View.prototype.measureInWindow).toHaveBeenCalledTimes(measured);
      expect(fetchPreview).toHaveBeenCalledTimes(1);
    });

    it("asks nothing while the thread is not seen", async () => {
      where.top = ON;
      await render(inThread(false));
      await act(async () => { await jest.advanceTimersByTimeAsync(PREVIEW_SETTLE_MS * 10); });
      expect(fetchPreview).not.toHaveBeenCalled();
    });
  });
});
