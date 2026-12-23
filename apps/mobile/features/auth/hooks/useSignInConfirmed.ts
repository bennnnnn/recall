import { useAuthOptional } from "@/contexts/AuthContext";
import { useNetwork } from "@/contexts/NetworkContext";

/**
 * The account on screen may be acted for: the server confirmed it (`/auth/me`), or the phone is
 * offline and its cached sign-in stands. A cached account shows before that answer, which may
 * still reject the session; a notification tap or an opened file waits for it (review of #3163).
 */
export function useSignInConfirmed(): boolean {
  const auth = useAuthOptional();
  const { isOffline } = useNetwork();
  return Boolean(auth?.profileValidated) || isOffline;
}
