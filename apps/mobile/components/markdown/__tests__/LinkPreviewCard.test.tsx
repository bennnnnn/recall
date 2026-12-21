import { act, render } from "@testing-library/react-native";

import fixture from "../../../../../docs/fixtures/error_codes.json";
import { LinkPreviewCard, PREVIEW_SETTLE_MS } from "@/components/markdown/LinkPreviewCard";
import { LinkPreviewTrust } from "@/components/markdown/LinkPreviewTrust";
import { ApiRequestError } from "@/lib/api/errorBody";
import { fetchLinkPreview } from "@/lib/links/preview";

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

  it("never fetches a link the model wrote on its own", async () => {
    const exfil = "https://evil.test/p?d=dentist-tuesday";
    const { findByRole } = await render(
      <LinkPreviewTrust userText={`read ${DOCS} please`}>
        <LinkPreviewCard url={exfil} />
      </LinkPreviewTrust>,
    );
    expect(await findByRole("link", { name: exfil })).toBeOnTheScreen();
    expect(fetchPreview).not.toHaveBeenCalled();
  });

  it("fetches nothing outside a LinkPreviewTrust", async () => {
    const { findByRole } = await render(<LinkPreviewCard url={DOCS} />);
    expect(await findByRole("link", { name: DOCS })).toBeOnTheScreen();
    expect(fetchPreview).not.toHaveBeenCalled();
  });
});

// Perf audit 2026-12-20: a card scrolled past joined the shared queue and its link was
// fetched later all the same. A new link is asked only once its card has stayed.
describe("LinkPreviewCard scrolled past", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
    fetchPreview.mockResolvedValue({ url: DOCS, title: "Example Docs", description: null, domain: "example.com" });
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
});
