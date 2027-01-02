# Recall UI kit (`apps/mobile/ui`)

One set of controls for the whole app, so a feature never builds its own
button, menu, picker or row. Features import each piece by its path
(`@/ui/controls/Button`); there is no barrel file. `ui/` never imports
product code (`@/features`, `@/components`, `@/contexts`, `@/hooks`,
`@/app`), which lint enforces.

## Which piece for which job

| Job | Use | Instead of |
| --- | --- | --- |
| Ask before acting (delete, sign out, disconnect) | `confirmDialog()` from `overlay/dialogs` | `Alert.alert` with buttons |
| Tell something that needs reading (permission, Expo Go) | `alertDialog()` from `overlay/dialogs` | `Alert.alert` |
| Say a permission is off (microphone, location, notifications) | `showPermissionOff(feedback, permission, askAgain)` from `lib/permissionOff`: a red toast with Allow or Open Settings | a hand-made `confirmDialog` + `Linking.openSettings()`, or opening Settings unasked |
| A passing success or error | the toast: `useActionFeedback()` or `reportRecoverableError` | a dialog |
| A toast over a full-screen viewer | mount an `ActionFeedbackProvider` inside the modal (`appearance="media"` on a black stage); while it is open every toast shows there | a dialog, or a toast hidden under the modal |
| Actions on a thing (⋮, long-press) | `overlay/Menu`, anchored to the button or the touch point | a bottom sheet of actions |
| Pick one of several from a row | `overlay/SelectMenu` (checked popover) | expanding options inline |
| Pick one of two to four in place | `controls/SegmentedControl` | a row of hand-made chips |
| Pick a number in a range (an amount, a rate, a term) | `controls/Slider` (label and value above the track; an optional marker for a reference value, tap to jump; screen-reader steps; math in `sliderValue.ts`) | a hand-built track and thumb |
| A form the user fills in and saves | `overlay/FormSheet`: the default bottom bar or `layout="stacked"` for a top title, close and full-width action | a `Sheet` with its own title or buttons |
| The attach sources, a list to pick from | `overlay/Sheet` | a raw `Modal` |
| Something the user opened in the screen, not in a Modal (an `embedded` Sheet does it itself, the drawer, the math pad, the full-height editor) | `overlay/useAndroidBack(open, close)`: Android Back closes the last one opened before it leaves the screen; a screen that stays mounted under others wraps itself in `AndroidBackScreen` | a `BackHandler` listener of its own |
| A sheet drawn in the screen (`Sheet embedded`, so a real Modal can open over it) | wrap the screen's content beside it in `overlay/SheetCover covered={open}`: a screen reader skips that content while the sheet is up (iOS also skips the sheet's siblings on its own; Android has no modal flag) | leaving the page behind it in reach |
| A tab in a row of tabs, or an action row of your own | `controls/a11yRoles` (`tabRole()`, `menuItemRole()`): VoiceOver has no word for `tab` or `menuitem`, so iOS reads a button with "Selected" and TalkBack the real role | a bare `"tab"` or `"menuitem"` role |
| Edit one text value (a profile field, a memory) | `overlay/FieldSheet` (title, hint, Save) | a hand-built sheet with a field |
| Closing a sheet that holds typed text (a scrim tap, Back, a swipe down) | `overlay/useCloseAfterDiscard`: closes at once with nothing typed, else asks Discard or Keep editing (`FieldSheet` and the dislike sheet's note use it) | a confirm of its own |
| A full-screen viewer (photo, PDF, scanner) | `overlay/FullScreenModal` | a raw `Modal` |
| A full-screen viewer only some visits open (the chat's photo viewer, the scanner) | `overlay/lazyOverlay(() => import(...))`: its code loads on first open, then it stays mounted | a static import the chat screen evaluates at launch |
| A time | `pickers/TimePickerDialog` (Android clock: dial, AM/PM, keyboard entry) | `@react-native-community/datetimepicker` |
| A date (month grid, year list), or a calendar to look through (`browse`: dots on the days that hold something, Close) | `pickers/DatePickerDialog` | the native picker |
| A whole number to the unit (an age) | `pickers/NumberWheelDialog` | a Slider, whose steps would be thinner than a finger |
| A picker's "none" (No time, No date): a switch, a grey chip while off and a lit one while on | `pickers/NoValueChoice` | a third dialog button |
| Share a link through the OS share menu | `presentLinkShareSheet` (`lib/share/text.ts`): a cancel is not an error | a sheet of our own in front of the OS menu |
| Copy text with a check mark | `share/useCopyText` (one timing, success haptic, a refused copy reported) | `Clipboard.setStringAsync` plus a timer in the component |
| Back, close, menu, ⋮ in a header | `controls/HeaderButton` (`plate`, `raised` for the chat header on its tinted page, `plain` in a `HeaderButtonGroup`, `media` over photos); `StackBackButton` in stacks | a hand-styled circle |
| A labelled action | `controls/Button` (pill; `sm` 36 / `md` 44 / `lg` 52; optional icon; `media` is the white pill over a photo, like the viewer's Share; `bubble` is the user's message-bubble tint, following their accent, for a card's one action, like a clarify card's button) | a `Pressable` styled as a button |
| An icon-only action inside content | `controls/IconButton` (`well` fills a round button set in a row of controls, as the composer's Cancel) | a `Pressable` around `Icon` |
| One choice among several in a scrolling row (Library's filters, the math keyboard's tabs), a chip that opens a choice (a new to-do's category), one that turns a thing on and off (a picker's No time), or one of several picked together (a dislike's reasons) | `controls/Chip` (`radio`, `tab`, `button`, `switch` or `checkbox`, optional `icon`, `compact`: tighter sides in a crowded row, `wrap`: a label that runs onto a second line, in a rounded box rather than a pill, `onPage`: the page's colour, for tabs over white keys) | per-feature chip styles |
| Any list row | `list/ListRow` in a `list/ListGroup` (grouped) or on its own (plain; `ListSeparator appearance="plain"` draws the line between plain rows) | per-feature row styles |
| Typing text | `controls/TextField` (label, helper, red error, multiline; `maxLines`: a multiline box that stops growing at that many lines, at the reader's text size, and scrolls inside; `startsShort`: one that starts a line tall, not four; `secureTextEntry`: a password, with an eye that shows it) | a styled `TextInput` |
| Searching a list | `controls/SearchField` | |
| Icons and logos | `icons/Icon` (Lucide line icons; `IconSize` ladder) and `icons/brand` `BrandMark` | `@expo/vector-icons`, PNG icons |
| Loading, empty, error | `feedback/StateView`, `feedback/SkeletonLoader` (`SkeletonList` for rows, `SkeletonGrid` for tiles) | |
| Small counts | `feedback/CountBadge` | |
| Floating chrome over content (the read-aloud player) | `surface/GlassSurface`: Liquid Glass on iOS 26, a solid raised surface elsewhere | a hand-made translucent fill or blur |

## Folders

- `controls/`: Button, IconButton, HeaderButton (+ HeaderButtonGroup), StackBackButton, Chip,
  SegmentedControl, Slider (`sliderValue.ts`), TextField, SearchField, AddFab (`addFabLayout.ts` gives a list the bottom
  padding that clears it), `a11yRoles.ts` (the tab and menu-row roles per platform).
- `list/`: ListRow, ListGroup, ListSeparator.
- `overlay/`: Overlay (the one floating layer), Menu, SelectMenu, Dialog + DialogHost +
  `dialogs.ts`, Sheet (+ SheetCover), FormSheet (+ SheetFormBar), FullScreenModal, lazyOverlay, useAndroidBack, useCloseAfterDiscard.
- `pickers/`: ClockDial, TimePickerDialog, DatePickerDialog, NumberWheelDialog, NoValueChoice. The
  geometry and calendar rules live in `lib/datetime/clockDial.ts` and `calendarGrid.ts`.
- `share/`: useCopyText.
- `surface/`: GlassSurface (the look of floating chrome; the caller gives its shape).
- `icons/`: Icon, BrandMark, the icon manifest and generated glyphs, IconSize.
- `feedback/`: ActionBanner (the toast), StateView, SkeletonLoader, CountBadge, ActionShimmer.
- `hooks/`: useKeyboardHeight, useBottomLiftStyle (bottom chrome that rides a keyboard-lifted composer on the UI thread),
  useLiveAnnouncement (the iOS half of a live region: VoiceOver hears a result or error that appears),
  useWindowInsets / WindowInsetsScope (the window's safe area for a sheet, menu or full-screen page:
  the screens' own is their frame's, `components/ScreenFrame.tsx`).

## Tokens

Pieces draw from the tokens in `lib/theme/`: colors in `colors.ts` (`elevated` for popups, `control`
for plates and wells, `border` for a field's 1pt edge, `borderStrong` a step darker for an edge that
frames something on its own (the answer box; the chat composer's edge is the page's own `bg`,
a flat white card), `separator`, `pressed`, `wash`,
`placeholder` for every field's placeholder), type roles and `Weight` in `type.ts`,
`space.ts`, `radius.ts`, and springs in `motion.ts`. Lint rejects raw font sizes, font
weights, spacing, radii and hex colors outside a short list of domain graphics.

## How popups float

`Overlay` is the one layer every menu, dialog and picker opens in. On iOS it is a
`FullWindowOverlay`, so it can open over a sheet or another modal; on Android it is a
transparent `Modal`, which already stacks. It stays mounted through its closing fade.
`Sheet` is a real `Modal`: keep a sheet open while the OS share menu is on top of it, since
closing the presenter takes the share menu down with it on iOS. A menu is an `Overlay`, not a
presenter, so a menu row can close the menu and open the OS share menu at once.

## Guardrails

- `@expo/vector-icons` and `@react-native-community/datetimepicker` cannot be imported.
- `Alert`, `Modal` and `BackHandler` from `react-native` only inside `ui/overlay` (Back goes
  through `useAndroidBack`); `Switch` only inside `ui/` (use `ListRow` with `switchValue`).
  Tests may still spy on `Alert` and `BackHandler`.
- A 44 pt touch target is `Space.minTouch`. Lint flags a style's `width`, `height`,
  `minWidth` or `minHeight` written as a bare `44`; a constant or `Math.max` that sizes a
  target uses `Space.minTouch` too, by review. A `Button size="sm"` draws 36 pt and takes a
  hitSlop to 44 (`lib/__tests__/touchTargets.test.tsx`).
- Every field's placeholder is `theme.placeholder` (4.5:1 on every plane a field sits on, the
  composer's pill included; `lib/__tests__/placeholderContrast.test.tsx`). `TextField` sets it
  and takes no other.
- With no `DialogHost` mounted (tests, isolated hooks), `confirmDialog` and `alertDialog` fall
  back to `Alert.alert` with the old arguments.
- Controls play their own haptic (`lib/haptics`): a `Menu` row, a `SegmentedControl` segment, a
  filter `Chip`, a switch `ListRow`, picker steps, `Dialog` actions, `useCopyText`'s success. The
  action behind them adds none, so one press is one haptic.
- Every `ScrollView`, `FlatList`, `SectionList` and `FlashList` sets `keyboardShouldPersistTaps`
  (usually `"handled"`). A sheet drawn inside a page's scroller has it above it in the React tree,
  and one left at the default spends the first tap on a button closing the keyboard
  (`lib/__tests__/scrollKeyboardTaps.test.ts`).

## Adding an icon

Add the name and its Lucide id to `icons/manifest.json`, then run `pnpm icons`. App-only
drawings go in `icons/custom.tsx`; logos go in `icons/brand.tsx`.
