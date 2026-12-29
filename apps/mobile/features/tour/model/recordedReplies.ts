/**
 * What Raylem answered to the tour's two questions, asked for real in each language
 * (2026-12-29: the photo of the worksheet's equation, and the question as written here), kept as
 * written (less an offer in English under the Portuguese one). The tour streams them through the chat's own reply, so it costs a new account no
 * message and plays offline.
 */
import replies from "@/features/tour/model/recordedReplies.json";

type Recorded = { question: string; scan: string; answer: string };

export function recordedReplies(language: string): Recorded {
  const byLanguage: Partial<Record<string, Recorded>> = replies;
  return byLanguage[language.split("-")[0]!] ?? replies.en;
}
