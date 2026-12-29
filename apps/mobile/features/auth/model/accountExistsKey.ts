import { Platform } from "react-native";

import type { SignInWay } from "@/features/auth/model/accountExists";

/** The line telling the person to sign in that way. No Apple button off iOS (Android): there the
 * account gets a password, by email. An iPhone keeps Continue with Apple, a build with no button
 * included (Expo Go, `ios:sim`). */
export function accountExistsKey(way: SignInWay): string {
  if (way !== "apple") return `login.error_account_exists_${way}`;
  return Platform.OS === "ios" ? "login.error_account_exists_apple" : "login.error_account_exists_apple_elsewhere";
}
