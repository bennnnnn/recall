import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";

/** A placeholder still receiving a reply or waiting for its picture. */
export function isLiveRowId(id: string | undefined): boolean {
  return id === "streaming" || id === IMAGE_GEN_PENDING_ASSISTANT_ID;
}
