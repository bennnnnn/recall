import { useEffect, useId, useSyncExternalStore } from "react";

import { useDeferredWebViewMount } from "@/components/rich/useDeferredWebViewMount";
import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import {
  forgetInlineWebView,
  isInlineWebViewResident,
  setInlineWebViewNear,
  subscribeInlineWebViews,
} from "@/lib/preview/webViewResidency";

/**
 * An inline WebView block's mount: loaded in turn (`useDeferredWebViewMount`) and held
 * only while it is near the screen or among the few most recently near
 * (`lib/preview/webViewResidency.ts`). Put `placeRef` on the block's root view; while `canMount`
 * is false the block shows its loading placeholder at the height it had, so a WebView
 * let go off screen leaves no gap.
 */
export function useInlineWebView(active: boolean) {
  const id = useId();
  const place = useRichBlockPlace();

  // Listed only once measured: a block not yet laid out never ranks as near or recently
  // near, so it takes no other block's WebView.
  const listed = active && place.measured;
  useEffect(() => {
    if (listed) setInlineWebViewNear(id, place.near, place.covered);
  }, [id, listed, place.near, place.covered]);
  useEffect(() => (listed ? () => forgetInlineWebView(id) : undefined), [id, listed]);

  const resident = useSyncExternalStore(subscribeInlineWebViews, () => isInlineWebViewResident(id));
  const mount = useDeferredWebViewMount(listed && resident);
  return { ...mount, placeRef: place.ref };
}
