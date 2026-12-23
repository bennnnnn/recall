import { ApiRequestError, readRetryAfter } from "@/lib/api/errorBody";
import { responseRequestId } from "@/lib/api/requestId";

/** A response header, or null: test doubles and some transports have no headers object. */
export function responseHeader(response: Response, name: string): string | null {
  return typeof response.headers?.get === "function" ? response.headers.get(name) : null;
}

/**
 * A refused response as the error a caller throws, with its `Retry-After`: the one shape of a
 * refusal, REST's (lib/api/client.ts) and a chat stream's (sse.ts). `readBody` reads its text
 * (a stream bounds the read).
 */
export async function refusal(
  response: Response,
  readBody: (text: Promise<string>) => Promise<string> = (text) => text,
): Promise<ApiRequestError> {
  return new ApiRequestError(
    response.status,
    await readBody(response.text()),
    readRetryAfter(responseHeader(response, "retry-after")),
    responseRequestId(response),
  );
}
