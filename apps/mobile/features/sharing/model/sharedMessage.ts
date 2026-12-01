/**
 * A shared link's message as the app draws it. A link keeps no photos or files: the server
 * writes a `[photo]` or `[file]` line where each one was (apps/api modules/sharing/snapshot.py),
 * and the app names it in its own language, as the chat's text export does.
 */
const ATTACHMENT_LINES: Record<string, "photo" | "file"> = { "[photo]": "photo", "[file]": "file" };

/** Each `[photo]` or `[file]` line as `labels`' word for it, in italics; the rest as written. */
export function sharedMessageMarkdown(content: string, labels: { photo: string; file: string }): string {
  return content
    .split("\n")
    .map((line) => {
      const kind = ATTACHMENT_LINES[line.trim()];
      return kind ? `*${labels[kind]}*` : line;
    })
    .join("\n");
}

/** The id a link names (`secrets.token_urlsafe`), or none: any other text opens nothing. */
const SHARE_ID = /^[A-Za-z0-9_-]{16,64}$/;

export function routeShareId(param: string | string[] | undefined): string | undefined {
  return typeof param === "string" && SHARE_ID.test(param) ? param : undefined;
}
