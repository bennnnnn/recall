import type { EmailDraft } from "@/lib/richBlocks";

export function fullEmailText(draft: EmailDraft): string {
  const parts: string[] = [];
  if (draft.to) parts.push(`To: ${draft.to}`);
  if (draft.subject) parts.push(`Subject: ${draft.subject}`);
  if (parts.length) parts.push("");
  parts.push(draft.body);
  return parts.join("\n");
}
