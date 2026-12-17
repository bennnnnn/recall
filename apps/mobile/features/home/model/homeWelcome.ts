/** The empty chat's greeting, built on the phone: no request, in the phone's language.
 *
 * The greeting came from `GET /home` on every start, return and token rotation; the
 * server's was English only and replaced the translated one (code-health audit NET-10). */

import i18n from "@/lib/i18n";
import { capitalisedName } from "@/lib/profile";

export function homeGreeting(name: string | null | undefined): string {
  const word = name?.trim().split(/\s+/)[0];
  const first = word ? capitalisedName(word, i18n.language) : undefined;
  return first ? i18n.t("chat.home.hello_name", { name: first }) : i18n.t("chat.home.hello");
}
