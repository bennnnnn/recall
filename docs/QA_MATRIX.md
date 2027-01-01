# Raylem — On-Device QA Matrix

Manual QA checklist for iOS and Android before store submission. Run against a **dev build** (not Expo Go) for native features; use **Expo Go + Dev User** for quick smoke only.

**Automated backend smoke (no device):** `./scripts/qa-smoke.sh`  
**Full local gate:** `./scripts/dev.sh check` (same as `./scripts/check.sh`)

---

## Environment setup

| Step | iOS Simulator | Physical iOS | Android emulator | Physical Android |
|------|---------------|--------------|------------------|------------------|
| API running | `./scripts/dev.sh api` | same + LAN IP | same | same + `./scripts/set-lan-ip.sh` |
| Mobile start | `./scripts/dev.sh mobile-sim` | `./scripts/dev.sh mobile` | Expo dev build | Expo dev build |
| `EXPO_PUBLIC_API_URL` | `http://127.0.0.1:8000` | `http://<lan-ip>:8000` | `http://10.0.2.2:8000` (emu) or LAN | `http://<lan-ip>:8000` |

---

## 1. Authentication

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 1.1 | Google Sign-In (dev build) | ☐ | ☐ | Requires native build + configured client IDs |
| 1.2 | Apple Sign-In (dev build, iOS) | ☐ | n/a | |
| 1.3 | Dev User (Expo Go) | ☐ | ☐ | `DEV_AUTH_ENABLED=true` on API |
| 1.4 | Session persists after app restart | ☐ | ☐ | JWT in secure store |
| 1.5 | Auto sign-out on expired refresh | ☐ | ☐ | Revoke refresh in Redis or wait 30d |
| 1.6 | Sign out clears tokens + Google session | ☐ | ☐ | |

---

