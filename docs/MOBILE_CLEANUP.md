# Mobile cleanup — December 2026

Scope: the mobile app's structure, state ownership, async recovery, public contracts and
code hygiene. Web and backend structure work remain deferred until after the mobile app
ships. Pull requests stay open and unmerged at the owner's request.

## Completed code work

| Finding | Result | PR |
| --- | --- | --- |
| Daily-limit feedback and automatic sheets | Inline feedback has its own place in empty and existing chats; explicit upgrades retain their own action | [#3069](https://github.com/bennnnnn/recall/pull/3069) |
| Worked-answer label | The Solution label uses the intended presentation | [#3075](https://github.com/bennnnnn/recall/pull/3075) |
| API contracts mixed with phone state | Transport contracts and device message state have separate owners | [#3077](https://github.com/bennnnnn/recall/pull/3077) |
| Title work inside route orchestration | `useChatTitle` owns title lifecycle; first-reply context identifies its chat | [#3078](https://github.com/bennnnnn/recall/pull/3078) |
| First sends and stale views | `usePendingChatSend` owns new-chat handoff and recovery, fenced by the view and send attempt | [#3079](https://github.com/bennnnnn/recall/pull/3079) |
| OCR power notation rescanned text | The scan follows the text once and preserves the existing notation results | [#3080](https://github.com/bennnnnn/recall/pull/3080) |
| Send initiation inside the lifecycle hook | `useChatSendAdmission` owns guards, the frozen draft, page readiness and offline retry; routing remains separate | [#3081](https://github.com/bennnnnn/recall/pull/3081) |
| Startup restoration inside the account provider | `useAuthRestore` owns stored credentials, the matching cache, validation and stale reads | [#3082](https://github.com/bennnnnn/recall/pull/3082) |
| Editor markup mixed with composer controls | `ComposerDraftField` owns native text, drawn maths and caret transitions | [#3083](https://github.com/bennnnnn/recall/pull/3083) |
| Scanner intake mixed with preview and crop | `useScannerImageInput` owns intake; unmount invalidates the file session and discards late camera, crop and picker files | [#3084](https://github.com/bennnnnn/recall/pull/3084) |
| Live Talk events and persistence inside native call control | Event interpretation and ordered persistence have their own hooks; `useLiveTalk` owns the call | [#3085](https://github.com/bennnnnn/recall/pull/3085) |
| Image message transitions inside async submission | The pure turn model owns pending, failed and saved rows; the public intent module owns the server read | [#3086](https://github.com/bennnnnn/recall/pull/3086) |
| Mobile lint debt | Explicit callback/memo dependencies, test imports, array types and i18next imports; required synchronous native/grammar loading has scoped reasons | This change |

The continuation chain starts at `codex/mobile-cleanup-base`, which contains the six
previously reviewed mobile PR heads together. Each later PR targets its predecessor,
so its diff contains its own change while the app includes earlier fixes.

## Ownership and retained structures

- Chat has one thread writer (`useChat` and its reducer). Route loading, titles, send
  initiation, routing and first-send handoff meet through typed ports.
- Account restoration and profile reads retain account-generation and local-edit fences.
  Feature screens use feature hooks and the shared request client; cached data remains
  account scoped.
- Library actions already fence the account and focused view. To-do screens compose their
  mutation hooks. Their existing component and ownership tests remain part of the full gate.
- The scroll pin's shared measurements, math-editor selection, image-viewer gesture values,
  rich renderers and style tables remain cohesive units. Existing file/function baselines
  continue to record them under the engineering standards; this cleanup only lowers ceilings.
- Silent failures found during extraction now have coarse diagnostics without credentials,
  account details or error payloads. The silent-catch baseline decreases.

## Validation

- Final application and test TypeScript: passed.
- ESLint: **0 errors, 0 warnings** across 2,151 files.
- Duplication, unused-code checks in both modes, file sizes and whitespace: passed.
- The full two-project Jest suite is the final combined gate, including component behavior,
  async ownership, API contracts, pure models and architecture guards. The PR records its result.
- iOS Simulator checks include restored-account startup, chat navigation, draft isolation,
  native/math editor transitions, the live math answer, the existing image viewer and the
  scanner's unavailable-camera fallback and subject switching. Camera and call execution
  are covered by the actual hook/component tests; this simulator build has no live camera.
- Codex reviews each exact PR head; later pushes request another review. CI runs on the PRs.

The scanner regressions were also run before the fix: all three failed because the late
file remained on disk. They pass with session invalidation on unmount.
