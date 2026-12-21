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

  useEffect(() => {
    if (active) setInlineWebViewNear(id, place.near);
  }, [id, active, place.near]);
  useEffect(() => (active ? () => forgetInlineWebView(id) : undefined), [id, active]);

  const resident = useSyncExternalStore(subscribeInlineWebViews, () => isInlineWebViewResident(id));
  const mount = useDeferredWebViewMount(active && resident);
  return { ...mount, placeRef: place.ref };
}