## 2. Chat streaming

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 2.1 | Send message → tokens stream | ☐ | ☐ | WebSocket primary path |
| 2.2 | Stop generation mid-stream | ☐ | ☐ | Partial reply kept exactly as it was when you tapped Stop: it does not grow or change when the reply settles, and reopening the chat shows the same text. "Reply stopped." under it. Stop before any text appears: no reply is left (a regenerate keeps the old answer). |
| 2.2a | A reply that runs out of room | ☐ | ☐ | Send a 20-part question: the reply says up front which parts it answers and what it can't do here. If it is cut off, "This reply was cut off before it finished." and a Continue button sit under it; Continue resumes where it stopped (also in another app language), and the button is gone after a tap. |
| 2.3 | Regenerate last assistant reply | ☐ | ☐ | |
| 2.4 | User bubble long-press copies only | ☐ | ☐ | No edit / resend (banned UX) |
| 2.5 | New chat created on first message | ☐ | ☐ | No empty chat rows |
| 2.6 | No popup, no banner and no standing line for a lost connection in chat (owner, 2026-12-18, after ChatGPT): nothing shows until the user tries. Send while offline (or with the API unreachable) buzzes, empties the composer and shows the message in the thread with "Waiting to send" under it, then a card: "Looks like you're offline. Reconnect to send messages." (or "Can't reach Raylem right now…") with a retry icon. Back online, or on retry once it is, the message sends by itself and the card goes; a chat still busy (a reply streaming, a send under way) keeps it waiting until it can take it; refused then for good (out of messages, before or after it shows), its words return to the composer, first, above anything typed since. Closed by the phone while it waits, the app reopens with the words in that chat's composer. One message waits, in the open chat only: a second send offline keeps its words in the composer, and opening another chat returns the waiting words to their chat's draft (joined to anything typed there). With the connection back the card goes while the message waits. A tapped line (a follow-up, a card's answer) stays unsent and shows the card; while a message waits it is not sent later by itself (the waiting message goes first). Scrolled up, any tap the connection stopped brings the card into view. The mic, Live talk, a picture, a failed load or upload offline show the card too ("Can't reach Raylem right now. Try again in a moment." when no message waits); VoiceOver/TalkBack hear it once. The sign-in screen keeps its quiet line above its buttons | ☐ | ☐ | |
| 2.7 | Quota exceeded shows plan-aware alert | ☐ | ☐ | Free vs Pro copy |
| 2.8 | Teach-me lesson, one step at a time | ☐ | ☐ | “Teach me python dictionary step by step”: one line on how it will go, a complete short outline, then only `Step 1/N` with a plain explanation, one small code example, and a low-pressure question/optional check. Right / “ok” / “next” → `Step 2/N`. Plausible wrong → targeted correction with a fresh example, then `Step 2/N` (no retry gate). “I’m confused” / “why?” → keep `Step 1/N`, explain differently, preserve the step heading. Keyboard smash → brief acknowledgment and `Step 2/N`, never replay Step 1. Last step → short recap. “Just give me everything” → full reference. “How to install python step by step” / “Walk me through changing a tire” stay numbered how-tos. |
| 2.9 | Full named-duration learning roadmap | ☐ | ☐ | Try “Create a 70-day Python plan”, “70-day roadmap for Python”, and “Teach me Python over the next 70 days.” Result is a complete mobile-scannable progression (`Foundations → Core skills → Projects`) with explicit ordered `Day 1` through `Day 70` entries, compact `Topic → Practice/build → Done when` lines, 4–6 tagged runnable examples across phases, checkpoints, milestones, and an honest production-experience caveat. First useful text should normally arrive in the app’s under-6-second telemetry bands. “I studied Python for 70 days and now plan to apply for jobs” must not trigger a new roadmap. |
| 2.10 | Composer typing | ☐ | ☐ | Empty: “Reply to Raylem”, caret level with the middle of + and send. Type a long message: at each wrap the box grows upward by one line and the line being typed stays level with the buttons, with no up-and-down jumps. Delete back to one line, or send: the box returns to one line. Largest text size: nothing clips. |
| 2.11 | A reply that stalls mid-stream | ☐ | ☐ | Hold the provider stream after the first words (a proxy breakpoint between the API and OpenRouter; the phone's own network stays up): after 20 s without new text, "Still working on it… Tap Stop to end the reply." shows under the reply; VoiceOver/TalkBack reads it. Stop works. New text clears it. The server gives up after its idle limit (30 s in production) and keeps what arrived. |
| 2.12 | Stop on SSE and send again immediately | ☐ | ☐ | Delay the Stop response for two seconds. Deliver the first reply's final event or error after the second question. Only the second reply should appear under that question. Repeat after switching to cellular. |
| 2.13 | Close the app during offline delivery | ☐ | ☐ | Queue 32,000 typed characters and begin another draft. A Wi-Fi sign-in page must leave the first message waiting. Restore API access and terminate the app before the acknowledgement. Reopen and check both texts. Retry must use the original ID and produce at most one saved exchange. Repeat with Cancel and confirm nothing sends. |
| 2.14 | Return while a reply is in progress | ☐ | ☐ | Load three pages and scroll to an older answer. Lock the screen during a reply, change networks, then unlock. Check the reading position and older rows. Compare the recovered answer with the original request, including when another device has sent a newer question. |
| 2.15 | Late save and connection loss | ☐ | ☐ | Hold a verified answer's commit for over ten seconds. Its final text should remain visible and acquire its saved ID in place. Drop the connection after a successful save and check that no failure banner appears. |

---

## 3. Rich rendering

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 3.1 | Markdown (bold, lists, tables) | ☐ | ☐ | |
| 3.2 | Code blocks + syntax highlight | ☐ | ☐ | Rounded card, no header bar or language label; copy icon floats top-right and turns into ✓. A long line scrolls sideways and does not run under the copy icon at the end. HTML fence: play button sits beside copy. Light and dark. |
| 3.3 | Math / LaTeX | ☐ | ☐ | |
| 3.4 | Geometry / graph SVG | ☐ | ☐ | Works in Expo Go |
| 3.5 | HTML preview (WebView) | ☐ | ☐ | Dev build only |
| 3.6 | Chart / Mermaid (WebView) | ☐ | ☐ | Dev build only |
| 3.7 | PDF attachment preview | ☐ | ☐ | Dev build. A one-page PDF and one near the 10 MB cap: the chat shows a file card; a tap opens the viewer, which pages through to the end and pinch-zooms. |
| 3.8 | A link in a chart card opens only on a tap | ☐ | ☐ | Dev build. Ask for a Vega-Lite bar chart with an `href` channel to `https://example.com`: tapping a bar opens the browser once. A card whose page script runs `location = "tel:123"` (or `window.open("https://example.com")`) on load or on a timer opens nothing while no finger is on the card. |

---

## 4. Attachments & voice

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 4.1 | Image attach + send | ☐ | ☐ | |
| 4.2 | PDF attach + preview | ☐ | ☐ | |
| 4.3 | Speech → transcription → composer | ☐ | ☐ | Dev build; mic works with typed text too |
| 4.4 | Cancel voice recording (no upload) | ☐ | ☐ | Dev build |
| 4.5 | Listen (assistant + vocab): Kokoro in en/es/fr/hi/pt, Gemini 3.8 Flash-Lite TTS in ru/tr/am (both on OpenRouter); Settings → Voice previews say "Hi, I'm {Name}." | ☐ | ☐ | Dev build; cloud TTS + device fallback |
| 4.6 | Export chat as PDF from the ⋯ menu | ☐ | ☐ | Full thread; headings/lists/code preserved |
| 4.7 | Export learning topic as PDF | ☐ | ☐ | Vocab words / trivia facts from project screen |
| 4.8 | Upload limits | ☐ | ☐ | Free: a chat photo or file with none of the day's messages left is refused with the quota line; a profile photo or a picture's reference photo still uploads. Pro: photos have no daily count; the 101st document of the day is refused ("file uploads"). |
| 4.9 | Daily speech STT / TTS caps | ☐ | ☐ | Free: no voice input (the mic opens the plans) and read-aloud uses the phone's voice only. Pro: 100 dictations a day (`core/settings/plans.py`); read-aloud has no count, each clip takes its text's tokens from the day's budget; over either shows the limit message. |
| 4.10 | Dictation with the microphone denied | ☐ | ☐ | Turn Raylem's microphone off in system Settings, tap the mic: "Microphone is off" in red with Open Settings; no recording starts and nothing uploads. Airplane mode after recording: "network" message, not a transcription failure. |
| 4.11 | A geotagged photo leaves without its location | ☐ | ☐ | Attach a photo with GPS (taken with camera location tagging on), small (a screenshot-sized crop under 2048 px) and full size, from the library and Files, and a camera shot through the scanner's General tab (the attach menu has no Camera row); also a solving scanner capture and a profile photo. Download each stored file (Library → ⋮ → Save, or `GET /attachments/{id}/file`) and run `exiftool -gps:all -xmp:all <file>`: nothing. Portrait photos stay upright; a PNG with transparency keeps it; an animated GIF still animates. |

---

## 5. Memory, todos, projects

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 5.1 | Memory screen — view + delete | ☐ | ☐ | |
| 5.2 | Memory toggle in Settings | ☐ | ☐ | |
| 5.3 | Natural profile fact carries into a new chat | ☐ | ☐ | Say “As a software engineer at Uber…” without “remember”; later advice should use it naturally |
| 5.4 | Durable reply preference is learned and applied | ☐ | ☐ | “From now on, keep answers concise and scannable”; a later unrelated turn should follow it without announcing memory |
| 5.5 | “What do you know about me?” gives a safe useful summary | ☐ | ☐ | Work, interests, preferences, goals, projects are allowed; never dump email, exact location, inbox, schedule, or sensitive facts |
| 5.6 | Relevant detail from an older chat is recalled on an ordinary turn | ☐ | ☐ | User should not need to say “remember” or “last time” |
| 5.7 | Correction and forget commands update recall | ☐ | ☐ | New employer supersedes old; explicit forget removes the fact from future prompts |
| 5.8 | Todos CRUD + reminders | ☐ | ☐ | |
| 5.9 | Teach-me chat lesson advances one step | ☐ | ☐ | Ordinary chat, not a Learning screen |

---

## 6. To-dos in chat (read only)

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 6.1 | "Remind me to call mom tomorrow at 6pm" answers with one line and an Open To-do button; nothing is saved, and the reply never says it was | ☐ | ☐ | Same in Spanish and Amharic; live talk says it aloud |
| 6.2 | "What's on my list today?" lists the saved to-dos; completing, moving or deleting one from chat gets the To-do button and changes nothing | ☐ | ☐ | |
| 6.3 | "What's on my calendar?" says Raylem does not connect to calendars and answers from To-do | ☐ | ☐ | Calendar/Gmail removed |

---

## 7. Push & monetization

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 7.1 | Push permission + token registration | ☐ | ☐ | Dev build. Fresh install, first sign-in: the phone's Allow notifications prompt shows once over Home; Don't allow is followed by nothing, and a relaunch asks no more. No other permission is asked for until something needs it |
| 7.2 | Reminder push (scheduled) | ☐ | ☐ | Worker process must run |
| 7.3 | RevenueCat paywall + Pro unlock | ☐ | ☐ | Sandbox purchases (a production API grants Pro only to an account in `REVENUECAT_SANDBOX_ALLOWED_USER_IDS`) |
| 7.3a | Trial offer | ☐ | ☐ | On an eligible offer check the Start 3-day free trial button, the amount due today ($0.00, no "3 days free" tag or "then $X" line), and the dated recurring charge. When available, the trial reminder appears directly below the button. Restore purchases is at the top left, Close at the top right. |
| 7.3c | Price per week | ☐ | ☐ | Check the weekly equivalent directly under the period selector and above the dated charges: "$2.25 / week" on Monthly (the month ÷ 4), "$1.54 / week" on Yearly (÷ 52) with the saving ("Save 25%") on the Yearly selector, in the store's currency. No "Continue with Free" under the page. |
| 7.3b | Trial reminder | ☐ | ☐ | Start the trial: a notification is set for 48 h before the store's expiry (sandbox trials are minutes long, so check with a production-length trial on a review build or read `getAllScheduledNotificationsAsync`). Cancel in the store and reopen the app: the reminder is gone. Sign out: gone. Reinstall and sign in: set again. |
| 7.3c | Manage subscription | ☐ | ☐ | Settings → Manage subscription opens RevenueCat's Customer Center in a store build. Only where it cannot open (Expo Go, no store key, the store not set up yet, or it fails) does the store that billed the plan open instead (bought on Android, opened on an iPhone: Google Play's page). |
| 7.4 | Pro quota (500k) reflected in Settings | ☐ | ☐ | |
| 7.5 | The phone's rating prompt | ☐ | ☐ | A store build (TestFlight never shows it). After 10 replies over 3 days, New chat after a good reply shows Apple's or Google's own star prompt about a second later; never with the keyboard up, after a failed reply or a thumbs-down, or again within 122 days |

---

## 8. Android keyboard (known risk area)

| # | Test | Android | Notes |
|---|------|---------|-------|
| 8.1 | Composer visible when keyboard open | ☐ | `softwareKeyboardLayoutMode: resize` |
| 8.2 | Send button reachable with keyboard up | ☐ | |
| 8.3 | Rotate device — layout recovers | ☐ | |

---

## 9. Theme & i18n

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 9.1 | System / Light / Dark appearance | ☐ | ☐ | Settings → Appearance |
| 9.2 | Switch locale — UI strings update | ☐ | ☐ | At least one non-English locale |
| 9.3 | Dark theme on non-chat screens | ☐ | ☐ | Known partial rollout |

---

## 10. Composer AI features

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 10.1 | Image generation (every plan) — composer send → inline image | ☐ | ☐ | No prompt sheet; sends immediately. Daily cap per plan: Free 3, Pro 15 (`core/settings/plans.py`); over it shows the limit message. |
| 10.2 | Image gen intent detected from plain prompt (no attach-menu row) | ☐ | ☐ | Intent → `/images/generate`; no second modal |
| 10.3 | Web search — source chips under reply, open source URL | ☐ | ☐ | `WEB_SEARCH_ENABLED=true`; MCP tool path wraps hits + chips; one Tavily reservation per turn; Redis reserve fail → DuckDuckGo (uncapped); no Tavily key → DDG. "Searching — “…”" ends when the search does: the wait for the answer shows typing dots only. |
| 10.4 | Math scanner — open, torch, pinch-zoom, tap-focus, photos, corner-resize, pan | ☐ | ☐ | Dev build (camera). Close + cancel work. Tap inside the crop to focus. No front camera. |
| 10.5 | Math scanner — capture → adjust crop → Send → straight to the chat | ☐ | ☐ | Dev build. Until the camera starts the shutter is dimmed with a spinner, never a dead tap. **Capture** (or Photos) opens the crop screen with the frame, **Retake** and **Send**; nothing is sent yet. **Retake** returns to the live camera; the shutter is dimmed until the camera runs again, never a “couldn't scan”. Hold a typed problem steady on Math: the corners grow heavier, the shutter's ring turns, and the shot is taken by itself; after **Retake** the same problem waits for the shutter, a new one is taken by itself. On General nothing is taken by itself. **Send** closes the scanner: the chat shows the message with the cropped photo at once and the answer streams in. No “Reading the problem…” sheet, no “I read this as” review, no **Send photo** (removed in bennnnnn/recall#2263). Reopen the chat: “I read this as: …” sits under the photo, and a follow-up or a regenerate uses that reading. |
| 10.6 | Math scanner — unreadable photo and no camera | ☐ | ☐ | Blank paper: Send still sends; the turn is an ordinary photo turn (no reading under the photo, no refusal). Expo Go or a build without the camera: the viewfinder says the camera isn't available, with **Choose an image**; shutter and torch stay dimmed. The tabs are Math, Physics, Chemistry and General (biology returns in the 2nd update). |
| 10.6b | Scanner General tab — Ask attaches, never sends | ☐ | ☐ | Attach menu: Calculator, Photo, File (no Scanner, no Camera). The composer's scan icon (beside the mic with nothing typed, beside Send once there is, owner 2026-12-23) is the scanner's one entry. Scanner → **General**, photograph a textbook page (or **Choose an image** in Expo Go): the shutter's mark is a page, the crop screen's button reads **Ask**. Tap it: the scanner closes, the photo sits in the composer as an attached photo, any typed draft unchanged, nothing sent. Type a question and send: an ordinary photo turn, no subject caption under the photo, no maths/physics/chemistry worked layout unless the question asks for one. Math, Physics and Chemistry still read **Send** and send at once. |
| 10.6a | Physics scanner — Send sends the photo, the turn reads it | ☐ | ☐ | Physics subject, capture “A ball is dropped from 80 m. What is its speed just before it hits the ground?” and tap **Send**: the crop goes to the chat with the physics caption, no review step. The reply carries the verified answer `39.6 m/s` in the worked layout (Given / Required / Formula / Substitution / Answer), never `\times` or `\mathrm`. Reopen the chat: “I read this as: …” under the photo shows the problem as plain text. A photo the reader finds nothing in gets the physics note, never math hints. |
| 10.7 | Math lessons — steps for each traced kind | ☐ | ☐ | Balanced style: `solve 2x+3<7`, `solve -3x+2>=8` (flip when dividing by −3), `-2 < 3x+1 <= 7`, `solve 2x+3y=12, x-y=1`, `differentiate x^2 sin(x) step by step` (product rule), `integrate x(x^2+1)^5` (u-substitution), `integrate x e^x` (by parts). Numbered steps render, `$…$` labels typeset, answer chip last; inequalities keep the number line. Short style: chip only. |
| 10.8 | Check my work | ☐ | ☐ | `check my work` + lines `2x + 3 = 11`, `2x = 14`, `x = 7`: line 2 ✗ with the sign explanation and a fixed continuation ending in `x = 4`. Same with “don't give me the answer”: only the hint question, no fix, no chip. All-correct lines: ✓ on each, “Every step checks out.”, check line, chip. |
| 10.9 | Word problems | ☐ | ☐ | “Maria is three times as old as her son. Together their ages add up to 48. How old is her son?” → **Let** / **Equations** (with the quoted words) / steps / “her son's age: 12 years”. A problem the model misreads or cannot close falls back to a normal streamed reply without a verified claim. |
| 10.10 | Reference photo lookup | ☐ | ☐ | "Show me a photo of a human ear": typing dots with "Finding a photo — “human ear”", never the image-generation card (dot game, "Sketching it out", a percentage); the photo lands in the chat. |

---

## 11. Chat-driven settings & suggestions

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 11.1 | "Switch to dark mode", "turn off notifications" | ☐ | ☐ | One line naming the place in Settings and that chat can't change it; no card. |
| 11.2 | Appearance change via chat (dark/light/system incl. "default") | ☐ | ☐ | "default" → system; no "could not update" error |
| 11.3 | Similar questions appear under a real question's answer, a directly solved "Solve x+1=2" included | ☐ | ☐ | None to three close problems or nearby topics, never a what-if; none after small talk, a draft or a reminder; tap sends it |
| 11.4 | Custom instructions in Settings → Response preferences applied to prompts | ☐ | ☐ | Verify via a prompt that reflects them |

---

## 12. Search & navigation

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 12.1 | Drawer bars | ☐ | ☐ | Top: the word "Raylem" (text ink, light and dark) and New chat at the right, which starts a chat; no search. Bottom: avatar, name and, on Free only, a Free badge (Free opens the plans page; Pro shows no badge and opens Settings) and a Settings gear at the right. To-do and Library read in the chat titles' weight and ink. Date headings are plain: no count, no chevron, nothing collapses; a month's carries a calendar icon (12.1b). |
| 12.1b | Calendar from a month's heading | ☐ | ☐ | Tap "November": the calendar opens on that month, a dot on each day you wrote, the chats of the day under it; tap a day for its chats, a chat opens it. A month with none says so; offline, Retry. Close, tap the same heading again: the same month. While selecting chats, month headings are plain. |
| 12.2 | Link preview card under a message with URL | ☐ | ☐ | Domain line + title; tap opens in browser |
| 12.3 | Drawer open/close via edge pan + hamburger | ☐ | ☐ | No stray taps; mic press doesn't open drawer |
| 12.4 | New chat from the drawer's top bar; first message creates the chat | ☐ | ☐ | No empty chat rows left behind |
| 12.5 | Cold launch with cached credentials and with missing profile | ☐ | ☐ | Check immediate fade, blocked taps and Reduce Motion. Stall credential storage for 4 s and check Retry. Once credentials load, stall validation and check Sign Out too. |
| 12.6 | Close the drawer slowly during a long reply, then double-tap a destination | ☐ | ☐ | Check Android and iOS. Vertical scrolling wins, a horizontal swipe settles smoothly, one Back returns to chat. |
| 12.7 | Time cached cold start, warm return, drawer opening and cached chat switching on release builds | ☐ | ☐ | Record device, network, sample count, median and p95 for each. Include a midrange Android and a long chat. |

---

## 13. Account, profile & data controls

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 13.1 | First open shows sign-in; signing in lands on chat | ☐ | ☐ | First-run only |
| 13.2 | Edit profile fields (name, age, country, job) | ☐ | ☐ | Saves + reflects in Settings |
| 13.3 | Data controls — export my data | ☐ | ☐ | Produces a downloadable archive |
| 13.4 | Data controls — delete account | ☐ | ☐ | Confirms; clears sessions + data |
| 13.5 | Sign out, then sign back in — state restores | ☐ | ☐ | Memories, chats, preferences persist |

---

## 14. Banned UX regressions (must NOT appear)

These were explicitly removed. If any reappears, it's a regression.

| # | Must NOT appear | iOS | Android | Notes |
|---|----------------|-----|---------|-------|
| 14.1 | "✨ Recalled N memories" chip on assistant messages | ☐ | ☐ | Backend may send `recalled`; UI must not surface |
| 14.2 | Show more / Show less on assistant message bodies | ☐ | ☐ | Code-block fold is OK; assistant body stays unfolded |
| 14.3 | `chat.model_fallback` / "switched to…" / "summarized" chips | ☐ | ☐ | Backend may send; UI must not surface |
| 14.4 | Image-gen prompt sheet / attach-menu "Generate image" | ☐ | ☐ | Composer-only; no second intercept |
| 14.5 | Project filter chips / "Link to project" on reminders | ☐ | ☐ | Schedule has no Learning link |
| 14.6 | Empty-state body / "Add" button duplicating the FAB | ☐ | ☐ | Schedule empty: icon + title only |
| 14.7 | Drawer Lists row / shopping checklist UI | ☐ | ☐ | Lists feature removed; do not reintroduce |
| 14.8 | User-message edit / resend (pencil, truncated re-run) | ☐ | ☐ | Long-press on a user bubble is copy only |

---

## 15. Physical-device stress (do not skip on simulators)

These need a **dev build on hardware**. Simulator FPS and memory are not evidence. Do not record invented frame rates — note jank (stutter, hitch, freeze) in **Blockers** with device model + OS.

**Devices:** one recent iPhone, one low-end Android (≤6 GB RAM, e.g. a mid-tier 2022–2023 phone). Optional: older iPhone (A13 / 4 GB) if available.

| # | Test | iOS | Low-end Android | Notes |
|---|------|-----|-----------------|-------|
| 15.1 | Open a thread with **200+ messages**, tap **Load earlier** until 200+ rows are in the list, then fling-scroll both directions | ☐ | ☐ | Opening a chat only fetches 40 messages. Keep tapping Load earlier until the list actually has 200+. FlashList should not freeze; cells recycle. Watch memory. |
| 15.2 | Stream a **~2k token** assistant reply (long explanation) | ☐ | ☐ | First token promptly; scroll stays usable; no multi-second freeze at `done`. |
| 15.3 | Stream a **~5k token** reply (or two stacked long turns) | ☐ | ☐ | Same as 15.2. If the model caps lower, note actual length. |
| 15.4 | Thread with **math** (`$…$` / display) plus a **chart** and **Mermaid** WebView | ☐ | ☐ | Scroll past each fence; expand/collapse chart if clipped; no blank WebViews after scroll-back. |
| 15.5 | Stack **geometry + graph + chemistry** in one thread, then background the app 30s and return | ☐ | ☐ | SVGs/WebViews recover; no white cards. |
| 15.6 | While a reply is streaming, confirm Send is **Stop** and a second send cannot start | ☐ | ☐ | The send control is Stop during `streamActive`; a second send is rejected. Stop cancels. Typing indicator is honest. |
| 15.7 | Immediately after `done`, send another message | ☐ | ☐ | Send is back; composer stays responsive; no double-send. |
| 15.8 | 10 minutes of mixed chat (send, scroll, open drawer, rotate if Android) | ☐ | ☐ | Thermal/jank after warmup. Stop if the OS kills the app. |
| 15.9 | Stream a lesson with a quiz and a table | ☐ | ☐ | "Teach me Python dictionaries step by step" (answer "next" until a `Your turn` quiz), and ask for a comparison table. Watch every frame: no raw JSON (`"question"`, `"options"`) and no line of `\|` pipes ever shows; the quiz card appears once the reply settles (the server holds it to its key, shuffles and numbers it first), the table as a table once its header row is complete; the list does not jump at fence close or at done. |
| 15.10 | Stop, then leave and come back | ☐ | ☐ | Stop mid-reply, wait 5 s, background the app and reopen the chat: the stopped text is identical at every step (no extra words, card or sources appear). |
| 15.11 | Page through 2,000 saved messages in both directions | ☐ | ☐ | Check the visible anchor, no gaps or repeats, at most 320 saved rows retained once settled. Send from an older window and verify the new turn follows the latest reply. |
| 15.12 | Stop a reference image during preparation and upload. Sign out during a hidden upload and read-aloud. | ☐ | ☐ | Inspect network activity. No upload starts after Stop. Active transfers end and a second account must fetch fresh audio. |
| 15.13 | Background the scanner with torch on and a capture countdown. Open the system picker. | ☐ | ☐ | Check camera, recognition, torch and countdown stop while covered and require fresh recognition on return. |
| 15.14 | Scroll a generating picture offscreen, switch chats, then return | ☐ | ☐ | Hidden effects pause, the estimate catches up, and a hidden chat or a wait over 150 seconds releases its screen lock. |
| 15.15 | Profile 100 recorder starts and stops, 50 calls, 50 upload cancellations, 100 chat switches and 30 minutes idle | ☐ | ☐ | Record peak and settled memory, microphone streams, timers, active transfers, frame pacing and battery activity on both platforms. |

**Pass bar:** the chat remains usable (scroll, send, stop) on the low-end Android. Cosmetic hitch on first WebView mount is OK; a multi-second freeze or crash is a blocker.

---

## 16. Accessibility layout stress

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 16.1 | Maximum system text size / Dynamic Type | ☐ | n/a | Chat title, multiline messages, count pills, Settings, sheets, and composer text do not clip; first chat row stays below the measured header. |
| 16.2 | Maximum Android font size and display size | n/a | ☐ | Repeat 16.1; math tabs, converter keys, unit chips, swap, and close controls remain reachable and at least 44dp. |
| 16.3 | Narrow phone portrait layout | ☐ | ☐ | Use the narrowest supported simulator/emulator; long translated labels wrap or truncate intentionally without overlapping header actions. Open and close the drawer and confirm the first message keeps its inset. |
| 16.4 | Reduce Motion enabled | ☐ | ☐ | Navigation, drawer, sheets, lesson transitions, streaming chrome, and loading states remain understandable without required motion or flicker. |
| 16.5 | VoiceOver / TalkBack chat flow | ☐ | ☐ | With the screen reader on: type and send a message; while it streams, the send control reads "Stop generating"; "Reply ready" is announced once when it finishes (not per token); swiping reads the reply (the caret is never read); Copy, Regenerate and the thumbs are labelled; a quiz's options and Check answer are reachable. |

---

## 17. UI kit (menus, dialogs, pickers, share)

Rebuild the dev client once first: the native date/time picker module was removed.

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 17.1 | Chat ⋮, drawer long-press, To-dos ⋮, photo viewer ⋮ open the same popover | ☐ | ☐ | Drops from the button (or the finger), flips above near the bottom edge, closes on outside tap and Android back. |
| 17.2 | Delete a chat, a to-do and a photo | ☐ | ☐ | Themed dialog with a red Delete; Cancel and outside tap keep the item. |
| 17.3 | Open a confirm or a picker from inside the to-do editor sheet | ☐ | ☐ | Floats above the sheet (iOS `FullWindowOverlay`); the sheet stays put. |
| 17.4 | Quiet hours start: tap 9 on the dial, then drag to 31 | ☐ | ☐ | Hand glides, number under it turns white, a tick per number, hour then minutes, OK saves. |
| 17.5 | Time picker keyboard mode | ☐ | ☐ | The keyboard does not cover OK; 13 on a 12-hour clock turns red and disables OK. |
| 17.6 | 24-hour device setting | ☐ | ☐ | Inner ring shows 00 and 13–23; no AM/PM. |
| 17.7 | To-do date: arrows, swipe, and the year list | ☐ | ☐ | Week starts on the locale's day; today has a ring; OK keeps the time of day. |
| 17.8 | Chat ⋮ → Share | ☐ | ☐ | Share sheet appears, the OS share menu opens on top; after closing it, Copy shows a check and PDF exports. |
| 17.9 | TalkBack / VoiceOver on the clock dial | ☐ | ☐ | One adjustable control; swipe up/down changes the value; the time is read out. |
| 17.10 | Light and dark mode on the pickers, share sheet, menus and header plates | ☐ | ☐ | Dial and boxes stand out from the dialog in dark mode. |

## 18. Memory pages (Claude-style)

Use a real model (not `MOCK_LLM_ENABLED`). Memory must be on in Settings.

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 18.1 | In a new chat say your job, city, a project you are building by name, and "keep answers short" | ☐ | ☐ | Within a minute Memory shows Profile, Preferences and Side projects (or Recent work) as cards, names only; opening one shows today's date and the facts. No page is named after the project. |
| 18.2 | Open Memory for the first time on an account with older chats | ☐ | ☐ | "Updating memory…" shows, then pages from those chats appear without leaving the screen. |
| 18.3 | Open a page, ⋯ → Edit, change one fact, remove another, Save | ☐ | ☐ | Each fact is a field with a remove button; Save writes only what changed and the page shows it; Cancel throws the edit away. |
| 18.4 | Open a page, tap a fact | ☐ | ☐ | Nothing opens: a page has no per-fact menu. No fact says muted and there is no Mute or Unmute: the page lists only the facts Raylem uses. |
| 18.5 | Delete a whole page | ☐ | ☐ | Confirm dialog, then back to the list without the page. |
| 18.6 | Say "I have a peanut allergy", then "I'm building a dating app" | ☐ | ☐ | The allergy is not saved unless you said "remember" or turned on sensitive topics; the dating app is saved as a project. |
| 18.7 | Edit a long page (Other) and tap a field near the bottom | ☐ | ☐ | The field scrolls above the keyboard, iOS and Android. |
| 18.8 | Switch accounts with Memory open | ☐ | ☐ | The next account never shows the previous account's pages. |
| 18.9 | While "Updating memory…" shows, delete a fact you said in an older chat | ☐ | ☐ | The fact stays deleted after the banner goes away. |
| 18.10 | Turn on airplane mode, delete two facts, then turn it off | ☐ | ☐ | Both deletes fail and both facts come back; nothing else on the page changes. |

---

## 19. iPad (App Review tests here too)

`app.json` has `supportsTablet: true`, so the app ships to iPad and App Review may run it there. iPhone apps on iPad still rotate: Expo lists every iPad orientation so the app can join Split View. Use a real iPad or the iPad simulator, production or preview build.

| # | Test | iPad | Notes |
|---|------|------|-------|
| 19.1 | Sign in with Apple and with Google | ☐ | Lands on chat. |
| 19.2 | Send, stream, stop and regenerate in portrait and landscape | ☐ | Composer above the keyboard, also with a hardware keyboard attached; messages keep their width. |
| 19.3 | Rotate mid-stream, open the drawer, rotate back | ☐ | No clipped header, stray overlay, or drawer stuck half open. |
| 19.4 | Split View and Slide Over at ⅓, ½ and ⅔ width | ☐ | Layout reflows like a narrow phone; nothing overlaps. |
| 19.5 | Attach a photo (library, and a camera shot through the scanner's General tab) and a PDF | ☐ | Pickers open as popovers or sheets and return the file. |
| 19.6 | Chat ⋮ → Share, a photo's ⋮ → Save, and export to PDF | ☐ | iPad share sheets need an anchor: the sheet opens from the button and never crashes. |
| 19.7 | Maths scanner: capture → Send | ☐ | Camera preview fills the frame in both orientations. |
| 19.8 | Mic dictation; Live Talk (Pro sandbox) | ☐ | Both prompts show the microphone text from 20.1. |
| 19.9 | Plan sheet: start Pro's free trial in the sandbox, then restore | ☐ | Monthly and yearly prices load; both buttons enabled. |
| 19.10 | Settings pages and the time and date pickers | ☐ | Dialogs centred; tap targets at least 44 pt. |

---

## 20. Store build (production or preview profile)

Checks only a release build shows. A dev build carries dev-launcher keys and different permission text.

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 20.1 | First mic use (dictation) | ☐ | ☐ | iOS prompt: "Raylem uses the microphone so you can dictate messages and talk with Raylem in Live talk." Never "Allow Raylem to access your microphone". |
| 20.2 | First camera use: the scanner (any tab, General included; the attach menu has no Camera row) | ☐ | ☐ | iOS prompt: "Raylem uses the camera so you can take photos to attach in chat and scan math problems from your notes or worksheets." |
| 20.3 | Location question ("where am I?") | ☐ | ☐ | While-in-use prompt only; iOS never offers "Always". No Face ID or Motion prompt anywhere. |
| 20.4 | First launch | ☐ | n/a | No "find and connect to devices on your local network" prompt. |
| 20.5 | Read-aloud, then press Home; start Live Talk, then press Home | ☐ | ☐ | Read-aloud stops; Live Talk hangs up. No audio keeps playing; Android shows no media notification. |
| 20.6 | Save a chat image (Android 13+), and on an Android 10–12 device | ☐ | ☐ | 13+: saves with no permission prompt. 10–12: the storage prompt appears once, then it saves. Photo attach works with no media permission on 13+. |
| 20.7 | App Store Connect / Play Console processing | ☐ | ☐ | No ITMS-90683 or ITMS-91053 email; Play shows no foreground-service or photo/video permission declaration request. |
| 20.8 | A 3-minute hands-free Live Talk call on a TestFlight / store build, Auto-Lock at 30 s (iOS) and Screen timeout at 30 s (Android) | ☐ | ☐ | Start Live Talk, put the phone down and talk for 3 minutes without touching it: the screen stays on and the call never hangs up (`useKeepAwakeWhile("live-talk")`). Then a 1-minute dictation, untouched: the same. After ✕ (or the take's end) the screen locks again at its usual timeout. |

---

## 21. Live Talk (Pro; Expo Go or a build, iPhone Simulator and a physical Android)

Live talk is a server voice chain: the phone records each turn and ends it at a short silence,
the server transcribes it, answers with the chat's own turn and speaks it sentence by
sentence. Read `live_talk_turn` and `live_talk_heard` in the API log for each turn's timing.

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 21.1 | Start | ☐ | ☐ | Pro account, in a chat with messages: ⋮ → **Live talk** (the menu's first row; the home screen and a drawer row's menu have none; while a reply streams, a send is under way or a mic take runs it is there but greyed, and its tap does nothing). Start chime, then the orb; ask "What's the capital of Australia?" and stop talking: within a few seconds Raylem answers aloud. Close: both turns are in the chat as messages, the reply in plain sentences. |
| 21.1a | First audio | ☐ | ☐ | Ten short questions in English and three in Amharic: note `live_talk_heard` (end of speech to first audio heard) for each. An English reply starts after its first sentence, never after the whole reply; an Amharic one once it is written (up to 400 characters), in one voice throughout. |
| 21.1b | Maths and units | ☐ | ☐ | "A car goes 180 km in 4 hours, what's its speed?": Raylem says "45 kilometres per hour", never "k m slash h", "dollar", "backslash" or a Given/Required layout read aloud. |
| 21.2 | Mute | ☐ | ☐ | Tap the mic: it turns red and Raylem does not hear you; tap again and it does. Muted mid-sentence, the words shown so far leave the chat. |
| 21.2a | Call screen | ☐ | ☐ | Type a few words, then start Live Talk: the whole screen is the call, with no header, composer or chips, only the face and, at the bottom, mute and ✕; a swipe from the left edge opens no drawer. Tap the face: it goes down between the two and the chat shows, ending above them. Say a long sentence without stopping: your words keep appearing about every second as you speak, then Raylem's a sentence at a time; the replies have no buttons under them. Tap the face again: it is back in the middle. The orb is a glass ball in your accent color, clouds of color always moving inside; it swells and brightens only while Raylem speaks, with the voice. Only ✕ ends the call; afterwards the header, the replies' buttons and the composer are back, with the words you typed. With Reduce Motion on, nothing in it moves. |
| 21.3 | Interrupt | ☐ | ☐ | While Raylem thinks or speaks the mic is a stop button. Tap it: the voice stops at once and Raylem listens; the cut reply in the chat ends where it was stopped. The button only on both platforms (nothing listens while Raylem speaks); talking over Raylem works only on iOS with `LIVE_TALK_LIVE_TRANSCRIPTION_ENABLED` on. |
| 21.3b | Languages | ☐ | ☐ | Speak one turn each in English, Spanish, Portuguese, Russian and Amharic: the transcript line shows your words in that language and script (Amharic in Ethiopic letters), and Raylem answers in it. The reply starts about 1.5–2 s after you stop. |
| 21.3a | End of turn | ☐ | ☐ | Pause mid-sentence for under half a second: the turn is not cut. Stop talking: the turn ends after about 0.55 s. |
| 21.4 | Airplane mode mid-session | ☐ | ☐ | Turn airplane mode on while Raylem talks: the call ends, the chat's offline card ("Looks like you're offline…") shows at the thread's end, and no audio keeps playing. Back online: the turns so far are in the chat, and Settings → Account minutes dropped only by the audio of those turns. |
| 21.5 | Microphone denied | ☐ | ☐ | Turn Raylem's microphone off in system Settings, start Live Talk: "Microphone is off" in red with Open Settings; no minutes are used. A "Don't Allow" on the phone's own prompt shows the same; on Android its button is Allow and shows the prompt again. |
| 21.6 | VoiceOver / TalkBack | ☐ | ☐ | The orb reads "Live talk, listening" / "Live talk, thinking" / "Live talk, Raylem is speaking", and each change is announced. There is still no Listening/Speaking text on screen. |
| 21.7 | Amharic, Russian | ☐ | ☐ | App in Amharic: ask a question in Amharic; Raylem answers aloud in Amharic (Gemini voice) at the same loudness as an English reply. Listen on an Amharic reply plays too. |

---

## 22. Library

| # | Test | iOS | Android | Notes |
|---|------|-----|---------|-------|
| 22.1 | Upload in chat → Library | ☐ | ☐ | Attach a photo and a PDF in a chat: both appear in drawer → Library (Images, Files), and search finds them by name. A generated image is under Images too; a lookup photo ("show me an ear") is not in Library. |
| 22.2 | Delete the chat | ☐ | ☐ | Delete that chat: its files stay in Library; long-press shows no Open chat. Use in chat attaches the file to the current chat. |
| 22.3 | Airplane mode | ☐ | ☐ | Open Library offline: failed thumbnails show Retry and stay; back online, Retry loads them. A failed upload never leaves a ghost tile. |
| 22.4 | Delete from Library | ☐ | ☐ | Delete a file: confirm dialog; the tile goes only after the server confirms; it no longer opens from the old chat. |

---

## Sign-off

| Platform | Build profile | Tester | Date | Pass/Fail |
|----------|---------------|--------|------|-----------|
| iOS | development / production | | | |
| iPad | production / preview | | | |
| Android | development / production | | | |

**Blockers:** document any failures with device model, OS version, and steps to reproduce.
