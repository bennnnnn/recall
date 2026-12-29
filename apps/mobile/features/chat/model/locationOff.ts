import type { ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import { requestDeviceGeo } from "@/lib/deviceLocation";
import { showPermissionOff } from "@/lib/permissionOff";

/** A message that asked about a place went without one: the phone said no. Allowed now, the next has it. */
export function showLocationOff(feedback: ActionFeedbackApi | null, { canAsk }: { canAsk: boolean }): void {
  showPermissionOff(feedback, "location", canAsk ? () => void requestDeviceGeo({ quick: true }) : null);
}
