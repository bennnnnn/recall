# Shared API types

`index.ts` owns the API response shapes used by both mobile and web: users, plans,
chats, messages, message pages, grouped chat lists, source links and sign-in responses.

Each client's `tsconfig.json` maps `@recall/api-types` to this source file. Use only
`import type` or `export type`: the module has no runtime code, dependencies or build
step. The apps keep their independent installs and transport clients.

Device-only message fields stay in `apps/mobile/lib/api/types.ts`, extending the
shared `Message`. Mobile's decoded stream payload and web's SSE event union remain
with their transports. A web sign-in gets its refresh token in an httpOnly cookie;
the response's `refresh_token` is an empty string, with `csrf_token` beside it.

Changes here run both client CI workflows. Mobile's `sharedApiTypes.test.ts` checks
that both clients resolve the same declarations, that plans remain Free or Pro,
and that device-only message fields stay out of the wire contract.
