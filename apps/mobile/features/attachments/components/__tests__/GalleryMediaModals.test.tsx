import { render } from "@testing-library/react-native";

import { GalleryMediaModals } from "@/features/attachments/components/GalleryMediaModals";
import { GalleryThumbnail } from "@/features/attachments/components/GalleryThumbnail";
import type { useGalleryLibrary } from "@/features/attachments/hooks/useGalleryLibrary";
import type { AttachmentListItem } from "@/lib/api";

const mockViewer = jest.fn((_props: { images: { thumbnailUri?: string | null }[] }) => null);
jest.mock("@/features/attachments/components/AttachmentImageViewer", () => ({
  AttachmentImageViewer: (props: { images: [] }) => mockViewer(props),
}));
jest.mock("@/features/attachments/components/AttachmentPdfViewer", () => ({ AttachmentPdfViewer: () => null }));
jest.mock("@/features/attachments/components/AttachmentTextViewer", () => ({ AttachmentTextViewer: () => null }));
jest.mock("@/features/attachments/components/GalleryItemActionsMenu", () => ({ GalleryItemActionsMenu: () => null }));
jest.mock("@/features/attachments/hooks/useGalleryLibrary", () => ({ useGalleryLibrary: jest.fn() }));
jest.mock("@/lib/config", () => ({ getApiUrl: () => "http://test.local" }));
jest.mock("@/lib/api", () => ({ attachmentRecordExists: jest.fn() }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "tok" }));

const item = {
  id: "photo-1",
  content_type: "image/png",
  download_url: "/attachments/photo-1/file",
  original_filename: "photo.png",
  source: "upload",
  chat_id: null,
} as unknown as AttachmentListItem;
const library = {
  viewerItem: item, fileItem: null, actionItem: null, busyItemId: null, setViewerId: jest.fn(),
} as unknown as ReturnType<typeof useGalleryLibrary>;

it("opens a photo on the very image its tile loaded, so it comes from the cache", async () => {
  await render(<GalleryMediaModals items={[item]} library={library} thumbSize={118} />);
  const tile = await render(<GalleryThumbnail attachmentId="photo-1" size={118} />);
  const shown = mockViewer.mock.calls[0][0].images[0].thumbnailUri;
  expect(shown).toContain("w=236");
  expect(shown).toBe(tile.getByTestId("gallery-thumb-image").props.source.uri);
});
