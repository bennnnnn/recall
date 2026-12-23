import { useAuthOptional } from "@/contexts/AuthContext";
import { useNetwork } from "@/contexts/NetworkContext";

/**
 * The account on screen may be acted for: the server confirmed it (`/auth/me`, even when a newer
 * edit kept its profile off screen), or its cached sign-in stands, offline or because the launch's
 * check failed without refusing it. A cached
 * account shows before that answer, which may still refuse the session; a notification tap or an
 * opened file waits for it (review of #3163).
 */
export function useSignInConfirmed(): boolean {
  const auth = useAuthOptional();
  const { isOffline } = useNetwork();
  return Boolean(auth?.profileValidated || auth?.sessionChecked) || isOffline;
}
